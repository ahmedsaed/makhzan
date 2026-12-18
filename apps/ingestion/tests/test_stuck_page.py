"""A page the shop refuses run after run no longer holds the rest of the shop.

A partition stops at the page that failed and the next run starts there. When
the shop answered one page with a 503 and `Retry-After: 86400` every time, the
run stopped there, the hold kept every other partition from being read, and the
next run asked for the same page first: the shop was never read again. Now a
page that fails `STUCK_PAGE_RUNS` runs in a row is passed over (and a second one
ends its partition), the cycle that passed one over archives nothing, and a
`Retry-After` survives a worker restart.

Since 2026-12-16 the first such page of a run is checked against another page
(`pipeline.BrokenPageCheck`): when that one loads, the page is passed over the
same night. The shops here without a `base_url` have no host to check, and keep
the count's own tests apart from it.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import ListingStatus, SourceType
from makhzan_schemas.models import Listing, Source, SourceCursor, Supplier, WorkerState
from sqlalchemy import delete, select

from worker import holds
from worker import http as http_mod
from worker import pipeline
from worker import robots as robots_mod
from worker import status
from worker.pipeline import STUCK_PAGE_RUNS, run_source
from worker.sources.base import Page, SourceAdapter, SupplierInfo

SRC = "stuck-shop"
HOST = "https://shop.test"


def _refusal(url: str, status_code: int = 503, retry_after: str | None = "86400"):
    request = httpx.Request("GET", url)
    headers = {"Retry-After": retry_after} if retry_after else {}
    response = httpx.Response(status_code, headers=headers, request=request)
    return httpx.HTTPStatusError(f"{status_code} for {url}", request=request, response=response)


def _item(external_id: str) -> RawItem:
    return RawItem(
        source=SRC,
        external_id=external_id,
        title=f"Part {external_id}",
        price_text="10 EGP",
        availability_text="In stock",
    )


class _Shop(SourceAdapter):
    """Partition `a` has pages 1-4, `b` one page; `broken` pages raise what they map to."""

    source_id = SRC
    source_type = SourceType.SCRAPED
    supplier = SupplierInfo(slug=SRC, name="Stuck Shop")
    polite_delay = 0

    def __init__(self, broken: dict | None = None, last: int = 4) -> None:
        self.broken = broken or {}
        self.last = last
        self.fetched: list[tuple[str, int]] = []

    def partitions(self) -> list[str]:
        return ["a", "b"]

    async def fetch_page(self, partition: str, page: int) -> Page:
        self.fetched.append((partition, page))
        if (exc := self.broken.get((partition, page))) is not None:
            raise exc
        last = self.last if partition == "a" else 1
        return Page([_item(f"{partition}{page}")], has_more=page < last)


async def _cursor(partition: str) -> SourceCursor:
    async with SessionLocal() as session:
        return (
            await session.execute(
                select(SourceCursor).where(
                    SourceCursor.source == SRC, SourceCursor.partition_key == partition
                )
            )
        ).scalar_one()


async def test_a_page_failing_three_runs_in_a_row_is_passed_over():
    broken = {("a", 2): _refusal(f"{HOST}/a?page=2")}
    for night in range(1, STUCK_PAGE_RUNS):
        run = await run_source(SRC, _Shop(broken))
        cursor = await _cursor("a")
        assert (cursor.next_page, cursor.failed_page, cursor.failed_runs) == (2, 2, night)
        assert cursor.skipped_pages == []
        assert not any("passed over" in e for e in run.stats["errors"])

    run = await run_source(SRC, _Shop(broken))
    cursor = await _cursor("a")
    # Nothing more was asked this run: the next run starts after the page.
    assert (cursor.next_page, cursor.exhausted) == (3, False)
    assert cursor.skipped_pages[0]["page"] == 2
    assert cursor.skipped_pages[0]["status"] == 503
    assert cursor.skipped_pages[0]["retry_after"] == "86400"
    assert cursor.skipped_pages[0]["runs"] == STUCK_PAGE_RUNS
    assert any("a p2: failed 3 runs in a row (503); passed over" in e for e in run.stats["errors"])

    shop = _Shop(broken)
    await run_source(SRC, shop)
    assert shop.fetched[0] == ("a", 3)
    assert ("a", 2) not in shop.fetched


async def test_a_page_read_again_clears_its_count():
    broken = {("a", 2): _refusal(f"{HOST}/a?page=2")}
    await run_source(SRC, _Shop(broken))
    await run_source(SRC, _Shop(broken))
    assert (await _cursor("a")).failed_runs == 2

    await run_source(SRC, _Shop())  # the shop answers it now
    cursor = await _cursor("a")
    assert (cursor.failed_page, cursor.failed_runs, cursor.skipped_pages) == (None, 0, [])


async def test_only_an_answer_from_the_shop_counts():
    """A relay or network failure, or a page refused unsent, says nothing about the page."""
    from worker.relay import FetcherUnavailable

    request = httpx.Request("GET", f"{HOST}/a?page=2")
    for exc in (
        httpx.ConnectError("home connection down", request=request),
        httpx.ReadTimeout("slow", request=request),
        FetcherUnavailable(HOST, "home", "expired: not leased in time"),
        http_mod.HostBackingOff(HOST, 86000.0),
        _refusal(f"{HOST}/a?page=2", status_code=429),  # about our rate, not the page
    ):
        for _ in range(STUCK_PAGE_RUNS + 1):
            await run_source(SRC, _Shop({("a", 2): exc}))
        cursor = await _cursor("a")
        assert (cursor.next_page, cursor.failed_runs, cursor.skipped_pages) == (2, 0, []), exc


async def test_a_different_page_failing_starts_the_count_again():
    await run_source(SRC, _Shop({("a", 2): _refusal(f"{HOST}/a?page=2")}))
    await run_source(SRC, _Shop({("a", 2): _refusal(f"{HOST}/a?page=2")}))
    # Page 2 reads now, page 3 fails: one run on page 3, not three.
    await run_source(SRC, _Shop({("a", 3): _refusal(f"{HOST}/a?page=3")}))
    cursor = await _cursor("a")
    assert (cursor.next_page, cursor.failed_page, cursor.failed_runs) == (3, 3, 1)


async def test_a_second_stuck_page_ends_the_partition_and_the_cycle_archives_nothing():
    # A listing the shop dropped long ago: a clean cycle would archive it.
    async with SessionLocal() as session:
        supplier = Supplier(slug=SRC, name="Stuck Shop", source_type=SourceType.SCRAPED)
        session.add(supplier)
        await session.flush()
        session.add(
            Listing(
                supplier_id=supplier.id,
                source=SRC,
                source_type=SourceType.SCRAPED,
                external_id="gone",
                title_en="Gone",
                currency="EGP",
                images=[],
                attributes={},
                status=ListingStatus.ACTIVE,
                confidence=1.0,
                last_seen_at=datetime.now(timezone.utc) - timedelta(days=30),
            )
        )
        await session.commit()

    broken = {
        ("a", 2): _refusal(f"{HOST}/a?page=2"),
        ("a", 3): _refusal(f"{HOST}/a?page=3", status_code=500, retry_after=None),
    }
    for _ in range(STUCK_PAGE_RUNS):
        await run_source(SRC, _Shop(broken))
    assert (await _cursor("a")).next_page == 3  # page 2 passed over
    for _ in range(STUCK_PAGE_RUNS - 1):
        await run_source(SRC, _Shop(broken))
    run = await run_source(SRC, _Shop(broken))

    # Page 3 failed as long: the partition ends there, b is read, the cycle closes.
    assert any(
        "a p3: failed 3 runs in a row (500); the partition ends" in e for e in run.stats["errors"]
    )
    cycle = run.stats["cycle"]
    assert [e["page"] for e in cycle["skipped_pages"]["a"]] == [2, 3]
    assert cycle["skipped_pages"]["a"][1]["ended"] is True
    assert not run.stats.get("archived")
    async with SessionLocal() as session:
        gone = (
            await session.execute(select(Listing).where(Listing.external_id == "gone"))
        ).scalar_one()
    assert gone.status == ListingStatus.ACTIVE

    # The next cycle starts clean, but remembers page 3: one failure passes it over.
    cursor = await _cursor("a")
    assert (cursor.next_page, cursor.exhausted, cursor.skipped_pages) == (1, False, [])
    assert (cursor.failed_page, cursor.failed_runs) == (3, STUCK_PAGE_RUNS)


async def test_status_says_a_sweep_is_stuck_and_what_was_passed_over():
    broken = {("a", 2): _refusal(f"{HOST}/a?page=2")}
    await run_source(SRC, _Shop(broken))
    await run_source(SRC, _Shop(broken))
    async with SessionLocal() as session:
        data = await status.collect_sweep_progress(session, SRC)
    entry = data["sources"][0]
    assert entry["stuck"] == [("a", 2, 2)]
    assert status.stuck_lines(entry) == [
        "stuck on a page 2: the shop answered it with an error 2 runs in a row"
        f" (passed over after {STUCK_PAGE_RUNS})"
    ]

    await run_source(SRC, _Shop(broken))
    async with SessionLocal() as session:
        entry = (await status.collect_sweep_progress(session, SRC))["sources"][0]
    assert entry["stuck"] == []
    assert status.stuck_lines(entry) == [
        "passed over a page 2 after 3 failed runs (503); this cycle archives nothing"
    ]


# --------------------------------------------------------------------------- #
# The shop's Retry-After, through the real HTTP stack, across a restart
# --------------------------------------------------------------------------- #


class _HttpShop(_Shop):
    base_url = HOST
    polite_delay = 15.0

    async def fetch_page(self, partition: str, page: int) -> Page:
        async with http_mod.make_client() as client:
            await http_mod.get_json(client, f"{HOST}/{partition}", {"page": page})
        last = self.last if partition == "a" else 1
        return Page([_item(f"{partition}{page}")], has_more=page < last)


@pytest.fixture
def world(monkeypatch):
    """Every client routed to a scripted shop; sleeps recorded, not slept."""
    state = {"sent": [], "refuse": {}, "once": set()}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
        state["sent"].append(path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        if path in state["once"]:
            # Fails the first time it is asked, loads after: the flaky page.
            state["once"].discard(path)
            return httpx.Response(503, headers={"Retry-After": "86400"})
        if path in state["refuse"]:
            return httpx.Response(
                state.get("status", 503), headers={"Retry-After": state["refuse"][path]}
            )
        return httpx.Response(200, json={})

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


async def _seed_source() -> None:
    async with SessionLocal() as session:
        session.add(
            Source(
                source_id=SRC,
                adapter="fixture",
                enabled=True,
                supplier={"slug": SRC, "name": "Stuck Shop"},
                config={},
            )
        )
        await session.commit()


async def _next_night() -> None:
    """A day passes: the shop's hold is over, in memory and in the database."""
    http_mod._NOT_BEFORE.clear()
    http_mod._HEALTH.clear()
    async with SessionLocal() as session:
        await session.execute(delete(WorkerState).where(WorkerState.key == holds.STATE_KEY))
        await session.commit()


