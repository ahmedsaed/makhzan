"""WooCommerce shops read from their HTML catalogue (worker/sources/woocommerce_html.py).

Fixtures are real pages of one WooCommerce shop (a theme with its own grid
wrapper and a category filter form), cut down to what the adapter reads and
anonymised: `shop_page1.html` the shop archive's first page, with a side
module's card before the grid; `shop_page_last.html` its last page, with a
variable product; `product_*.html` two product pages. The sale, backorder,
contact-for-price and Product Categories widget cases are WooCommerce's own
templates, written out inline.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.enums import SourceType, StockSignal
from makhzan_schemas.models import Source

from worker import details_seed
from worker.normalize import normalize_item
from worker.sources import woocommerce_html as wh
from worker.sources.base import Page, SourceAdapter, SupplierInfo
from worker.sources.registry import build_adapter
from worker.sources.woocommerce_html import (
    WooCommerceHtmlAdapter,
    category_list,
    details_from_page,
    parse_product_page,
)

FIXTURES = Path(__file__).parent / "fixtures" / "woocommerce_html"
SHOP = "https://shop.example.test"
SUPPLIER = SupplierInfo(slug="t", name="T")


def _html(name: str) -> str:
    return (FIXTURES / name).read_text()


def _adapter(**kw) -> WooCommerceHtmlAdapter:
    kw.setdefault("shop_path", "/products/")
    return WooCommerceHtmlAdapter("t", SHOP, SUPPLIER, **kw)


async def _page(adapter, monkeypatch, html, page=1, status=200):
    sent = []

    async def fake_get_text(client, url, params=None):
        sent.append(url)
        if status != 200:
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError(
                "error", request=request, response=httpx.Response(status, request=request)
            )
        return html

    monkeypatch.setattr(wh, "get_text", fake_get_text)
    return await adapter.fetch_page("", page), sent


def _by_id(items):
    return {item.external_id: item for item in items}


def _card(classes: str, price_html: str, *, sku: str = "") -> str:
    """A card as WooCommerce's own loop template prints it."""
    return f"""
    <li class="product type-product post-9001 status-publish {classes}">
      <a href="{SHOP}/product/thing/" class="woocommerce-LoopProduct-link woocommerce-loop-product__link">
        <img width="300" height="300" src="{SHOP}/wp-content/uploads/thing-300x300.jpg"
             class="attachment-woocommerce_thumbnail size-woocommerce_thumbnail"
             srcset="{SHOP}/wp-content/uploads/thing-300x300.jpg 300w, {SHOP}/wp-content/uploads/thing-600x600.jpg 600w">
        <h2 class="woocommerce-loop-product__title">Thing</h2>
        {price_html}
      </a>
      <a href="?add-to-cart=9001" class="button add_to_cart_button" data-product_id="9001"
         data-product_sku="{sku}">Add to cart</a>
    </li>"""


def _shop(cards: str, *, widget: str = "") -> str:
    return f"""<html><body class="archive woocommerce-shop">
    {widget}
    <main id="main" class="site-main">
      <p class="woocommerce-result-count">Showing 1&ndash;1 of 9 results</p>
      <ul class="products columns-4">{cards}</ul>
    </main></body></html>"""


_EGP = '<span class="woocommerce-Price-amount amount"><bdi>{}&nbsp;<span class="woocommerce-Price-currencySymbol">EGP</span></bdi></span>'


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #


async def test_a_card_gives_what_the_store_api_gave(monkeypatch):
    result, sent = await _page(_adapter(), monkeypatch, _html("shop_page1.html"))
    assert sent == [f"{SHOP}/products/"]
    items = _by_id(result.items)
    # The grid only: the side module's card (789) before it is not the catalogue.
    assert list(items) == ["570767", "570750", "570695", "570731"]
    item = items["570767"]
    # The Store API's id, so a source switched from it keeps its listings.
    assert item.source_url == f"{SHOP}/product/usb-type-c-male-to-mini-usb-female-a/"
    assert item.title == "USB Type-C Male to Mini USB Female Adapter"
    assert (item.price_text, item.currency, item.availability_text) == ("25.00", "EGP", "in stock")
    assert item.images == [f"{SHOP}/wp-content/uploads/2026/12/201807240817408388587-300x300.jpg"]
    assert item.raw["sku"] == "3496300166022"
    # Names, not slugs, from the page's category list; the tree from its nesting.
    assert item.raw["categories"] == ["USB Connector"]
    assert item.category_hint == "USB Connector"
    assert item.raw["shop_category_path"] == ["Connectors & Terminals", "USB Connector"]
    assert result.has_more is True

    norm = normalize_item(item)
    assert norm.price == Decimal("25.00") and norm.stock_signal == StockSignal.IN_STOCK


