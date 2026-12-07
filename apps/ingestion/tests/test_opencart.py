"""OpenCart shops on the Journal 3 theme (worker/sources/opencart.py).

Fixtures are real pages of three Egyptian PC-hardware shops, cut down to what
the adapter reads (the grid, one side-module card, the pager, the heading):
`oc4_*` an OpenCart 4 shop with id-path and SEO categories, `oc3_*` an
OpenCart 3 shop pricing in "L.E" whose card links carry the category path,
`oc3b_*` an OpenCart 3 shop with nested SEO paths and a "Model" stat.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from makhzan_schemas.enums import StockSignal
from makhzan_schemas.models import Source
from selectolax.parser import HTMLParser

from worker.normalize import normalize_item
from worker.robots import Rules
from worker.sources import opencart as oc
from worker.sources.base import SupplierInfo
from worker.sources.opencart import OpenCartAdapter, category_tree, product_page_id
from worker.sources.registry import build_adapter

FIXTURES = Path(__file__).parent / "fixtures" / "opencart"
SUPPLIER = SupplierInfo(slug="t", name="T")
OC4 = "https://oc4.example.test"
OC3 = "https://www.oc3.example.test"


def _html(name: str) -> str:
    return (FIXTURES / name).read_text()


def _adapter(base: str = OC4, **kw) -> OpenCartAdapter:
    return OpenCartAdapter("t", base, SUPPLIER, **kw)


async def _page(adapter, monkeypatch, html, partition="cpu", page=1):
    sent = []

    async def fake_get_text(client, url, params=None):
        sent.append(str(httpx.URL(url, params=params)) if params else url)
        return html

    monkeypatch.setattr(oc, "get_text", fake_get_text)
    result = await adapter.fetch_page(partition, page)
    return result, sent


def _by_id(items):
    return {item.external_id: item for item in items}


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #


async def test_oc4_cards_are_read_from_the_grid_only(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _html("oc4_category_page1.html"))
    ids = [item.external_id for item in page.items]
    # 12 cards in the grid; the side module's "bestseller" cards are not listings.
    assert len(ids) == 12 and ids[0] == "8028" and ids[-1] == "7803"
    side = HTMLParser(_html("oc4_category_page1.html")).css_first(".module-products .name a")
    assert side is not None and "amd-ryzen-5-5500" in side.attributes["href"]
    assert not any("amd-ryzen-5-5500-ryzen" in item.source_url for item in page.items)


async def test_oc4_card_fields(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _html("oc4_category_page1.html"))
    item = _by_id(page.items)["7919"]
    assert item.title.startswith("Intel Core i5-14400 (Tray) Desktop Processor")
    # A special: the buyer pays the new price; the old one is kept beside it.
    assert item.price_text == "8,999EGP" and item.currency == "EGP"
    assert item.raw["compare_at_price"] == "10500"
    assert item.brand == "Intel"
    assert item.availability_text == "In Stock"
    assert item.raw["category"] == "cpu" and item.raw["category_name"] == "CPU"
    # The product's own keyword, not the category-browsing link.
    assert item.source_url.startswith(f"{OC4}/") and "?" not in item.source_url
    # Journal lazy-loads: the real photo is in data-srcset, at its largest size.
    assert item.images and "-500x500." in item.images[0]
    norm = normalize_item(item)
    assert norm.price == Decimal("8999") and norm.stock_signal == StockSignal.IN_STOCK


async def test_oc3_card_fields_and_category_path_links(monkeypatch):
    page, _ = await _page(_adapter(OC3), monkeypatch, _html("oc3_catalog_page1.html"), "")
    item = _by_id(page.items)["2183"]
    assert item.price_text == "49,999 L.E" and item.currency == "EGP"
    assert item.raw["compare_at_price"] == "57000"
    assert item.brand == "Cooler Master"
    # The card links /cases/<keyword>; the product page's og:url is /<keyword>.
    assert item.source_url == f"{OC3}/cooler-master-sneaker-x-gaming-case"
    assert "from" not in item.raw.get("labels", [])  # price decoration, not a label


async def test_a_zero_price_is_unpriced(monkeypatch):
    page, _ = await _page(_adapter(OC3), monkeypatch, _html("oc3_category_page1.html"), "ram")
    item = _by_id(page.items)["3668"]
    assert item.price_text == "0 L.E"
    assert normalize_item(item).price is None


async def test_oc3_nested_seo_shop_prices_with_decimals(monkeypatch):
    page, _ = await _page(
        _adapter("https://oc3b.example.test"), monkeypatch, _html("oc3b_category_page1.html")
    )
    item = _by_id(page.items)["4616"]
    assert item.price_text == "69,999.00 EGP"
    assert normalize_item(item).price == Decimal("69999.00")
    assert item.raw["compare_at_price"] == "74999.00"


def _model_card_grid() -> str:
    """The OC3b side module's card, which shows a "Model" stat, put in a grid."""
    card = HTMLParser(_html("oc3b_category_last.html")).css_first(
        ".module-products .product-layout"
    )
    return f'<div class="main-products">{card.html}</div>'


