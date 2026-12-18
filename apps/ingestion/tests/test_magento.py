"""The Magento 2 adapter (worker/sources/magento.py), on synthetic GraphQL and pages.

No network: GraphQL answers and product pages are built here, shaped as a
Magento 2.4 storefront gives them (the Magento shop's, read 2026-12-18).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from makhzan_schemas.enums import StockSignal
from makhzan_schemas.models import Source

from worker import http as http_mod
from worker import robots as robots_mod
from worker.normalize import normalize_item
from worker.robots import DisallowedByRobots
from worker.sources import magento as mg
from worker.sources.base import SupplierInfo
from worker.sources.magento import MagentoAdapter, details_from_page, parse_product_page
from worker.sources.registry import build_adapter

SHOP = "https://shop.example.test"
SUPPLIER = SupplierInfo(slug="t", name="T")
CROSSWALK = {
    "182": ("computer-hardware", "cables-adapters"),
    "180": ("computer-hardware", "mice"),
}


def _adapter(**kw) -> MagentoAdapter:
    kw.setdefault("categories", CROSSWALK)
    kw.setdefault("store_code", "en")
    kw.setdefault("store_code_in_url", True)
    return MagentoAdapter("t", SHOP, SUPPLIER, **kw)


def _product(pid, name, *, final=100, regular=None, high=None, stock="IN_STOCK", gallery=None):
    regular = final if regular is None else regular
    return {
        "__typename": "SimpleProduct",
        "id": pid,
        "sku": f"SK{pid}",
        "name": name,
        "url_key": f"product-{pid}",
        "url_suffix": ".html",
        "stock_status": stock,
        "price_range": {
            "minimum_price": {
                "regular_price": {"value": regular, "currency": "EGP"},
                "final_price": {"value": final, "currency": "EGP"},
            },
            "maximum_price": {"final_price": {"value": high or final, "currency": "EGP"}},
        },
        "small_image": {"url": f"{SHOP}/media/catalog/product/small-{pid}.jpg"},
        "media_gallery": gallery
        if gallery is not None
        else [{"url": f"{SHOP}/media/catalog/product/{pid}.jpg", "position": 1, "disabled": False}],
    }


def _answer(items, *, total=None, pages=1, category="182", found=True):
    data = {
        "products": {
            "total_count": len(items) if total is None else total,
            "page_info": {"current_page": 1, "page_size": 100, "total_pages": pages},
            "items": items,
        },
        "categoryList": [
            {
                "id": int(category),
                "name": "Cable & Converters",
                "breadcrumbs": [{"category_name": "Computer"}, {"category_name": "Accessories"}],
            }
        ]
        if found
        else [],
    }
    return {"data": data}


async def _page(adapter, monkeypatch, answer, partition="182", page=1):
    sent = []

    async def fake_get_json(client, url, params=None, **kwargs):
        sent.append((url, kwargs))
        return answer

    monkeypatch.setattr(mg, "get_json", fake_get_json)
    return await adapter.fetch_page(partition, page), sent


def _by_id(items):
    return {item.external_id: item for item in items}


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #


async def test_a_page_is_one_graphql_post_for_the_category(monkeypatch):
    page, sent = await _page(
        _adapter(page_size=50), monkeypatch, _answer([_product(1, "A")]), page=3
    )
    ((url, kwargs),) = sent
    assert url == f"{SHOP}/graphql" and kwargs["method"] == "POST"
    assert kwargs["headers"] == {"Store": "en"}
    assert kwargs["json"]["variables"] == {"category": "182", "pageSize": 50, "currentPage": 3}
    assert "category_id: {eq: $category}" in kwargs["json"]["query"]


async def test_a_product_gives_its_id_url_price_stock_and_photos(monkeypatch):
    gallery = [
        {"url": f"{SHOP}/m/b.jpg", "position": 2, "disabled": False},
        {"url": f"{SHOP}/m/off.jpg", "position": 0, "disabled": True},
        {"url": f"{SHOP}/m/a.jpg", "position": 1, "disabled": False},
    ]
    answer = _answer(
        [
            _product(44517, "Converter DP to VGA", final=679, gallery=gallery),
            _product(2, "On sale", final=1399, regular=1699),
            _product(3, "A range", final=500, high=900),
        ]
    )
    page, _ = await _page(_adapter(), monkeypatch, answer)
    items = _by_id(page.items)
    item = items["44517"]
    assert item.source_url == f"{SHOP}/en/product-44517.html"
    assert item.title == "Converter DP to VGA"
    assert item.price_text == "679.00" and item.currency == "EGP"
    assert item.images == [f"{SHOP}/m/a.jpg", f"{SHOP}/m/b.jpg"]
    assert item.raw["category"] == "182" and item.raw["sku"] == "SK44517"
    assert item.raw["shop_category_path"] == ["Computer", "Accessories", "Cable & Converters"]
    assert "compare_at_price" not in item.raw
    assert normalize_item(item).stock_signal == StockSignal.IN_STOCK
    # The final price is the price; a higher regular price is the "was" one.
    assert items["2"].price_text == "1399.00" and items["2"].raw["compare_at_price"] == "1699.00"
    assert items["3"].raw["price_range"] == {"min": "500.00", "max": "900.00"}


async def test_the_store_code_is_left_out_of_urls_unless_the_shop_puts_it_there(monkeypatch):
    page, _ = await _page(
        _adapter(store_code=None, store_code_in_url=False), monkeypatch, _answer([_product(1, "A")])
    )
    assert page.items[0].source_url == f"{SHOP}/product-1.html"


async def test_the_page_count_says_which_page_is_the_last(monkeypatch):
    answer = _answer([_product(1, "A")], total=250, pages=3)
    page, _ = await _page(_adapter(), monkeypatch, answer, page=2)
    assert page.has_more
    page, _ = await _page(_adapter(), monkeypatch, answer, page=3)
    assert not page.has_more


async def test_a_page_past_the_end_ends_the_partition(monkeypatch):
    answer = {
        "errors": [
            {"message": "currentPage value 4 specified is greater than the 3 page(s) available."}
        ],
        "data": {"products": None},
    }
    page, _ = await _page(_adapter(), monkeypatch, answer, page=4)
    assert page.items == [] and not page.has_more


async def test_any_other_graphql_error_fails_the_page(monkeypatch):
    answer = {"errors": [{"message": "Internal server error"}], "data": {"products": None}}
    with pytest.raises(ValueError, match="GraphQL errors"):
        await _page(_adapter(), monkeypatch, answer)


async def test_products_none_of_which_can_be_read_are_a_changed_schema(monkeypatch):
    with pytest.raises(ValueError):
        await _page(_adapter(), monkeypatch, _answer([{"id": 5}]))


async def test_an_empty_page_the_count_says_holds_products_fails(monkeypatch):
    with pytest.raises(ValueError):
        await _page(_adapter(), monkeypatch, _answer([], total=12, pages=1))


async def test_a_configured_category_the_shop_lacks_is_reported(monkeypatch):
    adapter = _adapter()
    page, _ = await _page(adapter, monkeypatch, _answer([], total=0, pages=0, found=False))
    assert page.items == [] and not page.has_more
    report = adapter.run_report()
    assert report["missing_categories"] == ["182"] and report["warnings"]


def test_partitions_are_the_crosswalk_s_category_ids():
    assert _adapter().partitions() == ["182", "180"]
    assert _adapter(partition_keys=["180", "273"]).partitions() == ["180", "273"]


@pytest.mark.parametrize(
    "kw",
    [
        {"categories": {}},
        {"partition_keys": ["laptops"]},
        {"page_size": 0},
        {"page_size": 301},
        {"store_code": None, "store_code_in_url": True},
        {"store_code": "../en"},
        {"confirm_pages": -1},
    ],
)
def test_bad_settings_are_refused(kw):
    with pytest.raises(ValueError):
        _adapter(**kw)


# --------------------------------------------------------------------------- #
# Categories and the change token
# --------------------------------------------------------------------------- #


async def test_the_partition_is_the_category(monkeypatch):
    adapter = _adapter()
    page, _ = await _page(adapter, monkeypatch, _answer([_product(1, "A")]), partition="180")
    (item,) = page.items
    assert adapter.source_categories(item) == ["180"]
    assert adapter.category_for(item) == ("computer-hardware", "mice")
    assert adapter.knows_category(item) and adapter.authoritative_categories
    assert adapter.records_categories_seen


async def test_the_change_token_moves_with_the_card_only(monkeypatch):
    adapter = _adapter()
    first, _ = await _page(adapter, monkeypatch, _answer([_product(1, "A", final=100)]))
    again, _ = await _page(adapter, monkeypatch, _answer([_product(1, "A", final=100)]))
    cheaper, _ = await _page(adapter, monkeypatch, _answer([_product(1, "A", final=90)]))
    token = adapter.change_token(first.items[0])
    assert token == adapter.change_token(again.items[0])
    assert token != adapter.change_token(cheaper.items[0])
    assert adapter.token_kind == "card_hash"


# --------------------------------------------------------------------------- #
# The request itself: a POST through the pace gate and robots.txt
# --------------------------------------------------------------------------- #


class _AllowAll:
    async def allowed(self, url, user_agent):
        return True

    async def crawl_delay(self, url, user_agent):
        return None


class _DenyGraphql(_AllowAll):
    async def allowed(self, url, user_agent):
        return "/graphql" not in url


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def shop(monkeypatch):
    """The adapter's client answers from here; time moves only when the gate sleeps."""
    clock = _Clock()
    monkeypatch.setattr(robots_mod, "ROBOTS", _AllowAll())
    monkeypatch.setattr(http_mod, "_NOT_BEFORE", {})
    monkeypatch.setattr(http_mod, "_LAST_SENT", {})
    monkeypatch.setattr(http_mod.asyncio, "sleep", clock.sleep)
    monkeypatch.setattr(http_mod, "_now", clock)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=_answer([_product(1, "A")], pages=2))

    monkeypatch.setattr(
        mg, "make_client", lambda: http_mod.make_client(transport=httpx.MockTransport(handler))
    )
    return sent


