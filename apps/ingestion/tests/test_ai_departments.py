"""AI matching per department: each has its own prompt, vetoes and pipelines.

Electronics is exactly what it was: its prompt byte for byte (`test_ai_prompt.py` holds the
text), its versions, its pipelines' names and stages, and its four vetoes. Computer hardware's
are defined beside it and registered only once the department is served (`policy.DOMAINS`).
The shops, listings and codes are fictional.
"""

from __future__ import annotations

import json
import random
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from makhzan_schemas.ai import candidates, decisions, pipelines, prompt, prompts, vetoes
from makhzan_schemas.ai import prompt_computer_hardware as ch_prompt
from makhzan_schemas.ai.decisions import AiSame, load_ai_same
from makhzan_schemas.ai.hashing import listing_hash
from makhzan_schemas.ai.render import render, shown
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import SourceType
from makhzan_schemas.grouping import _group_listings
from makhzan_schemas.models import AiDecision, Listing, Supplier
from makhzan_schemas.overrides import Overrides, pair

CH = "computer-hardware"
GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "ai_prompt_golden.json").read_text())
_SHOPS: dict[str, uuid.UUID] = {}
LEAF = {"memory": uuid.uuid4(), "ssds": uuid.uuid4(), "psu": uuid.uuid4()}
LEAVES = {LEAF["memory"]: "memory", LEAF["ssds"]: "ssds", LEAF["psu"]: "power-supplies"}


def _mem(title, shop, *, domain=CH, leaf="memory", price=1000, **attributes):
    return Listing(
        id=uuid.uuid4(),
        supplier_id=_SHOPS.setdefault(shop, uuid.uuid4()),
        source=shop,
        source_type=SourceType.SCRAPED,
        external_id=str(uuid.uuid4()),
        domain=domain,
        category_id=LEAF.get(leaf),
        title_en=title,
        price=Decimal(str(price)),
        images=[],
        attributes=attributes,
        condition="new",
    )


# --- electronics is unchanged ------------------------------------------------------------------


def test_electronics_prompt_versions_and_variants_are_unchanged():
    assert prompts.PROMPT_VERSIONS["K2-150"] == "K2-150@6aef2c6c"
    assert prompts.PROMPT_VERSIONS["K1-full"] == "K1-full@6aef2c6c"
    assert prompts.for_domain("electronics").variants == {"K2-150": "K2-150", "K1-full": "K1-full"}
    # A department without a prompt of its own reads as electronics, as before.
    assert prompts.for_domain("tools") is prompts.for_domain("electronics")


@pytest.mark.parametrize("variant", ["K2-150", "K1-full"])
def test_the_registry_renders_electronics_exactly_as_the_approved_prompt(variant):
    for entry in GOLDEN["pairs"]:
        a, b = GOLDEN["listings"][entry["a"]], GOLDEN["listings"][entry["b"]]
        assert prompts.requests(variant, a, b) == prompt.requests(variant, a, b)


def test_electronics_pipelines_keep_their_names_stages_and_versions():
    match, audit = pipelines.PIPELINES["match"], pipelines.PIPELINES["audit"]
    assert [(s.name, s.model, s.prompt) for s in match.stages] == [
        ("h2o", "h2o", "K2-150"),
        ("pplx", "pplx", "K1-full"),
    ]
    assert [s.prompt_version for s in match.stages] == ["K2-150@6aef2c6c", "K1-full@6aef2c6c"]
    assert audit.stages[0].prompt_version == "K2-150@6aef2c6c"
    assert match.domain == audit.domain == "electronics"
    assert pipelines.match_for("electronics") == "match"
    assert pipelines.audit_for("electronics") == "audit"


