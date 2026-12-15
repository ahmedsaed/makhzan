"""A listing's condition: new, used, refurbished or open box.

Read per shop (`makhzan_schemas.condition`, the crosswalk's `[condition]`):
a product attribute, a used category, the shop's title rules, the built-in
title words where the shop opts in, else the shop's default. Listings of different conditions never
share a product, so a used price is never a new product's lowest
(docs/decisions/0007-listing-condition.md).
"""

from __future__ import annotations

import textwrap
import uuid
from decimal import Decimal

import pytest
from makhzan_schemas.condition import (
    DEFAULT_RULES,
    Condition,
    ConditionRules,
    parse_condition_table,
)
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.domains.crosswalks import load_crosswalk
from makhzan_schemas.enums import SourceType
from makhzan_schemas.grouping import (
    AI_CONDITION,
    _group_listings,
    override_status,
    rebuild_products,
)
from makhzan_schemas.models import GroupingOverride, Listing, Product, Source
from makhzan_schemas.overrides import Overrides, pair
from sqlalchemy import select

from worker.pipeline import run_source
from worker.sources.base import Page, SourceAdapter, SupplierInfo
from worker.sources.registry import build_adapter
from worker.sources.woocommerce import WooCommerceAdapter

USED, NEW = Condition.USED, Condition.NEW


def _write(tmp_path, body: str, name: str = "shop") -> None:
    (tmp_path / f"{name}.toml").write_text(textwrap.dedent(body))


# --------------------------------------------------------------------------- #
# The built-in title words
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("title", "condition"),
    [
        # As the shops write them (the catalogue of 2026-11-25).
        ("NMB DC Fan 12V 0.9A 120x120x38mm (USED LIKE NEW)", USED),
        ("Stepper Motor (NEMA 34 ) used Double shaft", USED),
        ("USED DC Cooling Fan 5V 35x35mm Used 1 Pcs", USED),
        ("Pre-Owned Budget Gaming Build | RYZEN 3 4100 + RX 580 8GB", USED),
        ("كارت شاشة مستعمل", USED),
        ("Dewalt Cordless Drill 18v 13mm (refurbished)", Condition.REFURBISHED),
        ("JETSON INFINITY Robotic Arm Kit (Open Box)", Condition.OPEN_BOX),
        # Not about condition.
        ("SMD LIN Transceiver IC TJA1020 used for BMW Engine Board", NEW),
        ("Food Grease, a multi-purpose grease used to lubricate bearings", NEW),
        ("T-Type Blade Soldering Iron Tip – Screen Refurbishing Tool", NEW),
        ("Brand new 12V fan", NEW),
        ("Fused relay module", NEW),
    ],
)
def test_the_built_in_words_read_a_title(title, condition):
    rules = parse_condition_table({"title_words": True}, "shop")
    assert rules.resolve(title=title)[0] == condition


@pytest.mark.parametrize("table", [{}, {"title_words": False}, {"default": "new"}])
def test_titles_are_read_only_where_the_shop_opts_in(table):
    """Owner, 2026-12-15: a listing is marked not new only where its shop
    states it; a title only at a shop seen to state it there."""
    rules = parse_condition_table(table, "shop")
    assert rules.resolve(title="NEMA 17 Stepper Motor Used") == (NEW, "default")
    assert DEFAULT_RULES.resolve(title="RTX 3060 (Open Box)") == (NEW, "default")


# --------------------------------------------------------------------------- #
# The crosswalk's [condition] table
# --------------------------------------------------------------------------- #

TABLE = """
[categories]
"Graphics Cards" = "computer-hardware:graphics-cards"

[condition]
categories = { "Used PCs" = "used", "Open Box Deals" = "open_box" }
attributes = { "Condition" = { "Pre-Owned" = "used", "Brand New" = "new" } }
title_rules = [ { to = "refurbished", match = ["reconditioned"] } ]
"""


def test_the_table_loads(tmp_path):
    _write(tmp_path, TABLE)
    rules = load_crosswalk("shop", tmp_path).condition
    assert rules.default == NEW
    assert rules.categories == {"used pcs": USED, "open box deals": Condition.OPEN_BOX}
    assert rules.attributes == {"condition": {"pre-owned": USED, "brand new": NEW}}
    assert rules.reads_categories
    assert not rules.title_words  # off unless the shop's table says true