def _pages(world) -> list[str]:
    return [p for p in world["sent"] if p != "/robots.txt"]


async def _declared_as_run(session) -> dict:
    """The seeded row names the fixture adapter (one partition, ""); status must
    count the partitions of the shop these tests run, `a` and `b`."""
    return {
        "failed": None,
        "errors": {},
        "empty": False,
        "partitions": {SRC: 2},
        "keys": {SRC: ["a", "b"]},
    }


async def test_a_broken_page_is_passed_over_the_same_night_when_another_loads(world, monkeypatch):
    monkeypatch.setattr(status, "collect_declared_partitions", _declared_as_run)
    await _seed_source()
    world["refuse"]["/a?page=2"] = "86400"
    run = await run_source(SRC, _HttpShop())
    # Read once more, then the next page the sweep wants, in another partition,
    # is the check.
    assert _pages(world) == ["/a?page=1", "/a?page=2", "/a?page=2", "/b?page=1"]
    assert run.stats["page_retries"] == {"retried": 1, "loaded": 0}
    assert "stopped" not in run.stats
    cursor = await _cursor("a")
    assert (cursor.next_page, cursor.exhausted) == (3, False)
    entry = cursor.skipped_pages[0]
    assert (entry["page"], entry["status"], entry["checked"]) == (2, 503, "b p1")
    assert any(
        "a p2: broken (503), b p1 loaded after it; passed over" in e for e in run.stats["errors"]
    )
    async with SessionLocal() as session:
        entry = (await status.collect_sweep_progress(session, SRC))["sources"][0]
        stored = (await session.get(WorkerState, holds.STATE_KEY)).value
    assert status.stuck_lines(entry) == [
        "passed over a page 2 as broken (503; b p1 loaded after it); this cycle archives nothing"
    ]
    # The shop's wait still binds the page that asked for it, across a restart.
    assert set(stored) == {f"{HOST}/a?page=2"}

    world["sent"].clear()
    run = await run_source(SRC, _HttpShop())
    assert _pages(world) == ["/a?page=3", "/a?page=4"]
    assert run.stats["cycle"]["skipped_pages"]["a"][0]["page"] == 2

    # The next cycle starts within the 24 h: that page alone is not asked for.
    http_mod._NOT_BEFORE.clear()
    world["sent"].clear()
    run = await run_source(SRC, _HttpShop())
    assert _pages(world) == ["/a?page=1", "/b?page=1"]
    assert "stopped" not in run.stats
    assert (await _cursor("a")).next_page == 2