def test_an_electronics_listings_record_and_hash_are_what_the_approved_renderer_reads():
    listing = _mem("Ceramic capacitor 100nF 50V", "shop-a", domain="electronics", leaf=None,
                   mfr_part_number="CC-100N", specs={"Voltage": "50 V"})  # fmt: skip
    view = shown(listing, "Capacitors")
    assert view.record == prompt.record(prompt.listing_row(listing, "Capacitors"))


# --- computer hardware: defined, not served ----------------------------------------------------


def test_computer_hardware_pipelines_are_defined_but_not_registered():
    assert "match:computer-hardware" in pipelines.DEFINED
    assert "match:computer-hardware" not in pipelines.PIPELINES  # policy.DOMAINS = electronics
    match = pipelines.DEFINED[pipelines.match_for(CH)]
    assert [s.prompt for s in match.stages] == [
        "computer-hardware/K2-150",
        "computer-hardware/K1-full",
    ]
    # same models, its own pass marks (p3)
    assert [s.threshold for s in match.stages] == [
        "h2o:computer-hardware",
        "pplx:computer-hardware",
    ]
    assert pipelines.DEFINED[pipelines.audit_for(CH)].decides is False
    with pytest.raises(ValueError):
        pipelines.match_for("tools")


def test_its_prompt_versions_name_the_department_and_move_no_electronics_version():
    for layout in ("K2-150", "K1-full"):
        version = prompts.PROMPT_VERSIONS[f"{CH}/{layout}"]
        assert version.startswith(f"{CH}/{layout}@")
        assert version.split("@")[1] != "6aef2c6c"
    assert prompt.PROMPT_VERSIONS == {"K2-150": "K2-150@6aef2c6c", "K1-full": "K1-full@6aef2c6c"}


def test_its_two_layouts_carry_its_rules_where_the_judges_read_them():
    a = {"title": "Acme Fury 32GB (2x16GB) DDR5 6000MHz", "category": "Memory (RAM)"}
    b = {"title": "Acme Fury 32GB DDR5 6000 MT/s", "price": "999"}
    k2 = prompts.payload(f"{CH}/K2-150", a, b)
    k1 = prompts.payload(f"{CH}/K1-full", a, b)
    assert k2["questions"]["same"]["instructions"] == f"{ch_prompt.RULES}\n\n{ch_prompt.QUESTION}"
    assert ch_prompt.RULES not in k2["state"]
    assert k1["state"].startswith(f"[RULES]\n{ch_prompt.RULES}\n\n[LISTING A]\n")
    assert k1["questions"]["same"] == {"type": "noul", "instructions": ch_prompt.QUESTION}
    # the same field layout as electronics, price never shown
    for label in ("Title", "Category", "Brand", "Part number", "Pack size", "Specifications"):
        assert f"{label}: " in k2["state"]
    assert "999" not in k2["state"] and "rice" not in k2["state"]
    both = prompts.requests(f"{CH}/K2-150", a, b)
    assert both["ab"]["state"].index(a["title"]) < both["ab"]["state"].index(b["title"])
    assert both["ba"]["state"].index(b["title"]) < both["ba"]["state"].index(a["title"])


@pytest.mark.parametrize("layout", ["K2-150", "K1-full"])
def test_its_prompt_is_electronics_text_byte_for_byte_under_its_own_version(layout):
    # The PC rules live in its vetoes; the judges read electronics' approved prompt.
    for entry in GOLDEN["pairs"]:
        a, b = GOLDEN["listings"][entry["a"]], GOLDEN["listings"][entry["b"]]
        assert prompts.requests(f"{CH}/{layout}", a, b) == prompt.requests(layout, a, b)


def test_a_listing_is_rendered_and_hashed_by_its_departments_prompt():
    x = _mem("Acme Fury 32GB DDR5", "shop-a")
    y = _mem("Acme Fury 32GB DDR5 6000", "shop-b")
    stage = pipelines.DEFINED[pipelines.match_for(CH)].stages[0]
    rendered = render(stage, shown(x, "Memory (RAM)"), shown(y, "Memory (RAM)"))
    assert ch_prompt.RULES in rendered.payloads["ab"]["questions"]["same"]["instructions"]
    assert listing_hash(x, "Memory (RAM)") == shown(x, "Memory (RAM)").content_sha256


