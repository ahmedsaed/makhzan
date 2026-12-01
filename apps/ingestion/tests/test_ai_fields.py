"""D30 (owner, 2026-12-01): a "not same" whose text only gained information is not
re-scored, and a text-changed "not same" re-score queues below new candidates (55).

Fictional shops and listings; no model runs: scores are inserted as a worker would post them.
"""

from __future__ import annotations

import importlib.util
import uuid

import pytest
from decimal import Decimal
from pathlib import Path

from makhzan_schemas.ai import candidates as producers
from makhzan_schemas.ai import fields, flow, triggers
from makhzan_schemas.ai.pipelines import SAME
from makhzan_schemas.ai.prompt import PROMPT_VERSIONS
from makhzan_schemas.ai.status import collect
from makhzan_schemas.ai.triggers import PairRequest, enqueue
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import SourceType
from makhzan_schemas.models import AiContentFields, AiDecision, Listing
from makhzan_schemas.overrides import pair
from sqlalchemy import delete, select, text, update
from test_ai_triggers import _daily as _producers_only
from test_ai_triggers import _decide, _jobs, _score_all, _shop

SPECS = {"Resistance": "270000Ω", "Tolerance": "1%"}


def _rec(**over) -> dict:
    base = {
        "id": "x",
        "title": "Carbon film resistor 270k",
        "category": "Resistors",
        "brand": None,
        "part_number": None,
        "specs": dict(SPECS),
        "description": "A resistor.",
    }
    return {**base, **over}


def test_the_prompt_versions_are_untouched():
    assert PROMPT_VERSIONS == {"K2-150": "K2-150@6aef2c6c", "K1-full": "K1-full@6aef2c6c"}


def test_field_map_and_only_added():
    before = fields.field_map(_rec(), None)
    assert set(before) == {"title", "category", "description", "spec:Resistance", "spec:Tolerance"}
    added = fields.field_map(_rec(specs={**SPECS, "Power": "0.25W"}, brand="Vishay"), "مقاومة")
    assert fields.only_added(before, added)
    assert not fields.only_added(added, before)  # removing is not adding
    for changed in (
        _rec(specs={**SPECS, "Resistance": "270kΩ"}),  # reformatted: no unit folding
        _rec(specs={"Resistance": "270000Ω"}),  # a key removed
        _rec(specs={"resistance": "270000Ω", "Tolerance": "1%"}),  # a key re-cased
        _rec(description="A resistor. Works well with: capacitors."),  # appended free text
        _rec(category="Potentiometers"),
        _rec(title="Carbon film resistor 270k 10 pcs"),
    ):
        assert not fields.only_added(before, fields.field_map(changed, None)), changed
    # A field going from not stated to stated is an addition.
    assert fields.only_added(
        fields.field_map(_rec(description=""), None), fields.field_map(_rec(), None)
    )
    # Whitespace the block collapses is not a change.
    assert fields.field_map(_rec(description="A  resistor. "), None) == before


def test_kept_by_rule_needs_both_maps():
    a1, a2, b1 = b"a1" * 16, b"a2" * 16, b"b1" * 16
    old, new = fields.field_map(_rec(), None), fields.field_map(_rec(brand="Yageo"), None)
    assert fields.kept_by_rule([(a1, a2), (b1, b1)], {a1: old, a2: new})
    assert not fields.kept_by_rule([(a1, a2), (b1, b1)], {a2: new})  # no map of what was judged
    assert not fields.kept_by_rule([(a1, a2)], {a1: new, a2: old})


async def _listing(shop, title, specs) -> uuid.UUID:
    listing = Listing(
        id=uuid.uuid4(),
        supplier_id=shop.id,
        source=shop.slug,
        source_type=SourceType.SCRAPED,
        external_id=str(uuid.uuid4()),
        domain="electronics",
        title_en=title,
        price=Decimal("10"),
        images=[],
        attributes={"specs": specs},
    )
    async with SessionLocal() as session:
        session.add(listing)
        await session.commit()
    return listing.id


async def _set(y, **values) -> None:
    async with SessionLocal() as session:
        await session.execute(update(Listing).where(Listing.id == y).values(**values))
        await session.commit()


async def _pair(*, outcome, description=None) -> tuple:
    """Two listings with a standing decision of `outcome`; the next run sees no change."""
    a, b = await _shop("shop-a"), await _shop("shop-b")
    x = await _listing(a, "carbon film resistor 270k ohm", {"Resistance": "270000Ω"})
    y = await _listing(b, "carbon film resistor 270k ohm 1/4w", dict(SPECS))
    if description:
        await _set(y, description_en=description)
    await _daily()  # baseline
    await _score_all(x, y, h2o=0.9 if outcome == SAME else 0.1)
    decision = await _decide(x, y)
    assert decision.outcome == outcome
    await _daily()
    assert await _jobs() == []
    return x, y