async def test_the_model_is_kept_but_not_a_part_number_unless_opted_in(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _model_card_grid())
    (item,) = page.items
    assert item.raw["model"] == "100-100000457BOX" and item.part_number is None
    page, _ = await _page(_adapter(model_is_part_number=True), monkeypatch, _model_card_grid())
    assert page.items[0].part_number == "100-100000457BOX"


# --------------------------------------------------------------------------- #
# Stock
# --------------------------------------------------------------------------- #


async def test_out_of_stock(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _html("oc4_category_last.html"))
    (item,) = page.items
    assert item.raw["stock_status"] == "Out Of Stock"
    assert normalize_item(item).stock_signal == StockSignal.OUT_OF_STOCK


async def test_a_days_status_is_made_to_order(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _html("oc4_catalog_last.html"), "")
    (item,) = page.items
    assert item.raw["stock_status"] == "2-3 Days"
    assert normalize_item(item).stock_signal == StockSignal.MADE_TO_ORDER


async def test_no_stock_signal_reads_no_stock(monkeypatch):
    page, _ = await _page(
        _adapter(stock_signal=False), monkeypatch, _html("oc4_category_last.html")
    )
    assert normalize_item(page.items[0]).stock_signal == StockSignal.UNKNOWN


def test_a_card_without_the_stat_says_nothing_unless_labelled():
    assert OpenCartAdapter._stock(None, ["New"]) is None
    assert OpenCartAdapter._stock(None, ["Out Of Stock"]) == "out of stock"
    assert OpenCartAdapter._stock("Pre-Order", []) == "Pre-Order"


def test_coming_soon_is_arriving_soon():
    status = OpenCartAdapter._stock("Coming soon", ["Coming soon"])
    assert status == "arriving soon"
    item = normalize_item(_item_with_stock(status))
    assert item.stock_signal == StockSignal.MADE_TO_ORDER


def _item_with_stock(status):
    from makhzan_schemas.contracts import RawItem

    return RawItem(source="t", external_id="1", title="Fan", availability_text=status)


# --------------------------------------------------------------------------- #
# The end of a partition
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "first,last,past",
    [
        ("oc4_category_page1.html", "oc4_category_last.html", "oc4_category_past_end.html"),
        ("oc3_category_page1.html", "oc3_category_last.html", "oc3_category_past_end.html"),
    ],
)
async def test_the_page_after_the_last_is_empty_and_ends_it(monkeypatch, first, last, past):
    adapter = _adapter()
    page, _ = await _page(adapter, monkeypatch, _html(first), page=1)
    assert page.has_more
    # Shadow (the default): the pager says "last", but the sweep reads on.
    page, _ = await _page(adapter, monkeypatch, _html(last), page=13)
    assert page.items and page.has_more
    page, _ = await _page(adapter, monkeypatch, _html(past), page=14)
    assert page.items == [] and not page.has_more
    report = adapter.run_report()["short_page"]
    assert report["compared"] == 1 and report["agreed"] == 1 and report["disagreements"] == 0


