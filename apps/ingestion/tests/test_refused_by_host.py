"""A shop that refuses us is asked twice a night, not once per partition.

On 2026-12-18 a new shop's first run sent 20 GraphQL requests, one per
category partition, 15 s apart, and a Cloudflare edge answered every one with
403: it refused makhzanbot from our data-centre address. The run carried on
through all 20, one error each. A 403 is about us, not a page (the broken-page
check never retries or checks one), so the run now stops once its own host has
answered `REFUSALS_TO_STOP` of its requests in a row with 403: cursors kept,
`stats.stopped` saying why, and nothing more sent to that host this run.
"""

from __future__ import annotations

import httpx
import pytest
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import SourceType
from makhzan_schemas.models import Listing, Source, SourceCursor
from sqlalchemy import select

from worker import http as http_mod
from worker import robots as robots_mod
from worker.pipeline import run_source
from worker.sources.base import Page, RawItem, SourceAdapter, SupplierInfo

SRC = "refusing-shop"
HOST = "https://shop.test"


def _item(external_id: str) -> RawItem:
    return RawItem(
        source=SRC,
        external_id=external_id,
        title=f"Part {external_id}",
        price_text="10 EGP",
        availability_text="In stock",
    )


class _Shop(SourceAdapter):
    """Partitions `a`-`e`, one page each, read through the real HTTP stack."""

    source_id = SRC
    source_type = SourceType.SCRAPED
    supplier = SupplierInfo(slug=SRC, name="Refusing Shop")
    base_url = HOST
    polite_delay = 15.0

    def partitions(self) -> list[str]:
        return ["a", "b", "c", "d", "e"]

    async def fetch_page(self, partition: str, page: int) -> Page:
        async with http_mod.make_client() as client:
            await http_mod.get_json(client, f"{HOST}/{partition}", {"page": page})
            if partition == "a" and self.photo:
                # Another host's answer neither counts nor breaks the run of refusals.
                await http_mod.get_json(client, "https://cdn.test/photo", retries=0)
        return Page([_item(f"{partition}{page}")], has_more=False)

    photo = False