async def test_graphql_posts_wait_the_pace_and_are_logged_like_pages(shop):
    http_mod.set_host_pace(SHOP, 15.0)
    adapter = _adapter()
    with http_mod.logging_requests() as log:
        await adapter.fetch_page("182", 1)
        await adapter.fetch_page("182", 2)
    assert [r.method for r in shop] == ["POST", "POST"]
    assert json.loads(shop[0].content)["variables"]["currentPage"] == 1
    assert shop[0].headers["Store"] == "en"
    pacing = log.pacing()
    assert pacing["requests"] == 2 and pacing["min_gap_s"] == 15.0


async def test_graphql_posts_are_checked_against_robots_txt(shop, monkeypatch):
    monkeypatch.setattr(robots_mod, "ROBOTS", _DenyGraphql())
    with pytest.raises(DisallowedByRobots):
        await _adapter().fetch_page("182", 1)
    assert shop == []


# --------------------------------------------------------------------------- #
# Product pages
# --------------------------------------------------------------------------- #


def _ld(availability="InStock", price=1399, brand="Philips"):
    product = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "Philips Wireless speaker",
        "offers": [
            {
                "@type": "Offer",
                "priceCurrency": "EGP",
                "price": price,
                "availability": f"https://schema.org/{availability}",
            }
        ],
    }
    if brand:
        product["brand"] = {"@type": "Brand", "name": brand}
    return json.dumps(product).replace("/", "\\/")


