"""`makhzan_schemas.ai.status`'s "re-scores due", read leaner for the admin's AI view.

`_rescore_due` once read every open job to tell which due pairs had one; with a queue of
hundreds of thousands that was most of the AI view's time. It now looks up only the due
pairs' jobs, and reads the content hashes only of the decisions D30 may keep. These tests
hold it to the counts the previous code gave (kept below, as it was, as the reference)
over a mixed table, and `./makhzan ai status`'s text to what it printed. The shops and
listings are fictional.
"""

from __future__ import annotations

import hashlib
import random
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from makhzan_schemas.ai import fields as content_fields
from makhzan_schemas.ai import status
from makhzan_schemas.ai.decisions import STANDING
from makhzan_schemas.ai.pipelines import SAME as SAME_OUTCOME
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import ListingStatus, SourceType
from makhzan_schemas.models import (
    AiContentFields,
    AiDecision,
    AiJob,
    AiListingState,
    AiModelVersion,
    Listing,
    Supplier,
)
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import aliased


async def _reference_rescore_due(session, judges: dict) -> dict:
    """`status._rescore_due` as it was before it was made leaner: every open job read."""
    sa, sb = aliased(AiListingState), aliased(AiListingState)
    la, lb = aliased(Listing), aliased(Listing)
    changed = or_(
        AiDecision.content_sha256_a.is_distinct_from(sa.content_sha256),
        AiDecision.content_sha256_b.is_distinct_from(sb.content_sha256),
    )
    rows = (
        await session.execute(
            select(
                AiDecision.pipeline,
                AiDecision.listing_a,
                AiDecision.listing_b,
                AiDecision.scores,
                changed,
                AiDecision.outcome,
                AiDecision.content_sha256_a,
                sa.content_sha256,
                AiDecision.content_sha256_b,
                sb.content_sha256,
            )
            .join(sa, sa.listing_id == AiDecision.listing_a)
            .join(sb, sb.listing_id == AiDecision.listing_b)
            .join(la, and_(la.id == AiDecision.listing_a, la.status == ListingStatus.ACTIVE))
            .join(lb, and_(lb.id == AiDecision.listing_b, lb.status == ListingStatus.ACTIVE))
            .where(AiDecision.state == STANDING)
        )
    ).all()
    maps = await content_fields.load(
        session,
        (
            h
            for row in rows
            if row[4] and row[5] != SAME_OUTCOME
            for h in (row[6], row[7], row[8], row[9])
        ),
    )
    due = []
    kept = 0
    for pipeline_name, a, b, scores, changed, outcome, da, na, db, nb in rows:
        judged = any(
            judges.get((pipeline_name, name)) != (entry or {}).get("model_version_id")
            for name, entry in (scores or {}).items()
        )
        if (
            changed
            and outcome != SAME_OUTCOME
            and content_fields.kept_by_rule(
                ((da and bytes(da), na and bytes(na)), (db and bytes(db), nb and bytes(nb))), maps
            )
        ):
            changed = False
            kept += 1
        if changed or judged:
            due.append((pipeline_name, a, b))
    if not due:
        return {"due": 0, "open_job": 0, "dead_job": 0, "no_job": 0, "kept_by_rule": kept}
    jobs = await session.execute(
        select(AiJob.pipeline, AiJob.listing_a, AiJob.listing_b, AiJob.status).where(
            AiJob.status.in_(("queued", "leased", "dead"))
        )
    )
    status_of: dict[tuple, set[str]] = {}
    for pipeline_name, a, b, job_status in jobs:
        status_of.setdefault((pipeline_name, a, b), set()).add(job_status)
    out = {"due": len(due), "open_job": 0, "dead_job": 0, "no_job": 0, "kept_by_rule": kept}
    for key in due:
        seen = status_of.get(key, set())
        if seen & {"queued", "leased"}:
            out["open_job"] += 1
        elif "dead" in seen:
            out["dead_job"] += 1
        else:
            out["no_job"] += 1
    return out


def _sha(n: int) -> bytes:
    return hashlib.sha256(f"text {n}".encode()).digest()