async def test_later_pages_are_wordpress_s_paged_urls(monkeypatch):
    _, sent = await _page(_adapter(), monkeypatch, _html("shop_page1.html"), page=2)
    assert sent == [f"{SHOP}/products/page/2/"]
    assert WooCommerceHtmlAdapter("t", SHOP, SUPPLIER).page_url(1) == f"{SHOP}/shop/"


def test_a_shop_path_must_be_a_path():
    with pytest.raises(ValueError):
        WooCommerceHtmlAdapter("t", SHOP, SUPPLIER, shop_path="products")


async def test_a_variable_product_is_priced_at_its_lowest_with_the_range_kept(monkeypatch):
    result, _ = await _page(_adapter(), monkeypatch, _html("shop_page_last.html"), page=317)
    item = _by_id(result.items)["550"]
    assert item.price_text == "10.00"
    assert item.raw["price_range"] == {"min": "10.00", "max": "25.00"}
    assert "sku" not in item.raw  # the shop left it empty


async def test_the_result_count_calls_the_last_page(monkeypatch):
    html = _html("shop_page_last.html")  # "Showing 8849–8870 of 8870 results"
    shadow, _ = await _page(_adapter(), monkeypatch, html, page=317)
    assert shadow.has_more is True  # shadow: only noted
    live, _ = await _page(_adapter(end_on_short_page="live"), monkeypatch, html, page=317)
    assert live.has_more is False and len(live.items) == 4
    first, _ = await _page(
        _adapter(end_on_short_page="live"), monkeypatch, _html("shop_page1.html")
    )
    assert first.has_more is True


async def test_the_404_after_the_last_page_ends_the_sweep(monkeypatch):
    result, _ = await _page(_adapter(), monkeypatch, "", page=318, status=404)
    assert result.items == [] and result.has_more is False


async def test_a_404_on_the_first_page_is_a_failure(monkeypatch):
    with pytest.raises(httpx.HTTPStatusError):
        await _page(_adapter(), monkeypatch, "", page=1, status=404)


async def test_a_count_with_no_card_read_is_a_changed_theme_not_an_empty_shop(monkeypatch):
    html = _html("shop_page1.html").replace("type-product", "type-thing")
    with pytest.raises(ValueError, match="no card was read"):
        await _page(_adapter(), monkeypatch, html)


async def test_a_repeated_page_ends_the_sweep(monkeypatch):
    adapter = _adapter()
    await _page(adapter, monkeypatch, _html("shop_page1.html"), page=2)
    again, _ = await _page(adapter, monkeypatch, _html("shop_page1.html"), page=3)
    assert again.has_more is False


async def test_a_sale_prints_both_prices_and_the_paid_one_is_the_price(monkeypatch):
    price = f'<span class="price"><del aria-hidden="true">{_EGP.format("120.00")}</del> <span class="screen-reader-text">Original price was: 120.00.</span><ins aria-hidden="true">{_EGP.format("99.50")}</ins><span class="screen-reader-text">Current price is: 99.50.</span></span>'
    html = _shop(_card("instock sale purchasable product-type-simple", price, sku="AB-1"))
    result, _ = await _page(_adapter(), monkeypatch, html)
    item = result.items[0]
    assert (item.price_text, item.raw["regular_price"], item.raw["sku"]) == (
        "99.50",
        "120.00",
        "AB-1",
    )
    # The largest photo the srcset offers.
    assert item.images == [f"{SHOP}/wp-content/uploads/thing-600x600.jpg"]


@pytest.mark.parametrize(
    ("classes", "stock"),
    [("onbackorder", StockSignal.MADE_TO_ORDER), ("outofstock", StockSignal.OUT_OF_STOCK)],
)
async def test_the_stock_class_is_the_stock(monkeypatch, classes, stock):
    html = _shop(
        _card(f"{classes} purchasable", f'<span class="price">{_EGP.format("5.00")}</span>')
    )
    result, _ = await _page(_adapter(), monkeypatch, html)
    assert normalize_item(result.items[0]).stock_signal == stock


async def test_no_price_on_a_card_that_cannot_be_bought_is_contact_for_price(monkeypatch):
    html = _shop(_card("instock product-type-simple", '<span class="price"></span>'))
    result, _ = await _page(_adapter(), monkeypatch, html)
    item = result.items[0]
    assert item.price_text is None and item.raw["price_on_request"] is True


