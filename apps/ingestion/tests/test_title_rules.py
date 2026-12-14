"""A crosswalk's per-category title rules (`[title_rules]`).

A shop category that holds more than its majority kind is mapped to that kind,
and its title rules send the rest to their own leaf: a shop's "Sensors" that
also sells dev boards. The rules read only listings filed under that category,
so the crosswalk stays the fact and the title refines it within one shop
category; a title no rule matches keeps the category's mapping.
"""

from __future__ import annotations

import textwrap

import pytest
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.domains.crosswalks import TitleRule, load_crosswalk, title_rule_target
from makhzan_schemas.enums import SourceType
from makhzan_schemas.models import Category, Listing, Source
from sqlalchemy import select

from worker.pipeline import run_source
from worker.sources.base import Page, SourceAdapter, SupplierInfo
from worker.sources.registry import build_adapter

SENSORS = """
[categories]
"Sensors" = "electronics:sensors"
"Boards" = "electronics:dev-boards"
"Relays" = "electronics:switches-relays"

[title_rules]
"Sensors" = [
  { to = "electronics:switches-relays", match = ["relay"] },
  { to = "electronics:dev-boards", match = ["shield", "esp32 ... board", "!sensor shield"] },
]
"""


def _write(tmp_path, body: str, name: str = "shop") -> None:
    (tmp_path / f"{name}.toml").write_text(textwrap.dedent(body))


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def test_title_rules_load_in_order(tmp_path):
    _write(tmp_path, SENSORS)
    rules = load_crosswalk("shop", tmp_path).title_rules
    assert list(rules) == ["Sensors"]
    assert [r.target for r in rules["Sensors"]] == [
        ("electronics", "switches-relays"),
        ("electronics", "dev-boards"),
    ]


def test_a_crosswalk_without_title_rules_has_none(tmp_path):
    """Every crosswalk written before the key existed must keep loading."""
    _write(tmp_path, '[categories]\n"Sensors" = "electronics:sensors"\n')
    assert load_crosswalk("shop", tmp_path).title_rules == {}


def test_rules_for_a_name_that_is_not_mapped_are_refused(tmp_path):
    """They could never fire: the rules read only listings filed under a mapped
    category. Folded as lookups are, so "SENSORS" would be fine."""
    _write(
        tmp_path,
        """
        [categories]
        "Sensors" = "electronics:sensors"
        [title_rules]
        "Sensor" = [{ to = "electronics:dev-boards", match = ["shield"] }]
        """,
    )
    with pytest.raises(ValueError, match="not mapped: 'Sensor'"):
        load_crosswalk("shop", tmp_path)


@pytest.mark.parametrize(
    ("rules", "error"),
    [
        ('"rules"', "non-empty list"),
        ("[]", "non-empty list"),
        ('[{ to = "electronics:dev-boards" }]', "must be { to"),
        ('[{ to = "electronics:dev-boards", match = ["x"], why = "y" }]', "must be { to"),
        ('[{ to = "dev-boards", match = ["shield"] }]', "'domain:slug'"),
        ('[{ to = "electronics:dev-boards", match = "shield" }]', "list of strings"),
        ('[{ to = "electronics:dev-boards", match = [] }]', "no keywords"),
        ('[{ to = "electronics:dev-boards", match = ["!sensor"] }]', "only vetoes"),
        ('[{ to = "electronics:dev-boards", match = [""] }]', "empty keyword"),
    ],
)
def test_a_malformed_title_rule_is_refused(tmp_path, rules, error):
    """A bad rule is a load error naming the file, not a rule silently dead or,
    worse, one matching every title ("" or only vetoes)."""
    _write(
        tmp_path,
        f'[categories]\n"Sensors" = "electronics:sensors"\n[title_rules]\n"Sensors" = {rules}\n',
    )
    with pytest.raises(ValueError, match=error):
        load_crosswalk("shop", tmp_path)