async def test_a_shop_that_is_down_is_left_alone_after_three_checks(world):
    """Every page fails: three are read twice and put aside, the fourth is the
    last check, and the fifth partition is never asked (7 page requests)."""
    await _seed_source()
    refused = ("a", "b", "c", "d", "e")
    world["refuse"].update({f"/{p}?page=1": "86400" for p in refused})

    class Five(_HttpShop):
        def partitions(self) -> list[str]:
            return list(refused)

    run = await run_source(SRC, Five())
    assert _pages(world) == [
        "/a?page=1",
        "/a?page=1",
        "/b?page=1",
        "/b?page=1",
        "/c?page=1",
        "/c?page=1",
        "/d?page=1",
    ]
    assert run.stats["stopped"].startswith("refused by its host")
    assert http_mod.held_for(HOST) > 86000
    for partition in ("a", "b", "c", "d"):
        cursor = await _cursor(partition)
        assert (cursor.next_page, cursor.failed_runs, cursor.skipped_pages) == (1, 1, [])


async def test_the_longer_wait_binds_when_the_check_fails_without_one(world):
    await _seed_source()
    world["refuse"].update({"/a?page=1": "86400", "/b?page=1": "900"})
    await run_source(SRC, _HttpShop())
    assert http_mod.held_for(HOST) > 86000