async def test_woocommerce_s_category_widget_names_the_slugs_too(monkeypatch):
    widget = f"""<ul class="product-categories">
      <li class="cat-item cat-parent"><a href="{SHOP}/product-category/tools/">Tools &amp; Kits</a>
        <ul class="children"><li class="cat-item"><a href="{SHOP}/product-category/tools/hand-tools/">Hand Tools</a></li></ul>
      </li></ul>"""
    html = _shop(
        _card("instock purchasable product_cat-hand-tools product_cat-tools", ""), widget=widget
    )
    result, _ = await _page(_adapter(), monkeypatch, html)
    item = result.items[0]
    assert item.raw["categories"] == ["Hand Tools", "Tools & Kits"]
    assert item.raw["shop_category_path"] == ["Tools & Kits", "Hand Tools"]


async def test_a_slug_no_list_names_keeps_the_stored_category(monkeypatch):
    adapter = _adapter()
    html = _html("shop_page1.html").replace("product_cat-usb-connector", "product_cat-brand-new", 1)
    result, _ = await _page(adapter, monkeypatch, html)
    item = _by_id(result.items)["570767"]
    assert item.raw["unnamed_categories"] == ["brand-new"]
    assert adapter.knows_category(item) is False
    assert adapter.knows_category(_by_id(result.items)["570750"]) is True
    report = adapter.run_report()
    assert report["unnamed_categories"] == ["brand-new"] and report["warnings"]


def test_the_category_list_reads_names_and_nesting():
    from selectolax.parser import HTMLParser

    found = {
        slug: (name, parent)
        for slug, name, parent in category_list(HTMLParser(_html("shop_page1.html")))
    }
    assert found["usb-connector"] == ("USB Connector", "connectors-terminal")
    assert found["connectors-terminal"] == ("Connectors & Terminals", None)


async def test_the_crosswalk_maps_names_with_prefer(monkeypatch):
    adapter = _adapter(
        categories={
            "USB Connector": ("electronics", "connectors"),
            "Connectors & Terminals": ("electronics", "modules"),
        },
        prefer=["Connectors & Terminals"],
    )
    result, _ = await _page(adapter, monkeypatch, _html("shop_page1.html"))
    assert adapter.category_for(result.items[0]) == ("electronics", "connectors")
    assert adapter.source_categories(result.items[0]) == ["USB Connector"]


# --------------------------------------------------------------------------- #
# Product pages
# --------------------------------------------------------------------------- #


def test_a_product_page_gives_id_stock_price_and_gallery():
    page = parse_product_page(_html("product_out_of_stock.html"), SHOP)
    assert page["id"] == "543192"
    assert page["stock"] == "out of stock"
    assert page["price"] == {"amount": "1500.00", "currency": "EGP"}
    assert page["sku"] == "3496300151790"
    assert page["url"] == f"{SHOP}/product/sandisk-128gb-sd-card-200mb-s/"
    assert len(page["images"]) == 2 and page["images"][0].endswith("Memory-Cards-1.jpg")


def test_the_details_are_description_specs_gallery_and_documents():
    details = details_from_page(parse_product_page(_html("product_variable.html"), SHOP), SHOP)
    assert details["description"].startswith("Piezo Buzzer and Vibration Sensor\n")
    # The Additional information table first, then the description's own.
    assert details["specs"]["Sensor type"] == "Vibration / tilt"
    assert "Resonant Frequency" in details["specs"]
    assert len(details["images"]) == 3  # after the first, which the card has
    assert details["documents"][0]["url"].endswith(".pdf")
    assert parse_product_page(_html("product_variable.html"), SHOP).get("sku") is None  # "N/A"


def test_a_page_that_is_no_product_s_has_no_id():
    assert parse_product_page("<html><body class='home'></body></html>", SHOP).get("id") is None


class _Fetcher:
    def __init__(self, pages: dict[str, tuple[int, str]]):
        self.pages = pages
        self.asked: list[tuple[str, str]] = []

    async def get(self, label, url, params=None):
        self.asked.append((label, url))
        status, text = self.pages[url]
        request = httpx.Request("GET", url)
        response = httpx.Response(status, text=text, request=request)
        if status >= 400:
            raise httpx.HTTPStatusError("error", request=request, response=response)
        return response


def _row(external_id, stock=StockSignal.IN_STOCK, url=None):
    return SimpleNamespace(
        external_id=external_id,
        stock_signal=stock,
        source_url=url or f"{SHOP}/product/{external_id}/",
    )