#: Field maps by text: 1 only gains fields over 0, 2 changes one of 0's, 3 has no map.
MAPS = {
    0: {"title": "t0", "brand": "b0"},
    1: {"title": "t0", "brand": "b0", "spec:Voltage": "v5"},
    2: {"title": "t9", "brand": "b0"},
    4: {"title": "t4"},
    5: {"title": "t4", "description": "d5"},
}


async def _mixed_table(seed: int) -> None:
    """Listings, their current texts, maps, standing and other decisions, and jobs of every
    status in two pipelines: each branch of the count taken somewhere."""
    rng = random.Random(seed)
    async with SessionLocal() as session:
        versions = [
            AiModelVersion(
                model=model,
                model_version=f"{model}-v{n}",
                prompt_version="p",
                weights_revision="w",
            )
            for n, model in enumerate(("h2o", "pplx", "h2o"))
        ]
        session.add_all(versions)
        shop = Supplier(
            id=uuid.uuid4(), slug="shop-a", name="shop-a", source_type=SourceType.SCRAPED
        )
        session.add(shop)
        listings = []
        for n in range(40):
            listing = Listing(
                id=uuid.uuid4(),
                supplier_id=shop.id,
                source="shop-a",
                source_type=SourceType.SCRAPED,
                external_id=f"x{n}",
                domain="electronics",
                title_en=f"example part {n}",
                price=Decimal("10"),
                images=[],
                attributes={},
                status=ListingStatus.ARCHIVED if n % 13 == 12 else ListingStatus.ACTIVE,
            )
            listings.append(listing)
        session.add_all(listings)
        await session.flush()
        now_text = {}
        for listing in listings:
            if rng.random() < 0.9:  # some have no state yet
                now_text[listing.id] = rng.choice((0, 1, 2, 3, 4, 5))
                session.add(
                    AiListingState(listing_id=listing.id, content_sha256=_sha(now_text[listing.id]))
                )
        session.add_all(
            AiContentFields(
                content_sha256=_sha(n),
                fields_version=content_fields.FIELDS_VERSION,
                fields=fields,
            )
            for n, fields in MAPS.items()
        )
        ids = sorted(listing.id for listing in listings)
        pairs = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1 :]]
        rng.shuffle(pairs)
        stage_entries = (
            lambda: {"model": "h2o", "model_version_id": versions[0].id},
            lambda: {"model": "h2o", "model_version_id": versions[2].id},
            lambda: {"model": "pplx", "model_version_id": versions[1].id},
            lambda: {"model": "h2o"},
            lambda: None,
        )
        for n, (a, b) in enumerate(pairs[:150]):
            scores = {"h2o": rng.choice(stage_entries)()}
            if rng.random() < 0.5:
                scores["pplx"] = rng.choice(stage_entries)()
            if rng.random() < 0.05:
                scores["retired-stage"] = rng.choice(stage_entries)()
            state = rng.choice((STANDING,) * 8 + ("stale", "revoked"))
            session.add(
                AiDecision(
                    pipeline="match" if n % 5 else "match:computer-hardware",
                    listing_a=a,
                    listing_b=b,
                    outcome=rng.choice(("same", "not_same")),
                    decided_by="h2o",
                    scores=scores,
                    policy_version="p",
                    content_sha256_a=_sha(rng.choice((now_text.get(a, 0), 0, 4))),
                    content_sha256_b=_sha(rng.choice((now_text.get(b, 0), 0, 4))),
                    state=state,
                    revoked_at=datetime.now(UTC) if state == "revoked" else None,
                )
            )
        # Jobs: of decided pairs and of others, in the decisions' pipeline or another.
        open_keys = set()
        for a, b in pairs[:220]:
            for _ in range(rng.choice((0, 1, 2, 3))):
                job = AiJob(
                    pipeline=rng.choice(("match", "match", "match:computer-hardware", "audit")),
                    stage=rng.choice(("h2o", "pplx")),
                    reason="candidates",
                    model_version_id=rng.choice(versions).id,
                    listing_a=a,
                    listing_b=b,
                    priority=60,
                    status=rng.choice(("queued", "leased", "dead", "done", "cancelled")),
                )
                if job.status in ("queued", "leased"):
                    key = (job.pipeline, job.stage, job.model_version_id, a, b)
                    if key in open_keys:  # one open job a pair, stage and judge
                        continue
                    open_keys.add(key)
                    job.lease_id = uuid.uuid4() if job.status == "leased" else None
                session.add(job)
        await session.commit()


