"""A source with `ai_matching = false`: shown and grouped by the rules, out of AI matching.

The owner's guard for shops whose titles the judges are not yet tested on
(Arabic-only, 2026-12-06): nothing of the shop is hidden, but its listings are
offered to no producer, a queued job naming one is cancelled at lease (the
broker's test, in the API suite), the regroup reads no AI decision involving
one, and an imported backlog writes none. The shops and listings are fictional.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from makhzan_schemas.ai import candidates as producers
from makhzan_schemas.ai.decisions import load_ai_same
from makhzan_schemas.ai.mode import set_ai_mode
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import SourceType
from makhzan_schemas.grouping import rebuild_products
from makhzan_schemas.models import (
    AiDecision,
    AiListingState,
    Listing,
    Source,
    SourceCursor,
    Supplier,
)
from makhzan_schemas.overrides import Overrides, pair
from sqlalchemy import func, select, update
from test_ai_import import H2O, PPLX, _lines, _quiet, _write
from test_grouping_ai import _decision, _effects
from test_hidden_source import _file
from worker import status
from worker.ai_import import import_scores, verify
from worker.sources.sync import read_sources, sync_sources

T0 = datetime(2026, 1, 1, tzinfo=UTC)


async def _shop(slug: str, *, ai_matching: bool = True) -> Supplier:
    supplier = Supplier(id=uuid.uuid4(), slug=slug, name=slug, source_type=SourceType.SCRAPED)
    source = Source(
        source_id=slug,
        adapter="woocommerce",
        base_url=f"https://{slug}.test",
        ai_matching=ai_matching,
        supplier={"slug": slug, "name": slug},
        config={},
    )
    async with SessionLocal() as session:
        session.add_all([supplier, source])
        await session.commit()
    return supplier


async def _listing(shop: Supplier, title: str, part_number: str | None = None) -> uuid.UUID:
    listing = Listing(
        id=uuid.uuid4(),
        supplier_id=shop.id,
        source=shop.slug,
        source_type=SourceType.SCRAPED,
        external_id=str(uuid.uuid4()),
        domain="electronics",
        title_en=title,
        part_number=part_number,
        price=Decimal("100"),
        images=[],
        attributes={},
        first_seen_at=T0,
    )
    async with SessionLocal() as session:
        session.add(listing)
        await session.commit()
    return listing.id


async def _set_ai_matching(slug: str, value: bool) -> None:
    async with SessionLocal() as session:
        await session.execute(
            update(Source).where(Source.source_id == slug).values(ai_matching=value)
        )
        await session.commit()


async def _product_of(listing_id: uuid.UUID) -> uuid.UUID | None:
    async with SessionLocal() as session:
        return await session.scalar(select(Listing.product_id).where(Listing.id == listing_id))


async def _rebuild() -> dict:
    async with SessionLocal() as session:
        stats = await rebuild_products(session)
        await session.commit()
        return stats


# --------------------------------------------------------------------------- #
# sources.toml
# --------------------------------------------------------------------------- #


def test_ai_matching_is_a_column_and_defaults_to_true(tmp_path):
    (row,) = read_sources(_file(tmp_path, ""))
    assert row.ai_matching is True
    (row,) = read_sources(_file(tmp_path, "ai_matching = false"))
    assert row.ai_matching is False and row.listed is True
    # A column, so never passed to the adapter as a setting.
    assert "ai_matching" not in row.config


def test_ai_matching_must_be_a_boolean(tmp_path):
    with pytest.raises(ValueError, match="ai_matching must be true or false"):
        read_sources(_file(tmp_path, 'ai_matching = "no"'))


async def test_the_sync_writes_ai_matching_both_ways(tmp_path):
    async with SessionLocal() as session:
        await sync_sources(session, read_sources(_file(tmp_path, "ai_matching = false")))
    async with SessionLocal() as session:
        assert await session.scalar(select(Source.ai_matching)) is False
    # Removing the key brings it back in: the file is the only writer.
    async with SessionLocal() as session:
        report = await sync_sources(session, read_sources(_file(tmp_path, "")))
    assert report["updated"] == ["shop-a"]
    async with SessionLocal() as session:
        assert await session.scalar(select(Source.ai_matching)) is True


# --------------------------------------------------------------------------- #
# The producers
# --------------------------------------------------------------------------- #


async def test_the_candidates_and_backlog_skip_an_opted_out_source():
    shop_a, out = await _shop("shop-a"), await _shop("shop-b", ai_matching=False)
    a = await _listing(shop_a, "carbon film resistor 10k ohm")
    await _listing(out, "carbon film resistor 10k ohm quarter watt")
    async with SessionLocal() as session:
        catalogue = await producers.load_catalogue(session)
        assert [x.id for x in catalogue.listings] == [a]
        await producers.daily(session)  # baseline
        result = await producers.backlog(session)
        await session.commit()
        assert result["queued"] == 0
        assert list(await session.scalars(select(AiListingState.listing_id))) == [a]
    # Back in: new to `ai_listing_state`, so found by the next run.
    await _set_ai_matching("shop-b", True)
    async with SessionLocal() as session:
        result = await producers.backlog(session)
        await session.commit()
        assert result["queued"] == 1
        assert await session.scalar(select(func.count()).select_from(AiListingState)) == 2


async def test_the_audit_skips_a_rules_merged_pair_with_an_opted_out_listing():
    shop_a, shop_b = await _shop("shop-a"), await _shop("shop-b")
    await _listing(shop_a, "Example gear motor XQ130", "XQ130")
    await _listing(shop_b, "Example gear motor XQ130", "XQ130")
    await _rebuild()
    async with SessionLocal() as session:
        assert len(await producers.AuditTrigger().produce(session)) == 1
    await _set_ai_matching("shop-b", False)
    async with SessionLocal() as session:
        assert await producers.AuditTrigger().produce(session) == []


async def test_the_rescore_skips_a_decision_naming_an_opted_out_listing():
    shop_a, shop_b = await _shop("shop-a"), await _shop("shop-b")
    a = await _listing(shop_a, "carbon film resistor 10k ohm")
    b = await _listing(shop_b, "carbon film resistor 10k ohm quarter watt")
    async with SessionLocal() as session:
        await producers.daily(session)  # records both listings' hashes
        await session.commit()
    # Stands for text other than today's: owed a re-score while both are in.
    await _decision(a, b)
    async with SessionLocal() as session:
        trigger = producers.RescoreTrigger()
        assert len(await trigger.produce(session)) == 1 and trigger.counts["text"] == 1
    await _set_ai_matching("shop-b", False)
    async with SessionLocal() as session:
        assert await producers.RescoreTrigger().produce(session) == []


# --------------------------------------------------------------------------- #
# The regroup
# --------------------------------------------------------------------------- #


async def test_the_regroup_reads_no_decision_naming_an_opted_out_listing():
    shop_a, out = await _shop("shop-a"), await _shop("shop-b", ai_matching=False)
    a = await _listing(shop_a, "Example ultrasonic ranging sensor")
    b = await _listing(out, "Distance meter board, sonar")
    decision = await _decision(a, b)
    async with SessionLocal() as session:
        await set_ai_mode(session, "live")
        await session.commit()
    stats = await _rebuild()
    # Shown and grouped as usual, by the rules alone: two products.
    assert await _product_of(a) is not None and await _product_of(b) is not None
    assert await _product_of(a) != await _product_of(b)
    assert stats.get("ai_pairs", 0) == 0
    assert (await _effects())[decision][:2] == ("inactive", None)

    # Back in, the same decision acts.
    await _set_ai_matching("shop-b", True)
    await _rebuild()
    assert await _product_of(a) == await _product_of(b)
    assert (await _effects())[decision][:2] == ("in_effect", None)


async def test_a_first_judge_no_naming_an_opted_out_listing_is_not_read_either():
    shop_a, out = await _shop("shop-a"), await _shop("shop-b", ai_matching=False)
    a = await _listing(shop_a, "Example rotary knob encoder")
    b = await _listing(out, "Example servo tester")
    await _decision(a, b, outcome="not_same", first=0.01)
    async with SessionLocal() as session:
        assert (await load_ai_same(session, Overrides())).no == frozenset()
    await _set_ai_matching("shop-b", True)
    async with SessionLocal() as session:
        assert (await load_ai_same(session, Overrides())).no == {pair(a, b)}


# --------------------------------------------------------------------------- #
# ./makhzan ai import
# --------------------------------------------------------------------------- #


async def test_the_import_stores_the_scores_but_decides_no_opted_out_pair(tmp_path):
    shop_a, shop_b = await _shop("shop-a"), await _shop("shop-b")
    out = await _shop("shop-c", ai_matching=False)
    one = await _listing(shop_a, "Example sensor module XY-1")
    two = await _listing(shop_b, "XY-1 example sensor module")
    three = await _listing(out, "XY-1 sensor module example")
    h2o = await _lines(one, two, H2O, 0.9, 0.85) + await _lines(one, three, H2O, 0.9, 0.85)
    pplx = await _lines(one, two, PPLX, 0.99, 0.96) + await _lines(one, three, PPLX, 0.99, 0.96)
    directory = _write(tmp_path, h2o, pplx)

    report = await import_scores(directory, log=_quiet)
    assert report.inserted == 8  # every score kept, as evidence
    assert report.outside_ai == 1 and dict(report.written) == {"same": 1}
    assert report.as_dict()["pairs_source_out_of_ai_matching"] == 1
    async with SessionLocal() as session:
        decided = list(await session.execute(select(AiDecision.listing_a, AiDecision.listing_b)))
    assert [tuple(row) for row in decided] == [pair(one, two)]
    checked = await verify(directory)
    assert checked.mismatches == [] and checked.outside_ai == 1


# --------------------------------------------------------------------------- #
# make status / the admin dashboard
# --------------------------------------------------------------------------- #


async def test_status_says_a_source_is_out_of_ai_matching():
    await _shop("shop-a")
    await _shop("shop-b", ai_matching=False)
    async with SessionLocal() as session:
        session.add_all(
            [SourceCursor(source=s, partition_key="", next_page=1) for s in ("shop-a", "shop-b")]
        )
        await session.commit()
        progress = await status.collect_sweep_progress(session, None)
    assert {e["source"]: (e["no_ai"], e["hidden"]) for e in progress["sources"]} == {
        "shop-a": (False, False),
        "shop-b": (True, False),
    }
