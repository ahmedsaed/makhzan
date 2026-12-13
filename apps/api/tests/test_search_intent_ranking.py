"""Category intent against a real Meilisearch: "lipo battery" and its cable.

test_search_intent.py fakes the two queries' answers; this checks what they are
assumed to be, that the strong query's facets and the hits' ranking details
are what a real Meilisearch 1.9 returns, and that the multi-search request is
one it accepts. It builds a throwaway index with the index's own settings
(the same ones `ensure_index` applies, apps/ingestion/worker/indexer.py) and
searches it through `search_products`.

Needs a Meilisearch: set TEST_MEILI_URL (and TEST_MEILI_KEY if it has a master
key). CI runs one; without it these tests are skipped. Each run uses an index of
its own, named for the process, and deletes it after.
"""

from __future__ import annotations

import os

import meilisearch
import pytest
from app import search
from app.search import search_products
from makhzan_schemas.spec_norm import augment
from makhzan_schemas.search import (
    FACET_MAX_VALUES,
    FILTERABLE_ATTRIBUTES,
    RANKING_RULES,
    SEARCHABLE_ATTRIBUTES,
    SORTABLE_ATTRIBUTES,
)

MEILI_URL = os.environ.get("TEST_MEILI_URL")

pytestmark = pytest.mark.skipif(
    not MEILI_URL, reason="TEST_MEILI_URL not set: no Meilisearch to rank against"
)

INDEX = f"test_intent_p{os.getpid()}"
TIMEOUT_MS = 60_000

BATTERIES = ("electronics:batteries", "electronics:power", "Batteries & Chargers")
CABLES = ("electronics:connectors", "electronics:components", "Connectors & Sockets")
DRONES = ("electronics:drones-rc", "electronics:electromechanical", "Drones & RC")
MOTORS = ("electronics:motors", "electronics:electromechanical", "Motors")


def _doc(id_: str, title: str, category: tuple, members: list[str] | None = None, price=100):
    leaf, group, name = category
    return {
        "id": id_,
        "title_en": title,
        # As build_product_document writes them: searched with their quantities'
        # canonical words appended (makhzan_schemas.spec_norm).
        "search_title_en": augment(title),
        "member_titles_en": [augment(t) for t in members or [title]],
        "category_ref": leaf,
        "category_refs": [leaf, group],
        "category_name": name,
        "in_stock": True,
        "min_price": price,
        "supplier_count": 1,
    }


#: Shaped on the live site's "lipo battery" (in stock, 2026-12-09): the
#: charging cable's title holds both words side by side; the batteries' own
#: titles say "Lithium Polymer", and another shop's title for each says LiPo.
DOCS = [
    _doc("cable", "Lipo Battery Charging Cable 30cm", CABLES, price=20),
    _doc(
        "battery-2200",
        "Lithium Polymer Battery 11.1V 2200mAh 25C",
        BATTERIES,
        ["Lithium Polymer Battery 11.1V 2200mAh 25C", "3S 2200mAh 25C LiPo Pack"],
        price=900,
    ),
    _doc(
        "battery-3300",
        "Lithium Polymer Battery 11.1 V 3300 mAH 35C",
        BATTERIES,
        ["Lithium Polymer Battery 11.1 V 3300 mAH 35C", "3S 3300mAh 35C LiPo Pack"],
        price=1200,
    ),
    _doc(
        "battery-1500",
        "Lithium Polymer Battery 11.1V 1500mAh 35C",
        BATTERIES,
        ["Lithium Polymer Battery 11.1V 1500mAh 35C", "3S 1500mAh 35C LiPo Pack"],
        price=700,
    ),
    _doc("charger", "LiPo Balance Charger 2S-3S", BATTERIES, price=300),
    _doc("unrelated", "Brushless Motor 1400KV", CABLES, price=5),
    # "drone": one title says it; Drones & RC's products match by their category's name.
    _doc("motor-for-drone", "A2212 Brushless Motor for Drone 1000KV", MOTORS),
    _doc("propeller", "1045 Propeller Pair CW/CCW", DRONES),
    _doc("esc", "ESC 30A Brushless Speed Controller", DRONES),
    _doc("frame", "F450 Quadcopter Frame", DRONES),
    _doc("receiver", "FS-iA6B 6 Channel Receiver", DRONES),
]