async def test_fetch_details_reads_the_product_page_by_its_url():
    url = f"{SHOP}/product/piezo/"
    fetcher = _Fetcher({url: (200, _html("product_variable.html"))})
    details = await _adapter().fetch_details(_row("789", url=url), fetcher)
    assert fetcher.asked == [("details", url)] and details["description"]
    with pytest.raises(ValueError):
        await _adapter().fetch_details(_row("790", url=url), fetcher)


# --------------------------------------------------------------------------- #
# Archive candidates
# --------------------------------------------------------------------------- #


async def test_confirming_reads_pages_only_for_what_was_last_in_stock():
    oos = f"{SHOP}/product/sandisk/"
    fetcher = _Fetcher(
        {
            oos: (200, _html("product_out_of_stock.html")),
            f"{SHOP}/product/404/": (404, ""),
            f"{SHOP}/product/other/": (200, _html("product_variable.html")),  # not this one
        }
    )
    rows = [
        _row("543192", url=oos),
        _row("404"),
        _row("other"),
        _row("already-out", stock=StockSignal.OUT_OF_STOCK),
    ]
    adapter = _adapter()
    out = await adapter.confirm_listed(rows, fetcher)
    # Last read out of stock: archived, and nothing was sent for it.
    assert out.absent == {"404", "already-out"}
    assert out.notes["out_of_stock_hidden"] == 1 and out.notes["pages_failed"] == 1
    assert [url for _, url in fetcher.asked] == [
        oos,
        f"{SHOP}/product/404/",
        f"{SHOP}/product/other/",
    ]
    assert all(label == "confirm" for label, _ in fetcher.asked)
    # Read from its page: kept, out of stock now, its category untouched.
    (item,) = out.items
    assert item.external_id == "543192" and item.price_text == "1500.00"
    assert normalize_item(item).stock_signal == StockSignal.OUT_OF_STOCK
    assert adapter.knows_category(item) is False


async def test_confirming_reads_at_most_confirm_pages_a_run():
    fetcher = _Fetcher({f"{SHOP}/product/{i}/": (404, "") for i in "abc"})
    out = await _adapter(confirm_pages=2).confirm_listed([_row(i) for i in "abc"], fetcher)
    assert out.absent == {"a", "b"}  # "c" unasked: the cycle holds for it


async def test_a_server_error_stops_confirming():
    fetcher = _Fetcher({f"{SHOP}/product/a/": (503, ""), f"{SHOP}/product/b/": (404, "")})
    out = await _adapter().confirm_listed([_row("a"), _row("b")], fetcher)
    assert out.notes["stopped"] == "HTTP 503" and not out.absent and len(fetcher.asked) == 1


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #


def _source(**config) -> Source:
    return Source(
        source_id="woo-html",
        adapter="woocommerce_html",
        base_url=SHOP,
        supplier={"slug": "woo-html", "name": "Woo"},
        enabled=True,
        config=config,
    )


def test_the_registry_builds_it():
    adapter = build_adapter(
        _source(shop_path="/products/", max_pages_per_run=46, details={"enabled": True})
    )
    assert isinstance(adapter, WooCommerceHtmlAdapter)
    assert adapter.probe_url() == f"{SHOP}/products/"
    assert adapter.partitions() == [""] and adapter.max_pages_per_run == 46
    assert adapter.details.enabled and adapter.categories_on_every_pass


@pytest.mark.parametrize("config", [{"variations": True}, {"per_page": 100}, {"confirm_pages": -1}])
def test_a_bad_or_unknown_key_is_refused(config):
    with pytest.raises((TypeError, ValueError)):
        build_adapter(_source(**config))


# --------------------------------------------------------------------------- #
# Keeping what the Store API gave (worker/details_seed.py)
# --------------------------------------------------------------------------- #