async def test_live_ends_on_the_page_the_pager_calls_last(monkeypatch):
    adapter = _adapter(end_on_short_page="live")
    page, _ = await _page(adapter, monkeypatch, _html("oc3b_category_last.html"), page=2)
    assert page.items and not page.has_more


async def test_a_repeated_page_ends_it(monkeypatch):
    adapter = _adapter(end_on_short_page="off")
    html = _html("oc4_category_page1.html")
    assert (await _page(adapter, monkeypatch, html, page=1))[0].has_more
    page, _ = await _page(adapter, monkeypatch, html, page=2)
    assert not page.has_more


async def test_page_one_is_never_a_repeat_of_the_last_run(monkeypatch):
    """The ids kept are the previous run's last page: a one-page partition
    read again next run must not be taken for a repeat."""
    adapter = _adapter(end_on_short_page="off")
    html = _html("oc4_category_page1.html")
    assert (await _page(adapter, monkeypatch, html, page=1))[0].has_more
    page, _ = await _page(adapter, monkeypatch, html, page=1)
    assert page.items and page.has_more


async def _missing(adapter, monkeypatch, partition, page, status=404):
    async def fake_get_text(client, url, params=None):
        request = httpx.Request("GET", url, params=params)
        response = httpx.Response(status, request=request)
        raise httpx.HTTPStatusError("missing", request=request, response=response)

    monkeypatch.setattr(oc, "get_text", fake_get_text)
    return await adapter.fetch_page(partition, page)


async def test_a_category_the_shop_deleted_is_an_empty_partition(monkeypatch):
    """OpenCart answers 404 for a deleted category; failing it would hold the
    cycle open every run. Its products are the whole-shop pass's to see."""
    page = await _missing(_adapter(), monkeypatch, "cpu", 1)
    assert page.items == [] and not page.has_more


@pytest.mark.parametrize(
    ("partition", "page", "status"),
    [("", 1, 404), ("cpu", 2, 404), ("cpu", 1, 503)],
)
async def test_any_other_missing_page_still_fails(monkeypatch, partition, page, status):
    with pytest.raises(httpx.HTTPStatusError):
        await _missing(_adapter(), monkeypatch, partition, page, status)


async def test_a_pager_with_products_and_no_cards_is_an_error_not_an_end(monkeypatch):
    html = _html("oc4_category_page1.html").replace("product-layout", "renamed-card")
    with pytest.raises(ValueError, match="no card"):
        await _page(_adapter(), monkeypatch, html)


# --------------------------------------------------------------------------- #
# Partitions, URLs and robots.txt
# --------------------------------------------------------------------------- #

#: One of the shops' robots.txt, as served.
ROBOTS = """User-agent: *
Disallow: /*?page=$
Disallow: /*&page=$
Disallow: /*?sort=
Disallow: /*&sort=
Disallow: /*?order=
Disallow: /*&order=
Disallow: /*?limit=
Disallow: /*&limit=
Disallow: /*?filter_name=
Disallow: /*&filter_name=
Disallow: /*route=checkout/
Disallow: /*route=account/
Disallow: /*route=product/search
Crawl-delay: 5
"""