@pytest.fixture(scope="module")
def client():
    client = meilisearch.Client(MEILI_URL, os.environ.get("TEST_MEILI_KEY") or None)
    client.wait_for_task(
        client.create_index(INDEX, {"primaryKey": "id"}).task_uid, timeout_in_ms=TIMEOUT_MS
    )
    index = client.index(INDEX)
    task = index.update_settings(
        {
            "searchableAttributes": SEARCHABLE_ATTRIBUTES,
            "filterableAttributes": FILTERABLE_ATTRIBUTES,
            "sortableAttributes": SORTABLE_ATTRIBUTES,
            "rankingRules": RANKING_RULES,
            "faceting": {"maxValuesPerFacet": FACET_MAX_VALUES},
        }
    )
    client.wait_for_task(task.task_uid, timeout_in_ms=TIMEOUT_MS)
    client.wait_for_task(index.add_documents(DOCS).task_uid, timeout_in_ms=TIMEOUT_MS)
    yield client
    client.wait_for_task(client.delete_index(INDEX).task_uid, timeout_in_ms=TIMEOUT_MS)


@pytest.fixture
def meili(client, monkeypatch):
    monkeypatch.setattr(search, "get_client", lambda: client)
    monkeypatch.setattr(search, "INDEX_NAME", INDEX)
    # A handful of documents: read an intent from as few as three strong matches.
    monkeypatch.setattr(search, "INTENT_MIN_MATCHES", 3)
    return client


def ids(result: dict) -> list[str]:
    return [hit["id"] for hit in result["hits"]]


BATTERY_IDS = {"battery-2200", "battery-3300", "battery-1500", "charger"}


def test_without_intent_the_cable_ranks_first(meili):
    """The problem, reproduced: both words, side by side, in the cable's title."""
    result = search_products("lipo battery", intent=False)

    assert ids(result)[0] == "cable"


def test_the_intended_categorys_matches_rank_ahead_of_the_cable(meili):
    result = search_products("lipo battery")

    assert result["category_intent"] == "electronics:batteries"
    order = ids(result)
    # Every product matching both words in Batteries & Chargers comes first.
    assert set(order[:3]) == {"battery-2200", "battery-3300", "battery-1500"}
    assert order[3] == "cable"
    # Nothing hidden: the same products, the same total.
    plain = search_products("lipo battery", intent=False)
    assert sorted(order) == sorted(ids(plain))
    assert result["estimatedTotalHits"] == plain["estimatedTotalHits"]
    assert all("_rankingScoreDetails" not in hit for hit in result["hits"])


def test_facets_stay_the_whole_searchs(meili):
    result = search_products("lipo battery", facets=True)
    plain = search_products("lipo battery", facets=True, intent=False)

    assert result["facetDistribution"] == plain["facetDistribution"]


def test_pages_join_into_the_same_order(meili):
    whole = ids(search_products("lipo battery", limit=20))
    paged = []
    for offset in range(0, len(whole), 2):
        paged += ids(search_products("lipo battery", limit=2, offset=offset))

    assert paged == whole


def test_a_chosen_sort_is_left_alone(meili):
    result = search_products("lipo battery", sort="price:asc")

    assert result["category_intent"] is None
    assert ids(result)[0] == "cable"  # the cheapest product matching both words


def test_filters_apply_to_both_queries(meili):
    """A filter that leaves too few strong matches leaves no intent, and the
    request is still one Meilisearch accepts."""
    result = search_products("lipo battery", max_price=50)

    assert ids(result) == ["cable"]
    assert result["category_intent"] is None


def test_a_category_name_match_does_not_pass_a_title_match(meili):
    """Most of what matches "drone" is in Drones & RC, by the category's name
    alone; the motor whose own title says drone stays first."""
    plain = search_products("drone", intent=False)
    result = search_products("drone")

    assert ids(plain)[0] == "motor-for-drone"
    assert result["category_intent"] == "electronics:drones-rc"
    assert ids(result) == ids(plain)