# --- candidates --------------------------------------------------------------------------------


def _catalogue(*listings):
    return candidates.Catalogue(list(listings), {}, LEAVES)


def test_computer_hardware_candidates_stay_in_one_category_and_department():
    q = _mem("Acme Fury 32GB DDR5 6000MHz", "shop-a")
    same_leaf = _mem("Acme Fury 32GB DDR5 6000MHz kit", "shop-b")
    other_leaf = _mem("Acme Fury 32GB DDR5 6000MHz heatsink", "shop-c", leaf="ssds")
    electronics = _mem("Acme Fury 32GB DDR5 6000MHz", "shop-d", domain="electronics")
    cat = _catalogue(q, same_leaf, other_leaf, electronics)
    near = {cat.listings[j].id for j, _ in cat.top_k(0)}
    assert near == {same_leaf.id}


def test_its_nearest_titles_are_chosen_among_pairs_no_veto_refuses():
    q = _mem("Acme Core i7-14700K Desktop Processor", "shop-a", leaf="memory")
    variants = [
        _mem(f"Acme Core i7-14700KF Desktop Processor {n}", f"shop-{n}", leaf="memory")
        for n in range(candidates.K)
    ]
    far = _mem("Acme i7 14700K CPU 20 cores 5.6GHz LGA1700 boxed retail", "shop-z", leaf="memory")
    cat = _catalogue(q, *variants, far)
    near = {cat.listings[j].id for j, _ in cat.top_k(0)}
    # the ten KF variants are nearer by title but refused; the plain K is kept
    assert far.id in near and not near & {v.id for v in variants}


def test_electronics_nearest_titles_are_still_the_plain_k_nearest():
    q = _mem("Example capacitor 10uF 50V", "shop-a", domain="electronics", leaf=None)
    vetoed = [
        _mem(f"Example capacitor 22uF 50V lot{n}", f"shop-{n}", domain="electronics", leaf=None)
        for n in range(candidates.K)
    ]
    cat = _catalogue(q, *vetoed)
    assert len(cat.top_k(0)) == candidates.K  # refused by the value veto, still neighbours


def test_a_listing_with_no_category_yet_looks_in_every_category():
    q = _mem("Acme Fury 32GB DDR5 6000MHz", "shop-a")
    unfiled = _mem("Acme Fury 32GB DDR5 6000MHz kit", "shop-b", leaf=None)
    cat = _catalogue(q, unfiled)
    # a filed listing keeps to its category; the unfiled one's own query finds the pair
    assert cat.top_k(0) == []
    assert {cat.listings[j].id for j, _ in cat.top_k(1)} == {q.id}
    assert candidates.find_pairs(cat, range(2)) == {(0, 1)}


def _full_scan_top_k(cat, i, k=candidates.K):
    """The neighbours as a plain scan of every listing and a full sort would give them."""
    me, mine = cat.listings[i], cat.tokens[i]
    rules = vetoes.for_domain(me.domain)
    scored = []
    for j, other in enumerate(cat.listings):
        common = len(mine & cat.tokens[j])
        if not common or other.supplier_id == me.supplier_id or other.domain != me.domain:
            continue
        if rules.same_leaf and me.category_id is not None and other.category_id != me.category_id:
            continue
        scored.append((-common / (len(mine) + len(cat.tokens[j]) - common), str(other.id), j))
    scored.sort()
    if not rules.neighbours_after_vetoes:
        return [(j, -neg) for neg, _, j in scored[:k]]
    kept = [
        (j, -neg) for neg, _, j in scored if rules.first(me, cat.listings[j], cat.leaves) is None
    ]
    return kept[:k]