@pytest.mark.parametrize(
    "partition,page,url",
    [
        ("", 1, f"{OC4}/index.php?route=product%2Fcatalog"),
        ("", 7, f"{OC4}/index.php?route=product%2Fcatalog&page=7"),
        ("107_75", 1, f"{OC4}/index.php?route=product%2Fcategory&path=107_75"),
        ("107_75", 2, f"{OC4}/index.php?route=product%2Fcategory&path=107_75&page=2"),
        ("cpu", 1, f"{OC4}/cpu"),
        ("cpu", 3, f"{OC4}/cpu?page=3"),
        (
            "cpu-●-mobo/processors/amd-processor",
            2,
            f"{OC4}/cpu-%E2%97%8F-mobo/processors/amd-processor?page=2",
        ),
    ],
)
async def test_listing_urls(monkeypatch, partition, page, url):
    _, sent = await _page(
        _adapter(), monkeypatch, _html("oc4_category_past_end.html"), partition, page
    )
    assert sent == [url]
    assert Rules(ROBOTS).allowed(url)
    assert not any(word in url for word in ("limit=", "sort=", "order=", "filter_", "search"))


def test_partitions_and_the_probe():
    assert _adapter().partitions() == [""]
    assert _adapter().probe_url() == f"{OC4}/index.php?route=product%2Fcatalog"
    adapter = _adapter(partition_keys=["107_75", "cpu"], sweep_whole_shop=True)
    assert adapter.partitions() == ["", "107_75", "cpu"]
    assert _adapter(partition_keys=["cpu"]).probe_url() == f"{OC4}/cpu"


def test_partition_keys_may_be_given_as_sitemap_links():
    adapter = _adapter(
        partition_keys=[f"{OC4}/?path=107_75", f"{OC4}/cpu", "/accessories-1/speakers/"]
    )
    assert adapter.partitions() == ["107_75", "cpu", "accessories-1/speakers"]


# --------------------------------------------------------------------------- #
# Categories
# --------------------------------------------------------------------------- #

CROSSWALK = {"cpu": ("electronics", "microcontrollers")}


async def test_the_whole_shop_pass_knows_no_category(monkeypatch):
    adapter = _adapter(categories=CROSSWALK, sweep_whole_shop=True)
    assert adapter.authoritative_categories and adapter.records_categories_seen
    page, _ = await _page(adapter, monkeypatch, _html("oc4_catalog_last.html"), "")
    (item,) = page.items
    assert not adapter.knows_category(item)
    assert adapter.source_categories(item) == []
    assert adapter.category_for(item) is None


async def test_a_category_pass_knows_and_maps_its_category(monkeypatch):
    adapter = _adapter(categories=CROSSWALK)
    page, _ = await _page(adapter, monkeypatch, _html("oc4_category_last.html"), "cpu")
    (item,) = page.items
    assert adapter.knows_category(item)
    assert adapter.source_categories(item) == ["cpu"]
    assert adapter.category_for(item) == ("electronics", "microcontrollers")


async def test_without_a_crosswalk_the_whole_shop_pass_is_the_only_one(monkeypatch):
    adapter = _adapter()
    page, _ = await _page(adapter, monkeypatch, _html("oc4_catalog_last.html"), "")
    assert adapter.knows_category(page.items[0]) and not adapter.authoritative_categories


@pytest.mark.parametrize(
    "name,parent",
    [
        ("108_34_77", "108_34"),
        ("108_34", "108"),
        ("108", None),
        ("cpu", None),
        ("cpu-●-mobo/processors/amd-processor", "cpu-●-mobo/processors"),
    ],
)
def test_category_parent_is_read_off_the_key(name, parent):
    assert _adapter().category_parent(name) == parent


def test_the_sitemap_tree_oc4():
    nodes = {n.key: n for n in category_tree(_html("oc4_sitemap.html"))}
    assert nodes["107"].name == "HARDWARE" and not nodes["107"].leaf
    assert nodes["cpu"].parent == "107" and nodes["cpu"].leaf
    assert nodes["108_34_77"].parent == "108_34" and nodes["108_34_77"].name == "External"
    assert nodes["114"].leaf  # a top-level category with no children is a leaf