def _judges_sets(versions: list[int]) -> list[dict]:
    h2o, pplx, h2o_new = versions
    pipelines = ("match", "match:computer-hardware", "audit")
    return [
        {(p, s): j for p in pipelines for s, j in (("h2o", h2o), ("pplx", pplx))},
        {(p, s): j for p in pipelines for s, j in (("h2o", h2o_new), ("pplx", pplx))},
        {(p, s): None for p in pipelines for s in ("h2o", "pplx")},
        {("match", "h2o"): h2o},
    ]


async def test_the_counts_are_the_previous_codes_over_a_mixed_table():
    seen_branches = {"due": 0, "open_job": 0, "dead_job": 0, "no_job": 0, "kept_by_rule": 0}
    seen_pipelines: set[str] = set()
    for seed in (1, 2, 3):
        async with SessionLocal() as session:
            await session.execute(AiJob.__table__.delete())
            await session.execute(AiDecision.__table__.delete())
            await session.execute(AiListingState.__table__.delete())
            await session.execute(AiContentFields.__table__.delete())
            await session.execute(Listing.__table__.delete())
            await session.execute(Supplier.__table__.delete())
            await session.execute(AiModelVersion.__table__.delete())
            await session.commit()
        await _mixed_table(seed)
        async with SessionLocal() as session:
            versions = sorted(await session.scalars(select(AiModelVersion.id)))
            for judges in _judges_sets(versions):
                got = await status._rescore_due(session, judges)
                want = await _reference_rescore_due(session, judges)
                by_pipeline = got.pop("by_pipeline")
                assert got == want, (seed, judges)
                assert list(got) == list(want)  # and in the order status prints them
                # The per-pipeline counts (the dashboard's departments) add up to them.
                for key in ("due", "open_job", "dead_job", "no_job"):
                    assert sum(e[key] for e in by_pipeline.values()) == got[key], key
                for key, n in got.items():
                    seen_branches[key] += n
                seen_pipelines.update(name for name, e in by_pipeline.items() if e["due"])
    # The table reaches every branch of the count, or the comparison proves little.
    assert all(seen_branches.values()), seen_branches
    assert len(seen_pipelines) > 1, seen_pipelines


async def test_nothing_due_is_all_zeros():
    async with SessionLocal() as session:
        got = await status._rescore_due(session, {})
        assert got.pop("by_pipeline") == {}
        assert got == await _reference_rescore_due(session, {})


async def test_ai_status_text_is_what_it_printed(monkeypatch):
    await _mixed_table(7)
    async with SessionLocal() as session:
        # One transaction: both read at the same `now()`, so the ages match too.
        got = await status.collect(session)
        monkeypatch.setattr(status, "_rescore_due", _reference_rescore_due)
        want = await status.collect(session)
    # The reference has no per-pipeline breakdown (added for the dashboard); the rest is equal.
    assert got["rescore_due"].pop("by_pipeline")
    assert got == want
    assert status.format_text(got) == status.format_text(want)
    assert "re-score due" in status.format_text(got)


async def test_the_dashboard_may_reuse_the_counts_for_a_while():
    await _mixed_table(11)
    status.forget_rescore_due()
    try:
        async with SessionLocal() as session:
            first = (await status.collect(session, rescore_max_age=60))["rescore_due"]
        async with SessionLocal() as session:
            await session.execute(AiDecision.__table__.delete())
            await session.commit()
        fresh = {
            "due": 0,
            "open_job": 0,
            "dead_job": 0,
            "no_job": 0,
            "kept_by_rule": 0,
            "by_pipeline": {},
        }
        async with SessionLocal() as session:
            # The CLI and the broker read it fresh, always.
            assert (await status.collect(session))["rescore_due"] == fresh
            # The dashboard, within the minute, gets what it read.
            assert (await status.collect(session, rescore_max_age=60))["rescore_due"] == first
            # Not once forgotten (a decision revoked from the dashboard), nor once too old.
            status.forget_rescore_due()
            assert (await status.collect(session, rescore_max_age=60))["rescore_due"] == fresh
            assert (await status.collect(session, rescore_max_age=1e-9))["rescore_due"] == fresh
        assert first != fresh
    finally:
        status.forget_rescore_due()