async def _daily() -> list[dict]:
    """As the worker runs them: the maps in their own committed transaction, then the
    producers in theirs."""
    async with SessionLocal() as session:
        step = await producers.record_current_fields(session)
        await session.commit()
    return [{"trigger": "content fields", **step}, *await _producers_only()]


def _rescore(out: list[dict]) -> dict:
    return next(r for r in out if r.get("trigger") == "rescore")


async def test_a_not_same_whose_text_only_gained_fields_is_not_rescored():
    x, y = await _pair(outcome="not_same")
    await _set(y, attributes={"specs": {**SPECS, "Power": "0.25W", "Mounting": "THT"}})
    for _ in range(2):  # and stays so, run after run
        rescore = _rescore(await _daily())
        assert rescore["kept_by_rule"] == 1 and rescore.get("text", 0) == 0
        assert await _jobs() == []
    async with SessionLocal() as session:
        due = (await collect(session))["rescore_due"]
    assert (due["due"], due["kept_by_rule"]) == (0, 1)
    # The decision keeps the hashes it was about: a later real change is still caught.
    await _set(
        y,
        attributes={"specs": {"Resistance": "270kΩ", "Tolerance": "1%", "Power": "0.25W"}},
    )
    rescore = _rescore(await _daily())
    assert rescore["text"] == 1
    [job] = await _jobs()
    assert (job.priority, job.reason) == (triggers.RESCORE_CHANGED, "rescore") == (55, "rescore")


async def test_a_description_stated_after_the_decision_is_an_addition():
    """The judge saw no description: one appearing later, and edits to it, add information
    relative to what was judged (the comparison is always with the judged text)."""
    x, y = await _pair(outcome="not_same")
    await _set(y, description_en="Carbon film resistor.")
    assert _rescore(await _daily())["kept_by_rule"] == 1
    await _set(y, description_en="Carbon film resistor, 1% tolerance.")
    assert _rescore(await _daily())["kept_by_rule"] == 1
    assert await _jobs() == []


async def test_a_same_is_rescored_whatever_was_added():
    x, y = await _pair(outcome=SAME)
    await _set(y, attributes={"specs": {**SPECS, "Power": "0.25W"}})
    assert _rescore(await _daily())["text"] == 1
    [job] = await _jobs()
    assert job.priority == triggers.RESCORE_SAME == 100


@pytest.mark.parametrize(
    "change",
    [
        {"attributes": {"specs": {"Resistance": "270kΩ", "Tolerance": "1%"}}},  # reformatted
        {"attributes": {"specs": {"Resistance": "270000Ω"}}},  # a key removed
        {"description_en": "Carbon film resistor. Works well with: capacitors."},
        {"title_en": "carbon film resistor 270k ohm 10 pcs"},
    ],
)
async def test_a_real_change_to_a_not_same_is_rescored_at_55(change):
    # The judge saw a description, so an edit to it (even appended text) is a change.
    x, y = await _pair(outcome="not_same", description="Carbon film resistor.")
    await _set(y, **change)
    assert _rescore(await _daily())["text"] == 1
    [job] = await _jobs()
    assert job.priority == 55


async def test_a_decision_whose_judged_text_has_no_map_is_rescored():
    x, y = await _pair(outcome="not_same")
    async with SessionLocal() as session:
        await session.execute(delete(AiContentFields))  # as for a decision made before D30
        await session.commit()
    await _set(y, attributes={"specs": {**SPECS, "Power": "0.25W"}})
    assert _rescore(await _daily())["text"] == 1
    [job] = await _jobs()
    assert job.priority == 55


async def test_maps_nobody_names_are_pruned():
    x, y = await _pair(outcome="not_same")
    async with SessionLocal() as session:
        decision = await session.scalar(select(AiDecision))
        kept = {decision.content_sha256_a, decision.content_sha256_b}
    await _set(y, attributes={"specs": {**SPECS, "Power": "0.25W"}})
    await _daily()
    await _set(y, attributes={"specs": {**SPECS, "Power": "0.5W"}})
    await _daily()
    # Pruning runs before the producers record the new text, so the 0.25W map, still the
    # last recorded text then, goes one run later.
    await _daily()
    async with SessionLocal() as session:
        stored = set(await session.scalars(select(AiContentFields.content_sha256)))
    # The judged texts and the current ones; the intermediate 0.25W text is gone.
    assert kept <= stored and len(stored) == 3