def test_the_sitemap_tree_oc3_flat_and_nested():
    flat = category_tree(_html("oc3_sitemap.html"))
    assert flat and all(n.leaf and n.parent is None for n in flat)
    assert "ram" in {n.key for n in flat}
    nested = {n.key: n for n in category_tree(_html("oc3b_sitemap.html"))}
    leaf = nested["cpu-●-mobo/processors/amd-processor"]
    assert leaf.leaf and leaf.parent == "cpu-●-mobo/processors"
    assert not nested["cpu-●-mobo"].leaf


# --------------------------------------------------------------------------- #
# Confirming archive candidates
# --------------------------------------------------------------------------- #


class _Row:
    def __init__(self, external_id):
        self.external_id = external_id
        self.source_url = None


class _Fetcher:
    def __init__(self, pages: dict[str, tuple[int, str]]):
        self.pages = pages
        self.asked: list[tuple[str, str, dict | None]] = []

    async def get(self, label, url, params=None):
        self.asked.append((label, url, params))
        status, text = self.pages[params["product_id"]]
        request = httpx.Request("GET", url, params=params)
        response = httpx.Response(status, text=text, request=request)
        if status >= 400:
            raise httpx.HTTPStatusError("error", request=request, response=response)
        return response


def test_the_product_page_id_is_the_form_s_not_a_related_product_s():
    assert product_page_id(_html("oc4_product.html")) == "7919"
    assert product_page_id(_html("oc3_product.html")) == "2183"
    assert product_page_id("<html></html>") is None


async def test_confirm_listed_reads_each_candidate_by_id():
    fetcher = _Fetcher(
        {
            "7919": (200, _html("oc4_product.html")),
            "999": (404, "Product not found!"),
            "2183": (200, _html("oc4_product.html")),  # another product's page
            "555": (500, "oops"),
        }
    )
    rows = [_Row("7919"), _Row("999"), _Row("2183"), _Row("not-an-id"), _Row("555")]
    out = await _adapter().confirm_listed(rows, fetcher)
    assert out.seen == {"7919"}
    assert out.absent == {"999", "not-an-id"}
    assert out.notes["pages_failed"] == 2  # unasked: neither kept nor archived
    assert all(
        label == "confirm" and params["route"] == "product/product"
        for label, _, params in fetcher.asked
    )


async def test_a_server_error_stops_confirming_and_leaves_the_rest_unasked():
    """A downed origin (521) is not asked about every remaining candidate."""
    fetcher = _Fetcher({"1": (521, ""), "2": (404, ""), "3": (404, "")})
    out = await _adapter().confirm_listed([_Row("1"), _Row("2"), _Row("3")], fetcher)
    assert [params["product_id"] for _, _, params in fetcher.asked] == ["1"]
    assert out.seen == set() and out.absent == set()
    assert out.notes["stopped"] == "HTTP 521"


async def test_confirm_listed_can_be_turned_off():
    assert await _adapter(product_page_veto=False).confirm_listed([_Row("1")], _Fetcher({})) is None


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #


def _source(**config) -> Source:
    return Source(
        source_id="pc-shop",
        adapter="opencart",
        base_url=OC4,
        supplier={"slug": "pc-shop", "name": "PC Shop"},
        enabled=True,
        config=config,
    )


def test_the_registry_builds_it():
    adapter = build_adapter(
        _source(partition_keys=["cpu", "107_75"], sweep_whole_shop=True, end_on_short_page="live")
    )
    assert isinstance(adapter, OpenCartAdapter)
    assert adapter.base_url == OC4 and adapter.partitions() == ["", "cpu", "107_75"]


@pytest.mark.parametrize("config", [{"limit": 100}, {"sort": "p.price"}, {"lang_prefix": "/en"}])
def test_an_unknown_key_is_refused(config):
    with pytest.raises(TypeError):
        build_adapter(_source(**config))


def test_a_bad_short_page_mode_is_refused():
    with pytest.raises(ValueError):
        build_adapter(_source(end_on_short_page="sometimes"))
