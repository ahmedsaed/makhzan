"""worker.replay: a catalogue read earlier goes in as a `limit=` run's would, and
nothing is sent to the shop."""

from __future__ import annotations

import json
from decimal import Decimal

import httpx
import pytest
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import SourceType
from makhzan_schemas.models import IngestionRun, Listing, SourceCursor
from sqlalchemy import func, select

from worker import http as http_mod
from worker import pipeline, replay
from worker import robots as robots_mod
from worker.sources.base import Page, SourceAdapter, SupplierInfo


class _Shop(SourceAdapter):
    source_id = "replayed"
    source_type = SourceType.SCRAPED
    supplier = SupplierInfo(slug="replayed", name="Replayed")
    base_url = "https://replayed.test"
    polite_delay = 15.0
    placeholder_prices = frozenset({Decimal("1")})
    # A shop's per-run ceiling paces requests; a replay sends none.
    max_pages_per_run = 1

    def partitions(self) -> list[str]:
        return ["", "cpu"]

    async def fetch_page(self, partition: str, page: int) -> Page:
        raise AssertionError("a replay must never fetch")


def _line(partition: str, page: int, pid: str, price: str = "100 EGP") -> str:
    return json.dumps(
        {
            "source": "the-dump's-own-name",
            "external_id": pid,
            "source_url": f"https://replayed.test/p/{pid}",
            "title": f"Ryzen {pid} Processor",
            "price_text": price,
            "currency": "EGP",
            "availability_text": "In stock",
            "raw": {"stock_status": "In Stock"},
            "partition": partition,
            "page": page,
        }
    )


@pytest.fixture
def no_network(monkeypatch):
    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"a replay sent {request.url}")

    def make_client(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(refuse), **kwargs)

    monkeypatch.setattr(http_mod, "make_client", make_client)

    class _Robots:
        async def crawl_delay(self, *_):
            raise AssertionError("a replay asked for robots.txt")

        async def allowed(self, *_args, **_kw):
            raise AssertionError("a replay asked for robots.txt")

    monkeypatch.setattr(robots_mod, "ROBOTS", _Robots())


def test_a_dump_is_read_by_partition_and_page_and_a_repeated_page_counts_once(tmp_path):
    dump = tmp_path / "d.jsonl"
    dump.write_text(
        "\n".join(
            [
                _line("", 1, "a"),
                _line("", 1, "b"),
                _line("", 2, "c"),
                _line("", 1, "a"),  # the page read again after an outage
                _line("cpu", 1, "a"),
                "",
            ]
        )
    )
    pages = replay.load_dump(dump, "replayed")
    assert list(pages) == ["", "cpu"]
    assert [i.external_id for i in pages[""][1]] == ["a", "b"]
    assert [i.external_id for i in pages[""][2]] == ["c"]
    assert {i.source for p in pages.values() for items in p.values() for i in items} == {"replayed"}


def test_a_line_without_its_partition_is_an_error(tmp_path):
    dump = tmp_path / "d.jsonl"
    dump.write_text(json.dumps({"external_id": "a", "page": 1}) + "\n")
    with pytest.raises(ValueError, match="partition"):
        replay.load_dump(dump, "replayed")


async def test_a_replay_stores_the_catalogue_as_an_ephemeral_run_and_sends_nothing(
    tmp_path, no_network
):
    dump = tmp_path / "d.jsonl"
    dump.write_text(
        "\n".join(
            [
                _line("", 1, "a"),
                _line("", 1, "b", price="1 EGP"),  # the shop's placeholder
                _line("", 2, "c"),
                _line("", 4, "lost"),  # page 3 was never reached: not served
                _line("cpu", 1, "a"),
            ]
        )
    )
    adapter = _Shop()
    pages = replay.load_dump(dump, adapter.source_id)
    run = await replay.replay_into(adapter.source_id, adapter, pages, label="d.jsonl")

    assert run.items_seen == 4
    async with SessionLocal() as session:
        listings = {
            row.external_id: row for row in (await session.execute(select(Listing))).scalars()
        }
        cursors = await session.scalar(select(func.count()).select_from(SourceCursor))
        stored = await session.get(IngestionRun, run.id)
    assert set(listings) == {"a", "b", "c"}
    assert listings["a"].price == Decimal("100")
    assert listings["b"].price is None
    assert listings["b"].attributes["placeholder_price"] == "1"
    # Ephemeral, as every `limit=` run: no resume point. Nothing sent, and the
    # run says its pages came from a file.
    assert cursors == 0
    assert stored.stats["limit"] == replay.REPLAY_LIMIT
    assert stored.stats["pacing"]["requests"] == 0
    assert stored.stats["replay"] == {"dump": "d.jsonl", "sent": 0}


async def test_a_shop_with_listings_is_not_replayed_into(tmp_path, no_network):
    dump = tmp_path / "d.jsonl"
    dump.write_text(_line("", 1, "a"))
    adapter = _Shop()
    pages = replay.load_dump(dump, adapter.source_id)
    await replay.replay_into(adapter.source_id, adapter, pages, label="d.jsonl")
    with pytest.raises(replay.SourceHasListings):
        await replay.replay_into(adapter.source_id, _Shop(), pages, label="d.jsonl")
    run = await replay.replay_into(adapter.source_id, _Shop(), pages, label="d.jsonl", force=True)
    assert run.items_seen == 1


def test_preferred_categories_are_replayed_last_the_most_preferred_last():
    """A limit= run files a product under the last mapped category swept."""
    adapter = _Shop()
    adapter.preferred_categories = ("SSD", "RAM")
    order = replay.replay_order(adapter, ["", "ssd", "hdd", "ram", "cpu"])
    assert order == ["", "hdd", "cpu", "ram", "ssd"]


def test_the_pace_is_restored_after_a_replay():
    assert pipeline._pace is not replay._no_pause