def _product_page(
    pid="50779", *, availability="InStock", old="1699", final="1399", brand="Philips"
):
    old_box = (
        f'<span class="old-price"><span id="old-price-{pid}" data-price-amount="{old}"'
        ' data-price-type="oldPrice" class="price-wrapper"></span></span>'
        if old
        else ""
    )
    return f"""<html><head>
<link rel="canonical" href="{SHOP}/en/philips-wireless-speaker.html" />
<script type="application/ld+json">{{"@context":"https:\\/\\/schema.org","@type":"Organization","name":"Shop"}}</script>
<script type="application/ld+json">{_ld(availability, int(final), brand)}</script>
</head><body class="catalog-product-view">
<h1 class="page-title"><span itemprop="name">Philips Wireless speaker 10W - TAS1509 - Black</span></h1>
<div class="price-box" data-product-id="{pid}">
  {old_box}
  <span class="special-price"><span id="product-price-{pid}" data-price-amount="{final}"
    data-price-type="finalPrice" class="price-wrapper"></span></span>
</div>
<script type="text/x-magento-init">{{"[data-gallery-role=gallery-placeholder]": {{"mage/gallery/gallery":
  {{"data": [{{"thumb":"{SHOP}\\/t\\/1.jpg","img":"{SHOP}\\/i\\/1.jpg","full":"{SHOP}\\/f\\/1.jpg"}},
             {{"thumb":"{SHOP}\\/t\\/2.jpg","img":"{SHOP}\\/i\\/2.jpg","full":"{SHOP}\\/f\\/2.jpg"}}]}}}}}}</script>
<script type="text/x-magento-init">{{"[data-role=priceBox][data-price-box=product-id-{pid}]":
  {{"priceBox": {{"priceConfig":  {{"productId":"{pid}","priceFormat":{{}}}}}}}}}}</script>
<div class="data item content" id="description"><div class="product attribute description">
  <div class="value"><p><strong>Portable speaker</strong><br>Up to 12 hours of playtime.</p>
  <p>Type: Wireless</p></div></div></div>
<div class="data item content" id="additional">
<table class="data table additional-attributes" id="product-attribute-specs-table">
  <caption class="table-caption">More Information</caption><tbody>
  <tr><th class="col label" scope="row">Select From Category</th><td class="col data">Speakers</td></tr>
  <tr><th class="col label" scope="row">Brand</th><td class="col data">Philips</td></tr>
  <tr><th class="col label" scope="row">Power</th><td class="col data">10 Watt</td></tr>
  </tbody></table></div>
<div class="products-related"><div class="price-box" data-product-id="33968">
  <span id="product-price-33968" data-price-amount="1999" data-price-type="finalPrice"></span>
</div></div>
</body></html>"""