async def test_a_second_broken_page_in_a_run_is_checked_too(world):
    await _seed_source()
    world["refuse"].update({"/a?page=1": "86400", "/b?page=2": "86400"})

    class Three(_HttpShop):
        def partitions(self) -> list[str]:
            return ["a", "b", "c"]

        async def fetch_page(self, partition: str, page: int) -> Page:
            found = await super().fetch_page(partition, page)
            return Page(found.items, has_more=partition == "b" and page < 3)

    run = await run_source(SRC, Three())
    assert _pages(world) == [
        "/a?page=1",
        "/a?page=1",
        "/b?page=1",
        "/b?page=2",
        "/b?page=2",
        "/c?page=1",
    ]
    assert "stopped" not in run.stats
    assert (await _cursor("a")).next_page == 2
    assert (await _cursor("b")).next_page == 3
    assert [e["checked"] for e in (await _cursor("b")).skipped_pages] == ["c p1"]
    assert http_mod.held_for(HOST) == 0


async def test_several_broken_pages_waiting_are_cleared_by_one_that_loads(world):
    await _seed_source()
    world["refuse"].update({"/a?page=1": "86400", "/b?page=1": "86400"})

    class Three(_HttpShop):
        def partitions(self) -> list[str]:
            return ["a", "b", "c"]

    run = await run_source(SRC, Three())
    assert _pages(world) == ["/a?page=1", "/a?page=1", "/b?page=1", "/b?page=1", "/c?page=1"]
    assert "stopped" not in run.stats
    for partition in ("a", "b"):
        assert [e["checked"] for e in (await _cursor(partition)).skipped_pages] == ["c p1"]
    async with SessionLocal() as session:
        stored = (await session.get(WorkerState, holds.STATE_KEY)).value
    # Each page's wait binds that page alone.
    assert set(stored) == {f"{HOST}/a?page=1", f"{HOST}/b?page=1"}


