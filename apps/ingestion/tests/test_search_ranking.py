"""How a real Meilisearch orders hits under the index's own settings.

The fake clients elsewhere record which settings are sent; they cannot say
what order those settings produce, and the price sort was wrong for months with
every settings test green. So this builds a throwaway index with
`ensure_index`, the deploy's own code, and searches it the way the API does.

Needs a Meilisearch: set TEST_MEILI_URL (and TEST_MEILI_KEY if it has a master
key). CI runs one; without it these tests are skipped. Each run uses an index of
its own, named for the process, and deletes it after.
"""

from __future__ import annotations

import os

import meilisearch
import pytest
from makhzan_schemas.search import TEXT_SEARCH_ATTRIBUTES

from worker.indexer import TASK_TIMEOUT_MS, ensure_index

MEILI_URL = os.environ.get("TEST_MEILI_URL")

pytestmark = pytest.mark.skipif(
    not MEILI_URL, reason="TEST_MEILI_URL not set: no Meilisearch to rank against"
)

INDEX = f"test_ranking_p{os.getpid()}"


def _doc(id_: str, title: str, price: float | None, shops: int = 1, checked: int = 0) -> dict:
    return {
        "id": id_,
        "title_en": title,
        "min_price": price,
        "supplier_count": shops,
        "last_verified_at": checked,
    }


#: Shaped on the live report: one product matching both words, priced high,
#: and many matching only "propeller", priced every which way and differing in
#: where the word sits (proximity, attribute and exactness all differ). Prices,
#: shop counts and check times are distinct within each bucket, so every sort
#: has exactly one right order.
DOCS = [
    _doc("full", "1Pair 1045 10x4.5 Inch CW Propeller CCW Prop", 230, shops=1, checked=50),
    _doc("full-cheap", "Propeller 1045 pair", 120, shops=3, checked=10),
    _doc("p23", "Propeller 3 Blade Plastic 90mm Red", 23, shops=2, checked=40),
    _doc(
        "p25", "Propeller 45mm Pair (CW/CCW) Compatible for Coreless Motor", 25, shops=5, checked=30
    ),
    _doc("p54", "Propeller 75mm Pair CW/CCW Compatible for DC Motor", 53.79, shops=6, checked=20),
    _doc("p10", "Plastic Propeller 4 Blades 40mm", 10, shops=4, checked=60),
    _doc("p15", "Plastic Propeller 4 Blades 56mm", 15, checked=70),
    _doc("p50", "Nylon Propeller D48mm", 50, shops=3, checked=5),
    _doc("unrelated", "Brushless Motor 1400KV", 5),
]


@pytest.fixture(scope="module")
def index():
    client = meilisearch.Client(MEILI_URL, os.environ.get("TEST_MEILI_KEY") or None)
    ensure_index(client, INDEX)
    task = client.index(INDEX).add_documents(DOCS)
    client.wait_for_task(task.task_uid, timeout_in_ms=TASK_TIMEOUT_MS)
    yield client.index(INDEX)
    client.wait_for_task(client.delete_index(INDEX).task_uid, timeout_in_ms=TASK_TIMEOUT_MS)


def _ids(index, query: str, sort: str | None = None) -> list[str]:
    # The API's options for a word query (apps/api/app/search.py).
    opts: dict = {"attributesToSearchOn": TEXT_SEARCH_ATTRIBUTES, "limit": 50}
    if sort:
        opts["sort"] = [sort]
    return [hit["id"] for hit in index.search(query, opts)["hits"]]


def _by(field: str, ids: list[str], reverse: bool = False) -> list[str]:
    value = {d["id"]: d[field] for d in DOCS}
    return sorted(ids, key=lambda i: value[i], reverse=reverse)


FULL = ["full", "full-cheap"]
PARTIAL = ["p23", "p25", "p54", "p10", "p15", "p50"]


@pytest.mark.parametrize(
    "sort,field,reverse",
    [
        ("min_price:asc", "min_price", False),
        ("min_price:desc", "min_price", True),
        ("supplier_count:desc", "supplier_count", True),
        ("last_verified_at:desc", "last_verified_at", True),
    ],
)
def test_a_sort_orders_strictly_within_each_matched_words_bucket(index, sort, field, reverse):
    """Every hit matching all the words first, in sort order, then the rest, in
    sort order. Under Meilisearch's default rules the price sort only broke
    ties and came back 230, 23, 25, 30, 40, 53.79, 10, 15."""
    ids = _ids(index, "propeller 1045", sort)
    assert ids == _by(field, FULL, reverse) + _by(field, PARTIAL, reverse)


def test_a_cheap_partial_match_never_jumps_a_full_match(index):
    ids = _ids(index, "propeller 1045", "min_price:asc")
    assert set(ids[:2]) == set(FULL)
    assert "unrelated" not in ids


def test_without_a_sort_relevance_decides_as_before(index):
    """The `sort` rule is inert without a sort, so best match is Meilisearch's
    default order: the same hits in the same order as the default rules give."""
    unsorted = _ids(index, "propeller 1045")
    client = meilisearch.Client(MEILI_URL, os.environ.get("TEST_MEILI_KEY") or None)
    default_rules = ["words", "typo", "proximity", "attribute", "sort", "exactness"]
    task = index.update_settings({"rankingRules": default_rules})
    client.wait_for_task(task.task_uid, timeout_in_ms=TASK_TIMEOUT_MS)
    try:
        assert _ids(index, "propeller 1045") == unsorted
    finally:
        ensure_index(client, INDEX)
    assert set(unsorted[:2]) == set(FULL)
    # Relevance, not price: the exact, closest match is not the cheapest.
    assert unsorted != _by("min_price", FULL) + _by("min_price", PARTIAL)