def test_a_product_page_gives_id_stock_prices_brand_and_gallery():
    page = parse_product_page(_product_page(availability="OutOfStock"))
    assert page["id"] == "50779"
    assert page["title"] == "Philips Wireless speaker 10W - TAS1509 - Black"
    assert page["url"] == f"{SHOP}/en/philips-wireless-speaker.html"
    assert page["stock"] == "out of stock"
    assert page["price"] == "1399.00" and page["was"] == "1699.00" and page["currency"] == "EGP"
    assert page["brand"] == "Philips"
    assert page["images"] == [f"{SHOP}/f/1.jpg", f"{SHOP}/f/2.jpg"]


def test_a_page_that_is_no_product_s_has_no_id():
    assert parse_product_page("<html><body class='cms-index-index'></body></html>") == {}


def test_the_details_are_the_description_the_spec_table_and_the_brand():
    details = details_from_page(parse_product_page(_product_page(brand=None)), SHOP)
    assert details["description"].startswith("Portable speaker")
    # The shop's navigation row is not a spec; the table wins over the description.
    assert details["specs"] == {"Brand": "Philips", "Power": "10 Watt", "Type": "Wireless"}
    assert details["brand"] == "Philips"  # from the table when JSON-LD names none
    assert "images" not in details  # GraphQL gives the whole gallery on the card


class _Fetcher:
    def __init__(self, pages: dict[str, object]):
        self.pages = pages
        self.asked: list[tuple[str, str]] = []

    async def get(self, label, url, params=None):
        self.asked.append((label, url))
        answer = self.pages[url]
        if isinstance(answer, Exception):
            raise answer
        status, text = answer
        request = httpx.Request("GET", url)
        response = httpx.Response(status, text=text, request=request)
        if status >= 400:
            raise httpx.HTTPStatusError("error", request=request, response=response)
        return response


