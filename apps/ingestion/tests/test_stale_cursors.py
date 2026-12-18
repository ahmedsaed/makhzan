"""A cursor for a partition the adapter no longer has is left over, and ignored.

Makers moved from the Store API (stock partitions `instock`, `outofstock`,
`onbackorder`) to its HTML catalogue (one partition, ``""``) on 2026-12-14. The
old cursors stayed: status counted "2/1 partitions" with a resume point nothing
would resume, and the cycle's end would have dated the new cycle from the old
`instock` cursor's start, eleven days earlier, which moves the archive cutoff and
the published `cycle_seconds` with it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import ListingStatus, SourceType
from makhzan_schemas.models import Listing, SourceCursor, Supplier
from sqlalchemy import select

from worker import status
from worker.pipeline import run_source
from worker.sources.base import Page, SourceAdapter, SupplierInfo

SRC = "switched-shop"


class _Shop(SourceAdapter):
    """One partition, ``""``, of one page."""

    source_id = SRC
    source_type = SourceType.SCRAPED
    supplier = SupplierInfo(slug=SRC, name="Switched Shop")
    polite_delay = 0

    def partitions(self) -> list[str]:
        return [""]

    async def fetch_page(self, partition: str, page: int) -> Page:
        item = RawItem(
            source=SRC,
            external_id="kept",
            title="Kept part",
            price_text="10 EGP",
            availability_text="In stock",
        )
        return Page([item], has_more=False)


async def _leftover(started: datetime) -> None:
    """The earlier adapter's cursor: mid-partition, its cycle long open."""
    async with SessionLocal() as session:
        session.add(
            SourceCursor(
                source=SRC,
                partition_key="instock",
                next_page=85,
                exhausted=False,
                cycle_started_at=started,
            )
        )
        await session.commit()


async def test_a_leftover_cursor_does_not_date_the_cycle():
    now = datetime.now(timezone.utc)
    await _leftover(now - timedelta(days=11))
    # Last seen five days ago, before this cycle began but after the leftover's
    # start: this cycle did not see it, so it goes.
    async with SessionLocal() as session:
        supplier = Supplier(slug=SRC, name="Switched Shop", source_type=SourceType.SCRAPED)
        session.add(supplier)
        await session.flush()
        session.add(
            Listing(
                supplier_id=supplier.id,
                source=SRC,
                source_type=SourceType.SCRAPED,
                external_id="gone",
                title_en="Gone part",
                currency="EGP",
                images=[],
                attributes={},
                status=ListingStatus.ACTIVE,
                confidence=1.0,
                last_seen_at=now - timedelta(days=5),
            )
        )
        await session.commit()

    run = await run_source(SRC, _Shop())

    cycle = run.stats["cycle"]
    assert datetime.fromisoformat(cycle["cycle_started_at"]) > now - timedelta(minutes=5)
    assert cycle["cycle_seconds"] < 300
    async with SessionLocal() as session:
        gone = (
            await session.execute(select(Listing).where(Listing.external_id == "gone"))
        ).scalar_one()
        leftover = (
            await session.execute(
                select(SourceCursor).where(
                    SourceCursor.source == SRC, SourceCursor.partition_key == "instock"
                )
            )
        ).scalar_one()
    assert gone.status == ListingStatus.ARCHIVED
    # Reset with the rest, so its old start dates nothing after this cycle
    # (`_cycle_start` and `_page_budget` read every row).
    assert (leftover.next_page, leftover.exhausted, leftover.cycle_started_at) == (1, False, None)


async def test_status_counts_only_the_adapters_partitions(monkeypatch):
    await _leftover(datetime.now(timezone.utc) - timedelta(days=11))
    async with SessionLocal() as session:
        session.add(
            SourceCursor(
                source=SRC,
                partition_key="",
                next_page=129,
                exhausted=False,
                cycle_started_at=datetime.now(timezone.utc) - timedelta(days=3),
            )
        )
        await session.commit()

    async def declared(session):
        return {
            "failed": None,
            "errors": {},
            "empty": False,
            "partitions": {SRC: 1},
            "keys": {SRC: [""]},
        }

    monkeypatch.setattr(status, "collect_declared_partitions", declared)
    async with SessionLocal() as session:
        entry = (await status.collect_sweep_progress(session, SRC))["sources"][0]
    assert (entry["done"], entry["total"]) == (0, 1)
    assert entry["pending"] == [("", 129)]
    assert entry["cycle_started_at"] > datetime.now(timezone.utc) - timedelta(days=4)