def test_the_indexed_neighbours_are_exactly_a_full_scans():
    # Ties, shops, categories, an unfiled listing, two departments, refused variants.
    rng = random.Random(5)
    words = ["Acme", "Fury", "32GB", "16GB", "DDR5", "DDR4", "6000MHz", "kit", "RGB", "White"]
    listings = [
        _mem(
            " ".join(rng.sample(words, rng.randint(2, 6))),
            f"shop-{rng.randint(0, 4)}",
            domain=rng.choice([CH, CH, "electronics"]),
            leaf=rng.choice(["memory", "memory", "ssds", None]),
        )
        for _ in range(120)
    ]
    cat = _catalogue(*listings)
    for i in range(len(listings)):
        for k in (1, 3, candidates.K):
            assert cat.top_k(i, k) == _full_scan_top_k(cat, i, k)


def test_a_listing_selling_several_options_is_nobodys_candidate():
    q = _mem("Acme NV9 1TB NVMe SSD", "shop-a", leaf="ssds")
    multi = _mem("Acme NV9 NVMe SSD", "shop-b", leaf="ssds", options={"Size": ["1TB", "2TB"]})
    cat = _catalogue(q, multi)
    assert cat.eligible == [True, False]
    assert candidates.find_pairs(cat, range(2), mutual=True) == set()


def test_a_shared_maker_code_makes_a_candidate_the_titles_would_not():
    a = _mem("Acme memory kit black edition", "shop-a", sku="CMK64GX5M2D6000Z40")
    b = _mem("Vengeance-style RAM", "shop-b", mpn="CMK64GX5M2D6000Z40")
    c = _mem("Unrelated thing", "shop-c")
    cat = _catalogue(a, b, c)
    assert cat.top_k(0) == []  # no shared title token
    assert candidates.find_pairs(cat, [0]) == {(0, 1)}


def test_electronics_candidates_have_no_code_source_or_category_limit():
    a = _mem(
        "Example relay module 5V", "shop-a", domain="electronics", leaf="memory", sku="RLY-5V-0001X"
    )
    b = _mem(
        "Example relay module 5V", "shop-b", domain="electronics", leaf="ssds", sku="RLY-5V-0001X"
    )
    cat = _catalogue(a, b)
    assert {cat.listings[j].id for j, _ in cat.top_k(0)} == {b.id}
    assert candidates._code_pairs(cat, {0, 1}) == set()


def test_computer_hardware_pairs_are_filtered_by_its_vetoes():
    a = _mem("Acme ZX750 750W 80 Plus Gold Power Supply", "shop-a", leaf="psu")
    b = _mem("Acme ZX750 750W 80 Plus Gold Power Supply White", "shop-b", leaf="psu")
    cat = _catalogue(a, b)
    out = candidates.filter_pairs(cat, {(0, 1)}, Overrides(), set())
    assert out.kept == [] and out.counts["veto_colour"] == 1


# --- the regroup's AI phase --------------------------------------------------------------------


def _ai(*pairs, leaves=LEAVES) -> AiSame:
    keys = [pair(a.id, b.id) for a, b in pairs]
    return AiSame(frozenset(keys), {k: i + 1 for i, k in enumerate(keys)}, leaves=dict(leaves))


def _together(groups, *listings) -> bool:
    return any(all(x in members for x in listings) for members in groups.values())


def test_the_ai_phase_applies_the_departments_own_vetoes():
    a = _mem("Acme ZX750 750W Power Supply", "shop-a", leaf="psu")
    b = _mem("Acme ZX750 750W Power Supply White", "shop-b", leaf="psu")
    refused = {}
    groups = _group_listings([a, b], None, None, _ai((a, b)), refused)
    assert not _together(groups, a, b)
    assert refused == {pair(a.id, b.id): "colour"}