def test_title_rules_must_be_a_table(tmp_path):
    _write(tmp_path, 'title_rules = ["Sensors"]\n[categories]\n"Sensors" = "electronics:sensors"\n')
    with pytest.raises(ValueError, match="table of category names"):
        load_crosswalk("shop", tmp_path)


def test_a_name_listed_twice_is_refused(tmp_path):
    """Two spellings of one category: which list applied would be a guess."""
    _write(
        tmp_path,
        """
        [categories]
        "Sensors" = "electronics:sensors"
        [title_rules]
        "Sensors" = [{ to = "electronics:dev-boards", match = ["shield"] }]
        "SENSORS" = [{ to = "electronics:wireless", match = ["rfid"] }]
        """,
    )
    with pytest.raises(ValueError, match="twice"):
        load_crosswalk("shop", tmp_path)


# --------------------------------------------------------------------------- #
# Matching: the profiles' keyword grammar
# --------------------------------------------------------------------------- #

RULES = (
    TitleRule(("electronics", "switches-relays"), ("relay",)),
    TitleRule(("electronics", "dev-boards"), ("shield", "esp32 ... board", "!sensor shield")),
)


@pytest.mark.parametrize(
    ("title", "target"),
    [
        ("Ethernet Shield W5100", ("electronics", "dev-boards")),
        ("ESP32 38Pin Expansion Board", ("electronics", "dev-boards")),  # "a ... b"
        # First match wins: a relay board built on an ESP8266 is a relay module.
        ("WiFi ESP8266 Relay Module Shield 2CH", ("electronics", "switches-relays")),
        ("ARDUINO &amp; Ethernet SHIELD", ("electronics", "dev-boards")),  # case, HTML
        ("Arduino Sensor Shield v5.0", None),  # vetoed
        ("Ultrasonic Sensor HC-SR04", None),  # no rule: keeps the category's mapping
        ("Unshielded Twisted Pair", None),  # left word boundary
        ("", None),
    ],
)
def test_the_first_rule_the_title_matches_decides(title, target):
    assert title_rule_target(RULES, title) == target


# --------------------------------------------------------------------------- #
# The adapter: only listings filed under the category with the rules
# --------------------------------------------------------------------------- #


class TagShop(SourceAdapter):
    """A tag-cloud shop: the first mapped tag wins, `prefer` aside."""

    source_id = "tag-shop"
    source_type = SourceType.SCRAPED
    supplier = SupplierInfo(slug="tag-shop", name="Tag Shop")
    polite_delay = 0

    def __init__(self, tmp_path, items, prefer=()):
        _write(tmp_path, SENSORS, name="tag_shop")
        loaded = load_crosswalk("tag_shop", tmp_path)
        self.categories = loaded.categories
        self.title_rules = {k.casefold(): v for k, v in loaded.title_rules.items()}
        self._prefer = list(prefer)
        self._items = items

    def source_categories(self, raw):
        return list((raw.raw or {}).get("categories") or [])

    def category_for(self, raw):
        names = [n for n in self.source_categories(raw) if n in self.categories]
        names.sort(key=lambda n: (n not in self._prefer, self.source_categories(raw).index(n)))
        return self.categories[names[0]] if names else None

    async def fetch_page(self, partition, page):
        return Page(
            [
                RawItem(
                    source=self.source_id,
                    external_id=external_id,
                    title=title,
                    price_text="10 EGP",
                    availability_text="In stock",
                    raw={"categories": tags},
                )
                for external_id, title, tags in self._items
            ],
            has_more=False,
        )


def test_refine_reads_only_the_category_that_won(tmp_path):
    shop = TagShop(tmp_path, [], prefer=["Relays"])
    sensors = ("electronics", "sensors")
    assert shop.refine_by_title(sensors, ["Sensors"], "ESP32 Development Board") == (
        "electronics",
        "dev-boards",
    )
    # Filed under a category with no rules, the title is not read.
    relays = ("electronics", "switches-relays")
    assert shop.refine_by_title(relays, ["Relays", "Sensors"], "Ethernet Shield") == relays
    # No category, no rules.
    assert shop.refine_by_title(None, ["Sensors"], "Ethernet Shield") is None
    assert shop.refine_by_title(sensors, ["Sensors"], "DHT22 Sensor") == sensors