def _listing(**kw):
    base = dict(
        description_en="A card reader.",
        description_ar=None,
        images=["https://x/a.jpg", "https://x/b.jpg"],
        brand="SanDisk",
        attributes={
            "sku": "1",
            "specs": {"Capacity": "128GB"},
            "documents": [{"url": "https://x/d.pdf", "label": "Datasheet"}],
            "variants": [{"title": "Red", "price": 5, "in_stock": True}],
            "stock_quantity": 4,
            "tags": ["SanDisk"],
        },
        last_verified_at=datetime(2026, 12, 8, tzinfo=timezone.utc),
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_the_seed_moves_what_a_card_lacks_under_details():
    listing = _listing()
    assert details_seed.seed(listing) == "seeded"
    attrs = listing.attributes
    assert attrs["details"] == {
        "description": "A card reader.",
        "images": ["https://x/b.jpg"],  # after the first: the card brings its own
        "brand": "SanDisk",
        "specs": {"Capacity": "128GB"},
        "documents": [{"url": "https://x/d.pdf", "label": "Datasheet"}],
        "tags": ["SanDisk"],
    }
    assert attrs["details_fetched_at"] == "2026-12-08T00:00:00+00:00"
    # Variants and counts are not details: their prices and stock would go stale.
    assert "variants" not in attrs["details"] and "stock_quantity" not in attrs["details"]
    assert details_seed.seed(listing) == "already had details"


def test_the_seed_survives_the_next_sweep():
    """What `_upsert_listing` does with a card: carry the details, lay them back on."""
    from worker.details import apply_details, carry_details

    listing = _listing()
    details_seed.seed(listing)
    card = {"platform": "woocommerce", "sku": "1", "categories": ["Storage"]}
    fields = apply_details(
        {
            "description_en": None,
            "description_ar": None,
            "brand": None,
            "images": ["https://x/a-300x300.jpg"],
            "attributes": carry_details(listing.attributes, card),
        }
    )
    assert fields["description_en"] == "A card reader." and fields["brand"] == "SanDisk"
    assert fields["images"] == ["https://x/a-300x300.jpg", "https://x/b.jpg"]
    assert fields["attributes"]["specs"] == {"Capacity": "128GB"}
    assert fields["attributes"]["categories"] == ["Storage"]


def test_the_seed_leaves_a_listing_with_nothing_to_keep():
    listing = _listing(description_en=None, images=["https://x/a.jpg"], brand=None, attributes={})
    assert details_seed.seed(listing) == "nothing to keep"


# --------------------------------------------------------------------------- #
# Switching a source from the Store API adapter (end to end, through the pipeline)
# --------------------------------------------------------------------------- #


class _AllowAll:
    async def allowed(self, url, user_agent):
        return True

    async def crawl_delay(self, url, user_agent):
        return None


class _StoreApiShop(SourceAdapter):
    """What the Store API adapter stored for one of the fixture's products."""

    source_id = "t"
    source_type = SourceType.SCRAPED
    supplier = SUPPLIER
    base_url = SHOP

    async def fetch_page(self, partition: str, page: int) -> Page:
        item = RawItem(
            source="t",
            external_id="570767",
            source_url=f"{SHOP}/product/usb-type-c-male-to-mini-usb-female-a/",
            title="USB Type-C Male to Mini USB Female Adapter",
            description="A small adapter.",
            brand="Generic Co",
            price_text="25.00",
            currency="EGP",
            availability_text="in stock",
            images=[f"{SHOP}/a.jpg", f"{SHOP}/b.jpg"],
            raw={"platform": "woocommerce", "sku": "3496300166022", "specs": {"Type": "USB-C"}},
        )
        return Page([item], has_more=False)


async def test_a_switched_source_keeps_its_listings_and_what_they_showed(monkeypatch):
    from makhzan_schemas.db import SessionLocal
    from makhzan_schemas.models import Listing
    from sqlalchemy import select

    from worker import http as http_mod
    from worker import robots as robots_mod
    from worker.pipeline import run_source

    monkeypatch.setattr(robots_mod, "ROBOTS", _AllowAll())

    async def no_sleep(seconds):
        return None

    monkeypatch.setattr(http_mod.asyncio, "sleep", no_sleep)
    await run_source("t", _StoreApiShop())
    async with SessionLocal() as session:
        (before,) = (await session.execute(select(Listing))).scalars().all()

    tally = await details_seed.main("t", apply=True)
    assert tally == {"seeded": 1}

    async def fake_get_text(client, url, params=None):
        return _html("shop_page_last.html") if "/page/" in url else _html("shop_page1.html")

    monkeypatch.setattr(wh, "get_text", fake_get_text)
    adapter = _adapter(end_on_short_page="live", max_pages_per_run=1)
    await run_source("t", adapter)
    async with SessionLocal() as session:
        rows = {r.external_id: r for r in (await session.execute(select(Listing))).scalars().all()}
    after = rows["570767"]
    assert after.id == before.id  # the same listing, so the same product
    assert after.description_en == "A small adapter." and after.brand == "Generic Co"
    assert after.attributes["specs"] == {"Type": "USB-C"}
    assert after.images == [
        f"{SHOP}/wp-content/uploads/2026/12/201807240817408388587-300x300.jpg",
        f"{SHOP}/b.jpg",
    ]
    assert after.attributes["categories"] == ["USB Connector"]