async def test_a_page_that_loads_on_its_second_read_is_not_an_error(world):
    await _seed_source()
    world["once"].add("/a?page=2")
    run = await run_source(SRC, _HttpShop())
    assert _pages(world) == [
        "/a?page=1",
        "/a?page=2",
        "/a?page=2",
        "/a?page=3",
        "/a?page=4",
        "/b?page=1",
    ]
    assert not run.stats.get("errors")
    assert run.stats["page_retries"] == {"retried": 1, "loaded": 1}
    assert run.stats["requests"]["pages"] == 6
    assert http_mod.held_for(HOST) == 0
    cursor = await _cursor("a")
    assert (cursor.failed_page, cursor.skipped_pages) == (None, [])


async def test_at_most_three_pages_are_read_twice_a_run(world):
    await _seed_source()
    world["once"].update({"/a?page=1", "/a?page=2", "/a?page=3", "/a?page=4"})
    run = await run_source(SRC, _HttpShop())
    assert run.stats["page_retries"] == {"retried": 3, "loaded": 3}
    # The fourth is not read again: put aside, and b p1 clears it.
    assert _pages(world)[-2:] == ["/a?page=4", "/b?page=1"]
    assert [e["page"] for e in (await _cursor("a")).skipped_pages] == [4]


async def test_a_short_wait_is_not_read_again(world):
    """`_request` waits out and retries a wait under its cap itself."""
    await _seed_source()
    world["refuse"]["/a?page=2"] = "60"
    run = await run_source(SRC, _HttpShop())
    assert "page_retries" not in run.stats


async def test_a_run_cut_off_during_the_second_read_keeps_the_shops_wait(world):
    await _seed_source()
    world["refuse"]["/a?page=1"] = "86400"

    class Cut(_HttpShop):
        asked = 0

        async def fetch_page(self, partition: str, page: int) -> Page:
            self.asked += 1
            if self.asked == 2:
                raise asyncio.CancelledError
            return await super().fetch_page(partition, page)

    with pytest.raises(asyncio.CancelledError):
        await run_source(SRC, Cut())
    assert http_mod.held_for(HOST) > 86000


async def test_a_second_read_without_an_answer_still_counts_the_first(world):
    await _seed_source()
    world["refuse"]["/a?page=1"] = "86400"

    class One(_HttpShop):
        asked = 0

        def partitions(self) -> list[str]:
            return ["a"]

        async def fetch_page(self, partition: str, page: int) -> Page:
            self.asked += 1
            if self.asked == 2:
                raise httpx.ReadTimeout("no answer", request=httpx.Request("GET", f"{HOST}/a"))
            return await super().fetch_page(partition, page)

    await run_source(SRC, One())
    cursor = await _cursor("a")
    assert (cursor.failed_page, cursor.failed_runs) == (1, 1)
    assert http_mod.held_for(HOST) > 86000