def test_a_chain_of_same_decisions_cannot_carry_a_vetoed_pair_into_one_product():
    a = _mem("Acme Ares 32GB DDR5 6000MHz CL30", "shop-a")
    b = _mem("Acme Ares 32GB DDR5", "shop-b")
    c = _mem("Acme Ares 32GB DDR5 5600MHz CL30", "shop-c")
    groups = _group_listings([a, b, c], None, None, _ai((a, b), (b, c)))
    assert not _together(groups, a, c)
    assert _together(groups, a, b) != _together(groups, b, c)  # one of the two joins, not both


def test_electronics_ai_phase_still_reads_todays_vetoes():
    a = _mem("Example capacitor 10uF", "shop-a", domain="electronics", leaf=None, price=100)
    b = _mem("Example capacitor 22uF", "shop-b", domain="electronics", leaf=None, price=100)
    refused = {}
    _group_listings([a, b], None, None, _ai((a, b)), refused)
    assert refused == {pair(a.id, b.id): "values"}
    # a colour difference is not an electronics veto
    c = _mem("Example LED strip white", "shop-a", domain="electronics", leaf=None)
    d = _mem("Example LED strip", "shop-b", domain="electronics", leaf=None)
    assert _together(_group_listings([c, d], None, None, _ai((c, d))), c, d)


# --- decisions act only inside their own department --------------------------------------------


async def _supplier(slug):
    supplier = Supplier(id=uuid.uuid4(), slug=slug, name=slug, source_type=SourceType.SCRAPED)
    async with SessionLocal() as session:
        session.add(supplier)
        await session.commit()
    return supplier


async def _stored(supplier, title, domain):
    listing = Listing(
        id=uuid.uuid4(), supplier_id=supplier.id, source=supplier.slug,
        source_type=SourceType.SCRAPED, external_id=str(uuid.uuid4()), domain=domain,
        title_en=title, price=Decimal("100"), images=[], attributes={},
    )  # fmt: skip
    async with SessionLocal() as session:
        session.add(listing)
        await session.commit()
    return listing.id


async def _same(x, y, pipeline_name):
    a, b = pair(x, y)
    row = AiDecision(
        pipeline=pipeline_name, listing_a=a, listing_b=b, outcome="same", decided_by="pplx",
        scores={"h2o": {"model": "h2o", "min": 0.9}, "pplx": {"model": "pplx", "min": 0.97}},
        policy_version="p2", content_sha256_a=b"\0" * 32, content_sha256_b=b"\0" * 32,
    )  # fmt: skip
    async with SessionLocal() as session:
        session.add(row)
        await session.commit()
    return row.id


async def test_a_decision_acts_only_while_both_listings_are_in_its_pipelines_department(
    monkeypatch,
):
    # Both departments served, for this test only.
    monkeypatch.setattr(decisions, "DOMAINS", ("electronics", CH))
    for name in (pipelines.match_for(CH), pipelines.audit_for(CH)):
        monkeypatch.setitem(pipelines.PIPELINES, name, pipelines.DEFINED[name])
    s1, s2 = await _supplier("dept-shop-1"), await _supplier("dept-shop-2")
    x, y = await _stored(s1, "Acme part", CH), await _stored(s2, "Acme part", CH)
    u, v = await _stored(s1, "Acme thing", CH), await _stored(s2, "Acme thing", CH)
    good = await _same(x, y, pipelines.match_for(CH))
    stray = await _same(u, v, "match")  # an electronics decision about two PC listings
    async with SessionLocal() as session:
        ai = await load_ai_same(session, Overrides())
    assert pair(x, y) in ai.pairs
    assert pair(u, v) not in ai.pairs
    assert ai.skipped[stray] == (decisions.INACTIVE, None)
    assert good not in ai.skipped


def test_every_department_veto_set_is_registered_with_its_own_checks():
    assert set(vetoes.registry()) == {"electronics", CH}
    for name, rules in vetoes.registry().items():
        assert rules.domain == name and rules.names[0] == "same_shop"
