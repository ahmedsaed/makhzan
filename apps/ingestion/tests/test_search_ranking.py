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
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import meilisearch
import pytest
from makhzan_schemas.enums import StockSignal
from makhzan_schemas.pricing import summarize_prices
from makhzan_schemas.search import TEXT_SEARCH_ATTRIBUTES, build_product_document
from makhzan_schemas.spec_norm import augment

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
        "search_title_en": augment(title),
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


# --------------------------------------------------------------------------- #
# Price on request, through the code that builds the price and the document
# --------------------------------------------------------------------------- #

ON_REQUEST_INDEX = f"test_on_request_p{os.getpid()}"


def _offer(price: str | None, on_request: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        supplier_id=uuid.uuid4(),
        price=None if price is None else Decimal(price),
        stock_signal=StockSignal.IN_STOCK,
        last_verified_at=datetime.now(UTC),
        attributes={"price_on_request": True} if on_request else {},
    )


def _priced_doc(id_: str, offers: list[SimpleNamespace]) -> dict:
    """A product document as `reindex_all` builds it: the price summary from
    the offers (`summarize_prices`, as the regroup does), then
    `build_product_document`."""
    priced = summarize_prices(offers)
    product = SimpleNamespace(
        id=id_,
        domain="electronics",
        part_number=None,
        title_en=f"Servo Tester {id_}",
        title_ar=None,
        brand=None,
        supplier_name=None,
        supplier_count=len(offers),
        offer_count=len(offers),
        min_price=priced.min_price,
        max_price=priced.max_price,
        min_price_listing_id=priced.listing_id,
        min_price_option=priced.option,
        min_price_quantity=priced.quantity,
        price_each=priced.each,
        on_request_count=priced.on_request,
        currency="EGP",
        in_stock=True,
        image=None,
        last_verified_at=None,
    )
    return build_product_document(product, None, None)


#: One word in every title, so every hit is in the same matched-words bucket
#: and the sort alone orders them.
ON_REQUEST_DOCS = [
    _priced_doc("cheap", [_offer("20")]),
    # One shop quotes 40, another prices it on request: it sorts at 40.
    _priced_doc("mixed", [_offer(None, on_request=True), _offer("40")]),
    _priced_doc("dear", [_offer("90")]),
    # No shop gives a price.
    _priced_doc("asked", [_offer(None, on_request=True)]),
    _priced_doc("asked-twice", [_offer(None, on_request=True), _offer(None, on_request=True)]),
]


@pytest.fixture(scope="module")
def on_request_index():
    client = meilisearch.Client(MEILI_URL, os.environ.get("TEST_MEILI_KEY") or None)
    ensure_index(client, ON_REQUEST_INDEX)
    task = client.index(ON_REQUEST_INDEX).add_documents(ON_REQUEST_DOCS)
    client.wait_for_task(task.task_uid, timeout_in_ms=TASK_TIMEOUT_MS)
    yield client.index(ON_REQUEST_INDEX)
    client.wait_for_task(
        client.delete_index(ON_REQUEST_INDEX).task_uid, timeout_in_ms=TASK_TIMEOUT_MS
    )


def test_the_documents_say_what_the_offers_do():
    docs = {d["id"]: d for d in ON_REQUEST_DOCS}
    assert (docs["mixed"]["min_price"], docs["mixed"]["on_request_count"]) == (40.0, 1)
    assert docs["mixed"]["price_on_request"] == "some"
    assert (docs["asked"]["min_price"], docs["asked"]["price_on_request"]) == (None, "all")
    assert docs["asked-twice"]["on_request_count"] == 2


@pytest.mark.parametrize(
    "sort,priced",
    [
        ("min_price:asc", ["cheap", "mixed", "dear"]),
        ("min_price:desc", ["dear", "mixed", "cheap"]),
    ],
)
def test_a_price_on_request_offer_neither_lifts_nor_sinks_its_product(
    on_request_index, sort, priced
):
    """A product with a priced offer sorts by that price, its on-request offer
    ignored; one with no priced offer sorts after every priced one, whichever
    way the sort runs (a null is not a zero, nor the most expensive)."""
    ids = _ids(on_request_index, "servo", sort)
    assert ids[:3] == priced
    assert set(ids[3:]) == {"asked", "asked-twice"}


# --------------------------------------------------------------------------- #
# The category's names: searched, ranked below every title
# --------------------------------------------------------------------------- #

CATEGORY_INDEX = f"test_category_p{os.getpid()}"


def _filed(id_: str, title: str, category: str | None, category_ar: str | None) -> dict:
    return {
        "id": id_,
        "title_en": title,
        "search_title_en": augment(title),
        "category_name": category,
        "category_name_ar": category_ar,
        "min_price": 100,
        "supplier_count": 1,
        "last_verified_at": 0,
    }


#: A drill named for the query, a part filed with the drills whose category
#: name alone holds the word, a drill bit named for it but filed nowhere, and a
#: drill whose only title is Arabic.
CATEGORY_DOCS = [
    _filed("named", "Cordless Drill 18V Brushless", "Drills", "شنيور"),
    _filed("filed-only", "Keyless Chuck 13mm", "Drills", "شنيور"),
    _filed("unfiled", "Drill Bit Set 10 pcs", None, None),
    _filed("arabic-title", "شنيور 13 مم", None, None),
    _filed("unrelated", "Spirit Level 60cm", "Levels", "ميزان مياه"),
]


@pytest.fixture(scope="module")
def category_index():
    client = meilisearch.Client(MEILI_URL, os.environ.get("TEST_MEILI_KEY") or None)
    ensure_index(client, CATEGORY_INDEX)
    task = client.index(CATEGORY_INDEX).add_documents(CATEGORY_DOCS)
    client.wait_for_task(task.task_uid, timeout_in_ms=TASK_TIMEOUT_MS)
    yield client.index(CATEGORY_INDEX)
    client.wait_for_task(
        client.delete_index(CATEGORY_INDEX).task_uid, timeout_in_ms=TASK_TIMEOUT_MS
    )


def test_a_title_match_outranks_a_category_name_match(category_index):
    """All three match "drill" one way or another; the chuck, which only its
    category's name brings in, comes after both titles that say it."""
    ids = _ids(category_index, "drill")
    assert set(ids) == {"named", "filed-only", "unfiled"}
    assert ids[-1] == "filed-only"


def test_an_arabic_query_finds_english_titles_by_their_category(category_index):
    """No English title says "شنيور"; its category's Arabic name does. The
    product whose own title says it ranks first."""
    ids = _ids(category_index, "شنيور")
    assert ids[0] == "arabic-title"
    assert set(ids) == {"arabic-title", "named", "filed-only"}