async def _category_of(source: str, external_id: str) -> tuple[str, str] | None:
    async with SessionLocal() as s:
        listing = (
            await s.execute(
                select(Listing).where(Listing.source == source, Listing.external_id == external_id)
            )
        ).scalar_one()
        if listing.category_id is None:
            return None
        cat = await s.get(Category, listing.category_id)
        return cat.domain, cat.slug


async def test_the_pipeline_files_a_listing_by_its_categorys_title_rules(_clean_tables, tmp_path):
    items = [
        ("s1", "DHT22 Temperature Sensor", ["Sensors"]),
        ("s2", "Ethernet Shield W5100", ["Sensors"]),
        ("s3", "1 Channel Relay 5V", ["Sensors"]),
        # Also tagged "Relays", preferred: filed by that tag, whose mapping
        # has no rules, so the "Sensors" rules never see the title.
        ("s4", "Relay Shield for Arduino", ["Sensors", "Relays"]),
    ]
    await run_source("tag-shop", TagShop(tmp_path, items, prefer=["Relays"]))
    assert await _category_of("tag-shop", "s1") == ("electronics", "sensors")
    assert await _category_of("tag-shop", "s2") == ("electronics", "dev-boards")
    assert await _category_of("tag-shop", "s3") == ("electronics", "switches-relays")
    assert await _category_of("tag-shop", "s4") == ("electronics", "switches-relays")


class SeenShop(TagShop):
    """A shop browsed by category, filing by every name seen (categories_seen)."""

    source_id = "seen-shop"
    supplier = SupplierInfo(slug="seen-shop", name="Seen Shop")
    records_categories_seen = True

    def category_for(self, raw):
        return self.categories.get(((raw.raw or {}).get("categories") or [None])[0])


async def test_a_source_that_records_categories_seen_applies_them_too(_clean_tables, tmp_path):
    items = [("e1", "ESP32 Development Board", ["Sensors"]), ("e2", "Soil Sensor", ["Sensors"])]
    await run_source("seen-shop", SeenShop(tmp_path, items))
    assert await _category_of("seen-shop", "e1") == ("electronics", "dev-boards")
    assert await _category_of("seen-shop", "e2") == ("electronics", "sensors")


# --------------------------------------------------------------------------- #
# The registry
# --------------------------------------------------------------------------- #


def _source() -> Source:
    return Source(
        source_id="shop",
        adapter="shopify",
        base_url="https://shop.test",
        supplier={"slug": "shop", "name": "Shop"},
        enabled=True,
        config={"crosswalk": "shop"},
    )


def test_the_registry_hands_the_rules_to_the_adapter(tmp_path, monkeypatch):
    _write(tmp_path, SENSORS)
    monkeypatch.setenv("MAKHZAN_CROSSWALKS", str(tmp_path))
    adapter = build_adapter(_source())
    assert list(adapter.title_rules) == ["sensors"]  # folded, as lookups are
    assert adapter.refine_by_title(("electronics", "sensors"), ["SENSORS"], "Ethernet Shield") == (
        "electronics",
        "dev-boards",
    )


def test_a_title_rule_to_a_missing_category_stops_the_sync(tmp_path, monkeypatch):
    """As a mapping to one does: every listing it matched would go uncategorized."""
    _write(
        tmp_path,
        """
        [categories]
        "Sensors" = "electronics:sensors"
        [title_rules]
        "Sensors" = [{ to = "electronics:no-such-leaf", match = ["shield"] }]
        """,
    )
    monkeypatch.setenv("MAKHZAN_CROSSWALKS", str(tmp_path))
    with pytest.raises(ValueError, match=r"'Sensors \(title rule 1\)' -> electronics:no-such-leaf"):
        build_adapter(_source())