def _row(external_id, stock=StockSignal.IN_STOCK, url=None):
    return SimpleNamespace(
        external_id=external_id,
        stock_signal=stock,
        source_url=url or f"{SHOP}/en/product-{external_id}.html",
    )


async def test_fetch_details_reads_the_product_page_and_checks_it_is_the_product():
    url = f"{SHOP}/en/product-50779.html"
    fetcher = _Fetcher({url: (200, _product_page())})
    details = await _adapter().fetch_details(_row("50779", url=url), fetcher)
    assert fetcher.asked == [("details", url)] and details["brand"] == "Philips"
    with pytest.raises(ValueError):
        await _adapter().fetch_details(_row("50780", url=url), fetcher)


# --------------------------------------------------------------------------- #
# Archive candidates
# --------------------------------------------------------------------------- #


async def test_confirming_reads_pages_only_for_what_was_last_in_stock():
    gone_to_search = f"{SHOP}/en/product-7.html"
    fetcher = _Fetcher(
        {
            f"{SHOP}/en/product-50779.html": (200, _product_page(availability="OutOfStock")),
            f"{SHOP}/en/product-404.html": (404, ""),
            gone_to_search: DisallowedByRobots(f"{SHOP}/en/catalogsearch/result/?q=x&amnoroute"),
            f"{SHOP}/en/product-9.html": (200, _product_page("33333")),  # another product
        }
    )
    rows = [
        _row("50779"),
        _row("404"),
        _row("7", url=gone_to_search),
        _row("9"),
        _row("already-out", stock=StockSignal.OUT_OF_STOCK),
    ]
    adapter = _adapter()
    out = await adapter.confirm_listed(rows, fetcher)
    assert out.absent == {"404", "7", "already-out"}
    assert out.notes["out_of_stock_hidden"] == 1 and out.notes["pages_failed"] == 1
    assert len(fetcher.asked) == 4 and all(label == "confirm" for label, _ in fetcher.asked)
    # Read from its page: kept, out of stock now, its category untouched.
    (item,) = out.items
    assert item.external_id == "50779" and item.price_text == "1399.00"
    assert item.raw["compare_at_price"] == "1699.00"
    assert item.source_url == f"{SHOP}/en/philips-wireless-speaker.html"
    assert normalize_item(item).stock_signal == StockSignal.OUT_OF_STOCK
    assert adapter.knows_category(item) is False


async def test_confirming_reads_at_most_confirm_pages_a_run():
    fetcher = _Fetcher({f"{SHOP}/en/product-{i}.html": (404, "") for i in "abc"})
    out = await _adapter(confirm_pages=2).confirm_listed([_row(i) for i in "abc"], fetcher)
    assert out.absent == {"a", "b"}  # "c" unasked: the cycle holds for it


async def test_a_server_error_stops_confirming():
    fetcher = _Fetcher(
        {f"{SHOP}/en/product-a.html": (503, ""), f"{SHOP}/en/product-b.html": (404, "")}
    )
    out = await _adapter().confirm_listed([_row("a"), _row("b")], fetcher)
    assert out.notes["stopped"] == "HTTP 503" and not out.absent and len(fetcher.asked) == 1


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #


def _source(**config) -> Source:
    return Source(
        source_id="magento-shop",
        adapter="magento",
        base_url=SHOP,
        supplier={"slug": "magento-shop", "name": "Magento"},
        enabled=True,
        config=config,
    )


def test_the_registry_builds_it(monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://makhzan.example")
    adapter = build_adapter(
        _source(
            identity="makhzanbot",
            partition_keys=["182", "180"],
            store_code="en",
            store_code_in_url=True,
            details={"enabled": True, "per_run": 50},
        )
    )
    assert isinstance(adapter, MagentoAdapter)
    assert adapter.partitions() == ["182", "180"] and adapter.identity == "makhzanbot"
    assert adapter.details.enabled and adapter.probe_url() is None


@pytest.mark.parametrize("config", [{"sweep_whole_shop": True}, {"per_page": 100}])
def test_an_unknown_key_is_refused(config):
    with pytest.raises(TypeError):
        build_adapter(_source(partition_keys=["182"], **config))