@pytest.fixture
def world(monkeypatch):
    """Every client routed to a scripted shop; `status` maps a path to its answer."""
    state: dict = {"sent": [], "status": {}}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
        if request.url.host == "cdn.test":
            state["sent"].append("cdn")
            return httpx.Response(state["status"].get("cdn", 200), json={})
        if request.url.host == "www.shop.test":
            state["sent"].append(f"www{path}")
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="")
            return httpx.Response(state["status"].get(f"www{path}", 200), json={})
        if state.get("redirect") and request.url.path != "/robots.txt":
            # Every page of the shop lives at www.: the base_url's host only redirects.
            state["sent"].append(path)
            return httpx.Response(301, headers={"Location": f"https://www.shop.test{path}"})
        state["sent"].append(path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        return httpx.Response(state["status"].get(path, 200), json={})

    real = httpx.AsyncClient
    transport = httpx.MockTransport(handler)

    def client(**kwargs):
        kwargs.setdefault("transport", transport)
        return real(**kwargs)

    async def sleep(seconds):
        pass

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setattr(http_mod.asyncio, "sleep", sleep)
    monkeypatch.setattr(robots_mod, "ROBOTS", robots_mod.RobotsCache())
    monkeypatch.setattr(http_mod, "_NOT_BEFORE", {})
    monkeypatch.setattr(http_mod, "_HEALTH", {})
    return state


def _pages(world) -> list[str]:
    return [p for p in world["sent"] if p != "/robots.txt"]


async def _cursors() -> dict[str, SourceCursor]:
    async with SessionLocal() as session:
        rows = (
            (await session.execute(select(SourceCursor).where(SourceCursor.source == SRC)))
            .scalars()
            .all()
        )
    return {row.partition_key: row for row in rows}


def _refuse(world, *partitions: str, status: int = 403) -> None:
    world["status"].update({f"/{p}?page=1": status for p in partitions})


async def test_two_refusals_in_a_row_stop_the_run_with_its_cursors_kept(world):
    _refuse(world, "a", "b", "c", "d", "e")
    run = await run_source(SRC, _Shop())

    assert _pages(world) == ["/a?page=1", "/b?page=1"]
    assert run.stats["stopped"] == (
        "refused (403) by the host twice in a row: the run stopped, the cursors resume next run"
    )
    # One error per page that was answered, none for the partitions never asked.
    assert len(run.stats["errors"]) == 2
    assert run.stats["requests"]["pages"] == 2
    # Never in what /how-we-crawl publishes.
    assert "403" not in str(run.stats["pacing"])
    cursors = await _cursors()
    # Both answered pages count against their page, as any error answer does.
    for partition in ("a", "b"):
        cursor = cursors[partition]
        assert (cursor.next_page, cursor.exhausted) == (1, False)
        assert (cursor.failed_page, cursor.failed_runs) == (1, 1)
    # The partitions after it were not touched, let alone marked failed.
    for partition in ("c", "d", "e"):
        assert partition not in cursors or cursors[partition].failed_runs in (None, 0)

    # The next night asks twice again, and resumes where it stopped.
    world["sent"].clear()
    world["status"].clear()
    run = await run_source(SRC, _Shop())
    assert "stopped" not in run.stats
    assert _pages(world) == ["/a?page=1", "/b?page=1", "/c?page=1", "/d?page=1", "/e?page=1"]


async def test_a_refusal_then_an_answer_does_not_stop_it(world):
    _refuse(world, "a", "c", "e")
    run = await run_source(SRC, _Shop())
    assert "stopped" not in run.stats
    assert len(_pages(world)) == 5
    assert len(run.stats["errors"]) == 3


async def test_a_single_refused_page_is_counted_as_before(world):
    _refuse(world, "b")
    run = await run_source(SRC, _Shop())
    assert "stopped" not in run.stats
    assert len(_pages(world)) == 5
    cursor = (await _cursors())["b"]
    assert (cursor.failed_page, cursor.failed_runs, cursor.next_page) == (1, 1, 1)
    async with SessionLocal() as session:
        read = (
            (await session.execute(select(Listing.external_id).where(Listing.source == SRC)))
            .scalars()
            .all()
        )
    assert sorted(read) == ["a1", "c1", "d1", "e1"]


async def test_another_hosts_answers_neither_count_nor_reset(world):
    shop = _Shop()
    shop.photo = True
    # The CDN refusing a photo is not the shop refusing us...
    world["status"]["cdn"] = 403
    run = await run_source(SRC, shop)
    assert "stopped" not in run.stats

    # ...and its 200 between two of the shop's refusals does not break their run.
    world["sent"].clear()
    world["status"] = {"cdn": 200}
    _refuse(world, "a", "b", "c")
    shop = _Shop()
    shop.photo = True
    async with SessionLocal() as session:
        for cursor in (await session.execute(select(SourceCursor))).scalars():
            await session.delete(cursor)
        await session.commit()

    class PhotoAfterRefusal(_Shop):
        async def fetch_page(self, partition: str, page: int) -> Page:
            async with http_mod.make_client() as client:
                try:
                    await http_mod.get_json(client, f"{HOST}/{partition}", {"page": page})
                finally:
                    await http_mod.get_json(client, "https://cdn.test/photo", retries=0)
            return Page([_item(f"{partition}{page}")], has_more=False)

    run = await run_source(SRC, PhotoAfterRefusal())
    assert run.stats["stopped"].startswith("refused (403) by the host twice")
    assert _pages(world) == ["/a?page=1", "cdn", "/b?page=1", "cdn"]


async def test_429s_are_handled_as_before(world):
    """A 429 is about how often we ask: its Retry-After decides, not this count."""
    world["status"].update({f"/{p}?page=1": 429 for p in "abcde"})
    run = await run_source(SRC, _Shop())
    assert not str(run.stats.get("stopped", "")).startswith("refused (")
    # Retried as before (no Retry-After: the backoff), every partition asked.
    assert {p for p in _pages(world)} == {f"/{p}?page=1" for p in "abcde"}


async def test_cycle_data_refused_twice_stops_the_run_unstamped(world):
    class WithTree(_Shop):
        def cycle_data_parts(self) -> list[str]:
            return ["tree", "contact"]

        async def fetch_cycle_part(self, fetcher, part: str) -> object:
            await fetcher.get(part, f"{HOST}/{part}")
            return {}

    async with SessionLocal() as session:
        session.add(
            Source(
                source_id=SRC,
                adapter="fixture",
                enabled=True,
                supplier={"slug": SRC, "name": "Refusing Shop"},
                config={},
            )
        )
        await session.commit()
    world["status"].update({"/tree": 403, "/contact": 403})
    run = await run_source(SRC, WithTree())
    assert _pages(world) == ["/tree", "/contact"]
    assert run.stats["stopped"].startswith("refused (403) by the host twice")
    async with SessionLocal() as session:
        source = (await session.execute(select(Source).where(Source.source_id == SRC))).scalar_one()
        stored = source.cycle_data or {}
    # The first refusal is an answer like any other part's failure; the one
    # that stopped the run is not stamped, so the next run asks again.
    assert "attempted_at" in stored["tree"]
    assert "contact" not in stored


async def test_a_refusal_at_the_end_of_a_redirect_counts_for_the_own_host(world):
    """A shop at `shop.test` whose every page redirects to `www.shop.test`, refused there."""
    world["redirect"] = True
    world["status"].update({f"www/{p}?page=1": 403 for p in "abcde"})
    run = await run_source(SRC, _Shop())
    assert [p for p in _pages(world) if not p.endswith("robots.txt")] == [
        "/a?page=1",
        "www/a?page=1",
        "/b?page=1",
        "www/b?page=1",
    ]
    assert run.stats["stopped"].startswith("refused (403) by the host twice")
    cursors = await _cursors()
    assert (cursors["b"].failed_page, cursors["b"].failed_runs) == (1, 1)


async def test_a_refusal_while_confirming_holds_the_candidates_and_archives_nothing(world):
    """As the Odoo, OpenCart, Magento, Locafy and woocommerce_html adapters do: a
    host that refuses stops the asking, and what was not asked is held."""
    import uuid
    from types import SimpleNamespace

    from worker.pipeline import Confirmer
    from worker.sources.base import Confirmation, ConfirmStopped

    class Asking:
        max_pages_per_run = None
        base_url = HOST
        polite_delay = 0

        async def confirm_listed(self, listings, fetcher):
            out = Confirmation()
            for row in listings:
                try:
                    await fetcher.get("confirm", f"{HOST}/p/{row.external_id}")
                except (ConfirmStopped, http_mod.HostBackingOff) as exc:
                    out.notes["stopped"] = f"{type(exc).__name__}: {exc}"[:200]
                    break
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code == 404:
                        out.absent.add(row.external_id)
                    continue  # anything else leaves the candidate unasked
                out.seen.add(row.external_id)
            return out

    world["status"].update({f"/p/{n}": 403 for n in range(1, 5)})
    rows = [SimpleNamespace(id=uuid.uuid4(), external_id=str(n)) for n in range(1, 5)]
    confirmer = Confirmer(
        None,
        None,
        Asking(),
        uuid.uuid4(),
        {},
        errors=[],
        already_sent=lambda: False,
        may_send=lambda: None,
    )
    with http_mod.logging_requests(http_mod.RequestLog(own_host=HOST)) as log:
        archive, hold = await confirmer(rows, overdue=False)
    assert _pages(world) == ["/p/1", "/p/2"]
    assert log.refused is not None
    assert (archive, hold) == ([], True)
    assert confirmer.report["held"] == 4
    assert "failed" not in confirmer.report  # held for want of room, not a failed check
    assert confirmer.report["stopped"].startswith("HostRefused: refused (403)")


async def test_the_details_stage_stops_at_a_refusal_and_blames_no_listing(world):
    """The second 403 in a row, the first a confirmation's the adapter carried on
    from, is the details stage's own: it stops there, and sends nothing more."""
    from worker.details import run_details
    from worker.sources.base import DetailsSettings

    class Detailed(_Shop):
        async def fetch_details(self, listing, fetcher) -> dict:
            await fetcher.get("details", f"{HOST}/p/{listing.external_id}")
            return {"description": "Long"}

    seeded = Detailed()
    seeded.details = DetailsSettings(enabled=False)
    await run_source(SRC, seeded)

    shop = Detailed()
    shop.details = DetailsSettings(enabled=True, per_run=5)
    world["sent"].clear()
    world["status"].update({"/confirm": 403, **{f"/p/{p}1": 403 for p in "abcde"}})

    async def pace() -> float:
        return 0.0

    errors: list[str] = []
    with http_mod.logging_requests(http_mod.RequestLog(own_host=HOST)) as log:
        async with http_mod.make_client() as client:
            with pytest.raises(httpx.HTTPStatusError):
                await http_mod.get_json(client, f"{HOST}/confirm", retries=0)
        async with SessionLocal() as session:
            requests, summary = await run_details(
                session, shop, errors=errors, pace=pace, already_sent=True
            )
        assert log.refused is not None
        async with SessionLocal() as session:
            again, _ = await run_details(session, shop, errors=[], pace=pace, already_sent=True)

    page_requests = [p for p in _pages(world) if p.startswith("/p/")]
    assert len(page_requests) == 1, "the stage stops at the refusal, and the next sends nothing"
    assert summary["stopped"].startswith("HostRefused: refused (403) by the host twice")
    assert any(e.startswith("details stopped: HostRefused") for e in errors)
    assert requests["details"] == 1
    async with SessionLocal() as session:
        listings = (
            (await session.execute(select(Listing).where(Listing.source == SRC))).scalars().all()
        )
    for listing in listings:
        assert "details_failed_at" not in (listing.attributes or {})


def test_the_threshold_is_written_down():
    assert http_mod.REFUSALS_TO_STOP == 2  # the owner's "first one or two"
    assert http_mod.REFUSED_STATUSES == {403}  # 429 has its own handling