async def test_a_judge_switch_not_same_raised_by_a_text_change_goes_to_55():
    """A "not same" queued at 30 for a new judge is raised to 55, not 60, when its text then
    changes; a new candidate (60) still comes first."""
    a, b = await _shop("shop-a"), await _shop("shop-b")
    x = await _listing(a, "carbon film resistor 10k", {})
    y = await _listing(b, "carbon film resistor 10k 1/4w", {})
    v = await _listing(b, "ceramic capacitor 100nf", {})
    async with SessionLocal() as session:
        await enqueue(session, [PairRequest(x, y, "match", triggers.RESCORE_VERSION, "rescore")])
        await enqueue(session, [PairRequest(x, v, "match", triggers.CANDIDATE, "candidates")])
        await session.commit()
    async with SessionLocal() as session:
        await enqueue(session, [PairRequest(y, x, "match", triggers.RESCORE_CHANGED, "rescore")])
        await session.commit()
    got = {(j.listing_a, j.listing_b): (j.priority, j.reason) for j in await _jobs()}
    assert got == {pair(x, y): (55, "rescore"), pair(x, v): (60, "candidates")}


async def test_the_map_step_commits_on_its_own_and_the_producers_write_no_maps():
    """The producers' long transaction must not hold map rows the broker's decisions also
    write (review, 2026-12-01): only `record_current_fields` stores current texts' maps."""
    x, y = await _pair(outcome="not_same")
    await _set(y, attributes={"specs": {**SPECS, "Power": "0.25W"}})
    async with SessionLocal() as session:
        before = set(await session.scalars(select(AiContentFields.content_sha256)))
    await _producers_only()
    async with SessionLocal() as session:
        assert set(await session.scalars(select(AiContentFields.content_sha256))) == before
        step = await producers.record_current_fields(session)
        await session.commit()
    assert step["stored"] == 1
    async with SessionLocal() as other:  # visible to another transaction at once
        assert len(set(await other.scalars(select(AiContentFields.content_sha256)))) == 3


async def test_a_decision_holds_no_map_row_lock_in_its_transaction():
    """The deadlock of 2026-12-01: the producers' long transaction reached `write_decision`
    and held uncommitted map rows while the broker's transaction held job rows, each then
    waiting for the other. `write_decision` now stores maps apart, committed at once: while
    a decision's transaction is still open, another writer of the same maps does not wait,
    and already sees them."""
    a, b = await _shop("shop-a"), await _shop("shop-b")
    x = await _listing(a, "carbon film resistor 270k ohm", {"Resistance": "270000Ω"})
    y = await _listing(b, "carbon film resistor 270k ohm 1/4w", dict(SPECS))
    await _score_all(x, y, h2o=0.1)
    async with SessionLocal() as session:
        assert list(await session.scalars(select(AiContentFields))) == []
    first = SessionLocal()
    try:
        # A decision written inside a transaction that stays open, as the producers' does.
        await flow.advance(first, [PairRequest(x, y, "match", 60, "candidates")])
        async with SessionLocal() as other:
            await other.execute(text("SET LOCAL lock_timeout = '2s'"))
            rows = list(await other.scalars(select(AiContentFields)))
            assert len(rows) == 2  # committed already
            # Writing the same maps does not wait on the open transaction.
            await fields.store(other, ((r.content_sha256, r.fields) for r in rows))
            await other.commit()
        await first.commit()
    finally:
        await first.close()
    async with SessionLocal() as session:
        decision = await session.scalar(select(AiDecision).where(AiDecision.state == "standing"))
    assert decision is not None and decision.outcome == "not_same"
    # A second decision on the same texts writes no map: they are known.
    async with SessionLocal() as session:
        shown = await flow.load_shown(session, pair(x, y))
        written = await fields.store_apart(
            session,
            (
                (v.content_sha256, fields.field_map(v.record, v.listing.title_ar))
                for v in shown.values()
            ),
        )
    assert written == 0


async def test_the_migration_lowers_queued_not_same_rescores_from_60_to_55():
    spec = importlib.util.spec_from_file_location(
        "mig",
        next(
            Path(__file__).parents[3]
            .joinpath("packages/schemas/migrations/versions")
            .glob("2f6992bf1953_*.py")
        ),
    )  # fmt: skip
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    x, y = await _pair(outcome="not_same")
    c1 = await _listing(await _shop("shop-c"), "ceramic capacitor 100nf", {})
    async with SessionLocal() as session:
        for a, b, reason in ((x, y, "rescore"), (x, c1, "rescore"), (y, c1, "candidates")):
            await enqueue(session, [PairRequest(a, b, "match", 60, reason)])
        await session.commit()
        sql = mig._NOT_SAME_RESCORES.format(to=55, frm=60)
        for _ in range(2):  # idempotent
            await session.execute(text(sql))
        await session.commit()
    got = {(j.listing_a, j.listing_b): j.priority for j in await _jobs()}
    # Only the re-score of a standing "not same": no decision, or a candidate, stays at 60.
    assert got == {pair(x, y): 55, pair(x, c1): 60, pair(y, c1): 60}