@pytest.mark.parametrize("status_code", [403, 429])
async def test_a_refusal_aimed_at_us_is_never_checked(world, status_code):
    await _seed_source()
    world["status"] = status_code
    world["refuse"]["/a?page=1"] = "86400"
    await run_source(SRC, _HttpShop())
    assert (await _cursor("a")).skipped_pages == []
    if status_code == 429:
        assert _pages(world) == ["/a?page=1"]


async def test_with_nothing_to_check_it_with_the_page_still_takes_three_runs(world):
    """A shop of one category: nothing more is sent while the shop asked us to wait."""
    await _seed_source()
    world["refuse"]["/a?page=2"] = "86400"

    class One(_HttpShop):
        def partitions(self) -> list[str]:
            return ["a"]

    for night in range(1, STUCK_PAGE_RUNS + 1):
        world["sent"].clear()
        await run_source(SRC, One())
        assert _pages(world)[-1] == "/a?page=2"
        assert http_mod.held_for(HOST) > 86000
        assert (await _cursor("a")).failed_runs == night
        await _next_night()
    assert (await _cursor("a")).next_page == 3


async def test_a_run_cut_off_mid_check_keeps_the_shops_wait(world):
    await _seed_source()
    world["refuse"]["/a?page=1"] = "86400"

    class Cut(_HttpShop):
        async def fetch_page(self, partition: str, page: int) -> Page:
            if partition == "b":
                raise asyncio.CancelledError
            return await super().fetch_page(partition, page)

    with pytest.raises(asyncio.CancelledError):
        await run_source(SRC, Cut())
    assert http_mod.held_for(HOST) > 86000


async def test_a_retry_after_survives_a_worker_restart(world):
    await _seed_source()
    world["refuse"].update({"/a?page=1": "86400", "/b?page=1": "86400"})  # down
    await run_source(SRC, _HttpShop())
    async with SessionLocal() as session:
        stored = (await session.get(WorkerState, holds.STATE_KEY)).value
    until = datetime.fromisoformat(stored[HOST])
    assert timedelta(hours=23, minutes=59) < until - datetime.now(timezone.utc) <= timedelta(days=1)

    # A deploy restarts the worker: the process forgets, the database does not.
    http_mod._NOT_BEFORE.clear()
    world["sent"].clear()
    run = await run_source(SRC, _HttpShop())
    assert world["sent"] == []  # not even robots.txt
    assert run.stats["stopped"].startswith("refused by its host")


async def test_holds_merge_later_end_winning_and_drop_what_is_over(monkeypatch):
    monkeypatch.setattr(http_mod, "_NOT_BEFORE", {})
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        session.add(
            WorkerState(
                key=holds.STATE_KEY,
                value={
                    "https://over.test": (now - timedelta(minutes=1)).isoformat(),
                    "https://other.test": (now + timedelta(hours=2)).isoformat(),
                    HOST: (now + timedelta(hours=5)).isoformat(),
                },
            )
        )
        await session.commit()

    http_mod.restore_hold(HOST, 3600)  # shorter than what is stored
    async with SessionLocal() as session:
        await holds.remember(session, [HOST, "https://never-held.test"])
        await session.commit()
        stored = (await session.get(WorkerState, holds.STATE_KEY)).value
    assert set(stored) == {"https://other.test", HOST}
    assert datetime.fromisoformat(stored[HOST]) > now + timedelta(hours=4)

    http_mod._NOT_BEFORE.clear()
    async with SessionLocal() as session:
        restored = await holds.restore(session)
    assert set(restored) == {"https://other.test", HOST}
    assert 4.9 * 3600 < http_mod.held_for(HOST) <= 5 * 3600


def test_the_threshold_is_written_down():
    assert pipeline.STUCK_PAGE_RUNS >= 2  # one bad night is never enough
    assert pipeline.MAX_SKIPPED_PAGES >= 1