def test_a_crosswalk_without_the_table_has_none(tmp_path):
    _write(tmp_path, '[categories]\n"Graphics Cards" = "computer-hardware:graphics-cards"\n')
    assert load_crosswalk("shop", tmp_path).condition is None


@pytest.mark.parametrize(
    ("table", "error"),
    [
        ('default = "second-hand"', "condition.default must be one of"),
        ('categories = { "Used" = "worn" }', r"condition.categories\['Used'\]"),
        ('attributes = { "Condition" = "used" }', "must map its values"),
        ('title_rules = [{ to = "used" }]', "each condition title rule"),
        ('title_rules = [{ to = "used", match = ["!used for"] }]', "only vetoes"),
        ("title_words = 1", "true or false"),
        ('shop = "used"', "unknown condition keys"),
    ],
)
def test_a_malformed_table_is_refused(tmp_path, table, error):
    _write(tmp_path, f"[condition]\n{table}\n")
    with pytest.raises(ValueError, match=error):
        load_crosswalk("shop", tmp_path)


def test_the_first_answer_wins():
    rules = parse_condition_table(
        {
            "default": "used",
            "categories": {"Open Box Deals": "open_box"},
            "attributes": {"Condition": {"Brand New": "new"}},
            "title_rules": [{"to": "refurbished", "match": ["reconditioned"]}],
            "title_words": True,
        },
        "shop",
    )
    # The product's own attribute, then the category, then the title, then the default.
    assert rules.resolve(
        title="Reconditioned GPU",
        categories=["Open Box Deals"],
        attributes={"Condition": ["Brand New"]},
    ) == (NEW, "attribute")
    assert rules.resolve(title="Reconditioned GPU", categories=["OPEN BOX DEALS"]) == (
        Condition.OPEN_BOX,
        "category",
    )
    assert rules.resolve(title="Reconditioned GPU") == (Condition.REFURBISHED, "title")
    # The built-in words still follow the shop's own rules.
    assert rules.resolve(title="GPU (Open Box)") == (Condition.OPEN_BOX, "title")
    # A whole-shop default: this shop sells used stock unless it says otherwise.
    assert rules.resolve(title="RTX 3060") == (USED, "default")


def test_a_listing_offered_in_several_conditions_is_not_new():
    """A variable product offered new and used: its lowest price is likely the
    used one, which must not set a new product's price."""
    rules = parse_condition_table(
        {"attributes": {"Condition": {"New": "new", "Pre-Owned": "used"}}}, "shop"
    )
    assert rules.resolve(title="RTX 3060", attributes={"Condition": ["New", "Pre-Owned"]}) == (
        USED,
        "attribute",
    )
    # A value the table does not name decides nothing.
    assert rules.resolve(title="RTX 3060", attributes={"Condition": ["Excellent"]}) == (
        NEW,
        "default",
    )


def test_the_registry_hands_the_rules_to_the_adapter(tmp_path, monkeypatch):
    _write(tmp_path, TABLE)
    monkeypatch.setenv("MAKHZAN_CROSSWALKS", str(tmp_path))
    adapter = build_adapter(
        Source(
            source_id="shop",
            adapter="woocommerce",
            base_url="https://shop.test",
            supplier={"slug": "shop", "name": "Shop"},
            enabled=True,
            config={"crosswalk": "shop"},
        )
    )
    assert adapter.condition_rules.categories["used pcs"] == USED


def test_an_adapter_without_a_table_marks_everything_new():
    assert SourceAdapter.condition_rules is DEFAULT_RULES


# --------------------------------------------------------------------------- #
# A WooCommerce shop's Condition attribute
# --------------------------------------------------------------------------- #


def _woo_product(attributes: list[dict]) -> dict:
    return {
        "id": 31586,
        "name": "PNY GeForce GTX 1080 Ti Blower Edition 11GB GDDR5X",
        "permalink": "https://shop.test/product/gtx-1080-ti/",
        "type": "variable",
        "prices": {"price": "9500", "currency_minor_unit": 0, "currency_code": "EGP"},
        "categories": [{"name": "Graphics Cards"}],
        "images": [],
        "attributes": attributes,
        "variations": [{"id": 31587, "attributes": [{"name": "Condition", "value": "pre-owned"}]}],
    }


def _term(name: str, value: str, *, variation: bool) -> dict:
    return {"name": name, "has_variations": variation, "terms": [{"name": value}]}


def test_a_woocommerce_attribute_sets_the_condition():
    """The Store API names the shop's "Condition: Pre-Owned" attribute, as a
    spec or as the option a variation is chosen by; the title says nothing."""
    adapter = WooCommerceAdapter(
        "shop", "https://shop.test", SupplierInfo(slug="shop", name="Shop")
    )
    adapter.condition_rules = parse_condition_table(
        {"attributes": {"Condition": {"Pre-Owned": "used"}}}, "shop"
    )
    for variation in (True, False):
        product = _woo_product(
            [
                _term("Brand", "PNY", variation=False),
                _term("Condition", "Pre-Owned", variation=variation),
            ]
        )
        raw = adapter._to_raw(product, "in stock")
        assert adapter.product_attributes(raw)["Condition"] == ["Pre-Owned"]
        assert adapter.condition_of(raw, ["Graphics Cards"]) == (USED, "attribute")
    plain = adapter._to_raw(_woo_product([_term("Brand", "PNY", variation=False)]), "in stock")
    assert adapter.condition_of(plain, ["Graphics Cards"]) == (NEW, "default")


# --------------------------------------------------------------------------- #
# The pipeline
# --------------------------------------------------------------------------- #


class Shop(SourceAdapter):
    """A shop whose "Used PCs" category is used stock; a pass may carry no
    category at all (`knows_category` False), as a whole-shop pass does."""

    source_type = SourceType.SCRAPED
    polite_delay = 0

    def __init__(self, source_id, items, *, knows=True, rules=None):
        self.source_id = source_id
        self.supplier = SupplierInfo(slug=source_id, name=source_id)
        self._items = items
        self._knows = knows
        self.condition_rules = rules or parse_condition_table(
            {"categories": {"Used PCs": "used"}, "title_words": True}, source_id
        )

    def source_categories(self, raw):
        return list((raw.raw or {}).get("categories") or [])

    def knows_category(self, raw):
        return self._knows

    async def fetch_page(self, partition, page):
        return Page(
            [
                RawItem(
                    source=self.source_id,
                    external_id=external_id,
                    title=title,
                    price_text=f"{price} EGP",
                    availability_text="In stock",
                    raw={"categories": tags},
                )
                for external_id, title, price, tags in self._items
            ],
            has_more=False,
        )


async def _condition_of(source: str, external_id: str) -> str:
    async with SessionLocal() as s:
        return (
            await s.execute(
                select(Listing.condition).where(
                    Listing.source == source, Listing.external_id == external_id
                )
            )
        ).scalar_one()


async def test_the_pipeline_sets_each_listings_condition(_clean_tables):
    items = [
        ("p1", "Dell OptiPlex 7050 i5", 9000, ["Used PCs"]),
        ("p2", "RTX 3060 12GB", 15000, ["Graphics Cards"]),
        ("p3", "NEMA 17 Stepper Motor (used)", 300, ["Motors"]),
    ]
    await run_source("shop-a", Shop("shop-a", items))
    assert await _condition_of("shop-a", "p1") == "used"
    assert await _condition_of("shop-a", "p2") == "new"
    assert await _condition_of("shop-a", "p3") == "used"


async def test_a_pass_that_names_no_category_keeps_a_category_condition(_clean_tables):
    """A whole-shop pass cannot see the "Used PCs" category: it leaves the
    stored condition, as it leaves the stored category. A title still decides."""
    await run_source("shop-a", Shop("shop-a", [("p1", "Dell OptiPlex", 9000, ["Used PCs"])]))
    blind = [("p1", "Dell OptiPlex", 9000, []), ("p2", "Lenovo M720 (Refurbished)", 8000, [])]
    await run_source("shop-a", Shop("shop-a", blind, knows=False))
    assert await _condition_of("shop-a", "p1") == "used"
    assert await _condition_of("shop-a", "p2") == "refurbished"
    # A pass that does name categories moves it back, as the shop did.
    await run_source("shop-a", Shop("shop-a", [("p1", "Dell OptiPlex", 9000, ["Desktops"])]))
    assert await _condition_of("shop-a", "p1") == "new"


# --------------------------------------------------------------------------- #
# Grouping: never one product
# --------------------------------------------------------------------------- #


def _listing(title, price, condition="new", part_number="RTX3060"):
    return Listing(
        id=uuid.uuid4(),
        supplier_id=uuid.uuid4(),
        source="s1",
        source_type=SourceType.SCRAPED,
        external_id=str(uuid.uuid4()),
        domain="electronics",
        title_en=title,
        part_number=part_number,
        price=Decimal(price),
        condition=condition,
        images=[],
        attributes={},
    )


def _groups_of(groups) -> list[set[uuid.UUID]]:
    return [{m.id for m in members} for members in groups.values()]


def test_a_used_listing_never_groups_with_new_ones():
    new_a = _listing("MSI RTX3060 Ventus 2X 12G", "15000")
    new_b = _listing("MSI RTX3060 Ventus 2X 12G", "15500")
    used = _listing("MSI RTX3060 Ventus 2X 12G", "9500", condition="used")
    used_b = _listing("MSI RTX3060 Ventus 2X 12G", "9000", condition="used")
    groups = _group_listings([new_a, new_b, used, used_b])
    assert {frozenset(g) for g in _groups_of(groups)} == {
        frozenset({used.id, used_b.id}),
        frozenset({new_a.id, new_b.id}),
    }
    [key] = [key for key, members in groups.items() if used in members]
    assert key.startswith("mpn:RTX3060@used:")


def test_a_ruling_or_an_ai_pair_across_conditions_joins_nothing():
    """Like the same shop: forced or not, a used listing never joins a new
    product, and an AI pair across them is refused with its reason."""
    from makhzan_schemas.ai.decisions import AiSame

    new = _listing("RTX 3060", "15000", part_number=None)
    used = _listing("RTX 3060", "9500", condition="used", part_number=None)
    ruled = Overrides(
        must=frozenset({pair(new.id, used.id)}), forced=frozenset({pair(new.id, used.id)})
    )
    assert len(_group_listings([new, used], overrides=ruled)) == 2

    refused: dict = {}
    ai = AiSame(pairs={pair(new.id, used.id)})
    assert len(_group_listings([new, used], ai=ai, refused=refused)) == 2
    assert refused == {pair(new.id, used.id): AI_CONDITION}

    row = GroupingOverride(listing_a=new.id, listing_b=used.id, kind="must_merge", forced=True)
    groups = _group_listings([new, used], overrides=ruled)
    group_of = {m.id: key for key, members in groups.items() for m in members}
    status, _, reason = override_status(row, {new.id: new, used.id: used}, group_of, groups, ruled)
    assert status == "blocked" and reason.startswith("condition:")


async def test_a_used_offer_never_sets_a_new_products_lowest_price(_clean_tables):
    """Two shops sell the same card: one new, one used at a third less. Two
    products, each priced by its own offers, each with its condition."""
    from makhzan_schemas.models import Supplier

    async with SessionLocal() as s:
        for slug, title, price, condition in (
            ("shop-new", "MSI RTX3060 Ventus 2X 12G", "15000", "new"),
            ("shop-used", "MSI RTX3060 Ventus 2X 12G", "9500", "used"),
        ):
            supplier = Supplier(slug=slug, name=slug, source_type=SourceType.SCRAPED)
            s.add(supplier)
            await s.flush()
            s.add(
                Listing(
                    supplier_id=supplier.id,
                    source=slug,
                    source_type=SourceType.SCRAPED,
                    external_id="1",
                    domain="electronics",
                    title_en=title,
                    part_number="RTX3060",
                    price=Decimal(price),
                    condition=condition,
                )
            )
        await s.commit()
    async with SessionLocal() as s:
        await rebuild_products(s)
        await s.commit()
    async with SessionLocal() as s:
        products = list(await s.scalars(select(Product).where(Product.is_listed())))
    assert sorted((p.condition, p.min_price, p.offer_count) for p in products) == [
        ("new", Decimal("15000.00"), 1),
        ("used", Decimal("9500.00"), 1),
    ]


def test_every_condition_is_in_the_vocabulary():
    assert [c.value for c in Condition] == ["new", "used", "refurbished", "open_box"]
    assert isinstance(DEFAULT_RULES, ConditionRules)
