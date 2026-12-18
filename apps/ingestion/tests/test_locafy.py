"""Shops on the Locafy storefront (worker/sources/locafy.py).

Fixtures are real pages of one Egyptian electronics shop (2026-12-18), cut down
to what the adapter reads: a category page's Livewire component (heading,
grid, pager) with a few of its cards, a product page's component and JSON-LD,
and the home page's mega-menu JSON.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from makhzan_schemas.enums import StockSignal
from makhzan_schemas.models import Source

from worker.normalize import normalize_item
from worker.sources import locafy as lc
from worker.sources.base import TOKEN_CARD_HASH, SupplierInfo
from worker.sources.locafy import LocafyAdapter, category_tree, parse_product_page
from worker.sources.registry import build_adapter

FIXTURES = Path(__file__).parent / "fixtures" / "locafy"
SUPPLIER = SupplierInfo(slug="t", name="T")
SHOP = "https://electra.store"
CAPACITORS = "components/capacitors"


def _html(name: str) -> str:
    return (FIXTURES / name).read_text()


def _adapter(**kw) -> LocafyAdapter:
    kw.setdefault("partition_keys", [CAPACITORS, "components", "camera"])
    return LocafyAdapter("t", SHOP, SUPPLIER, **kw)


async def _page(adapter, monkeypatch, html, partition=CAPACITORS, page=1):
    sent = []

    async def fake_get_text(client, url, params=None):
        sent.append(url)
        return html

    monkeypatch.setattr(lc, "get_text", fake_get_text)
    result = await adapter.fetch_page(partition, page)
    return result, sent


def _by_id(items):
    return {item.external_id: item for item in items}


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #


async def test_a_card_gives_id_title_price_stock_photo_and_link(monkeypatch):
    page, sent = await _page(_adapter(), monkeypatch, _html("category_page1.html"))
    assert sent == [f"{SHOP}/categories/capacitors"]
    # Three buttons a card name its product; each card is read once.
    assert [item.external_id for item in page.items] == ["5565", "5506", "5351"]
    item = page.items[0]
    assert item.title == "Nichicon 680µF 250V Aluminum Electrolytic Capacitor 25×40mm"
    assert item.source_url == (
        f"{SHOP}/products/nichicon-680f-250v-aluminum-electrolytic-capacitor-2540mm"
    )
    assert item.price_text == "65.00 EGP" and item.currency == "EGP"
    assert item.images == [f"{SHOP}/storage/40418/01MA1NSMWNZTPW04ZGEDPA91TT.jpg"]
    assert item.raw["category"] == CAPACITORS and item.raw["category_name"] == "Capacitors"
    # The vendor line is the shop's own name on every card: not a brand.
    assert item.brand is None
    norm = normalize_item(item)
    assert norm.price == Decimal("65.00") and norm.stock_signal == StockSignal.IN_STOCK


async def test_the_out_of_stock_badge_is_the_stock(monkeypatch):
    page, sent = await _page(_adapter(), monkeypatch, _html("category_out_of_stock.html"), page=2)
    assert sent == [f"{SHOP}/categories/capacitors?page=2"]
    assert page.items and all(i.availability_text == "out of stock" for i in page.items)
    assert normalize_item(page.items[0]).stock_signal == StockSignal.OUT_OF_STOCK


async def test_a_sale_pays_the_new_price_and_keeps_the_old(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _html("category_sale.html"), "components")
    items = _by_id(page.items)
    item = items["5182"]
    assert item.title.startswith("FGH40N60 IGBT Transistors")
    assert item.price_text == "85.00 EGP" and item.raw["compare_at_price"] == "95.00"
    assert normalize_item(item).price == Decimal("85.00")
    assert "compare_at_price" not in items["5565"].raw  # no sale, no old price


async def test_the_change_token_is_a_hash_of_the_card(monkeypatch):
    adapter = _adapter()
    assert adapter.token_kind == TOKEN_CARD_HASH
    page, _ = await _page(adapter, monkeypatch, _html("category_page1.html"))
    again, _ = await _page(adapter, monkeypatch, _html("category_page1.html"), "components")
    token = adapter.change_token(page.items[0])
    assert token and token.startswith("h")
    # The same card under another category: the same token.
    assert adapter.change_token(again.items[0]) == token
    moved = _html("category_page1.html").replace("65.00 EGP", "66.00 EGP")
    changed, _ = await _page(adapter, monkeypatch, moved)
    assert adapter.change_token(changed.items[0]) != token


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #


async def test_the_page_after_the_last_is_empty_and_ends_it(monkeypatch):
    page, _ = await _page(_adapter(), monkeypatch, _html("category_past_the_end.html"), page=10)
    assert page.items == [] and page.has_more is False


async def test_an_empty_page_the_heading_counts_products_on_is_an_error(monkeypatch):
    # "202 Products": page 3 should hold cards. A grid that yields none is a
    # changed theme, never the end of the category.
    with pytest.raises(ValueError, match="no card was read"):
        await _page(_adapter(), monkeypatch, _html("category_past_the_end.html"), page=3)


async def test_the_pager_says_which_page_is_the_last(monkeypatch):
    adapter = _adapter(end_on_short_page="live")
    page, _ = await _page(adapter, monkeypatch, _html("category_page1.html"))
    assert page.has_more  # "Showing 1 to 24 of 202"
    last = _html("category_page1.html").replace(
        '<span class="font-medium">24</span>', '<span class="font-medium">202</span>', 1
    )
    page, _ = await _page(adapter, monkeypatch, last, page=9)
    assert page.items and page.has_more is False


async def test_a_category_of_one_page_has_no_pager_and_its_count_decides(monkeypatch):
    adapter = _adapter(end_on_short_page="live")
    page, sent = await _page(adapter, monkeypatch, _html("category_single_page.html"), "camera")
    assert sent == [f"{SHOP}/categories/camera"]
    assert page.items and page.has_more is False  # "7 Products"


async def test_a_repeated_page_ends_it(monkeypatch):
    adapter = _adapter()
    first, _ = await _page(adapter, monkeypatch, _html("category_page1.html"), page=2)
    assert first.has_more
    again, _ = await _page(adapter, monkeypatch, _html("category_page1.html"), page=3)
    assert again.items and again.has_more is False


async def test_a_category_the_shop_deleted_is_an_empty_partition(monkeypatch):
    async def gone(client, url, params=None):
        request = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("404", request=request, response=httpx.Response(404))

    monkeypatch.setattr(lc, "get_text", gone)
    page = await _adapter().fetch_page(CAPACITORS, 1)
    assert page.items == [] and page.has_more is False
    with pytest.raises(httpx.HTTPStatusError):
        await _adapter().fetch_page(CAPACITORS, 2)


# --------------------------------------------------------------------------- #
# Partitions and categories
# --------------------------------------------------------------------------- #


def test_partitions_are_slug_paths_and_the_url_takes_the_last_slug():
    adapter = _adapter(
        partition_keys=["components/capacitors", f"{SHOP}/categories/camera/", "/tools/"]
    )
    assert adapter.partitions() == ["components/capacitors", "camera", "tools", "census"]
    assert adapter.probe_url() == f"{SHOP}/categories/capacitors"
    assert adapter.page_url("components/capacitors", 3) == f"{SHOP}/categories/capacitors?page=3"


def test_a_shop_with_no_category_to_sweep_is_refused():
    with pytest.raises(ValueError, match="partitions"):
        LocafyAdapter("t", SHOP, SUPPLIER)


@pytest.mark.parametrize(
    "name, parent",
    [
        ("components/capacitors", "components"),
        (
            "developments-boards/arduino-boards/arduino-accessories",
            "developments-boards/arduino-boards",
        ),
        ("camera", None),
    ],
)
def test_category_parent_is_read_off_the_key(name, parent):
    assert _adapter().category_parent(name) == parent


async def test_a_category_pass_knows_and_maps_its_category(monkeypatch):
    adapter = _adapter(categories={CAPACITORS: ("electronics", "capacitors")})
    assert adapter.authoritative_categories and adapter.records_categories_seen
    page, _ = await _page(adapter, monkeypatch, _html("category_page1.html"))
    item = page.items[0]
    assert adapter.knows_category(item)
    assert adapter.source_categories(item) == [CAPACITORS]
    assert adapter.category_for(item) == ("electronics", "capacitors")


def test_the_menu_gives_the_tree_parents_first():
    tree = dict(category_tree(_html("home_menu.html")))
    assert tree["components"] == "Components"
    assert tree["components/capacitors"] == "Capacitors"
    assert tree["developments-boards/arduino-boards/arduino-accessories"] == "Arduino Accessories"
    paths = [path for path, _ in category_tree(_html("home_menu.html"))]
    assert paths.index("components") < paths.index("components/capacitors")
    assert category_tree("<html></html>") == []


# --------------------------------------------------------------------------- #
# Product pages and details
# --------------------------------------------------------------------------- #


def test_a_product_page_gives_id_price_stock_gallery_and_sku():
    page = parse_product_page(_html("product_gallery.html"), SHOP)
    assert page["id"] == "4243"  # the product-detail component's model key
    assert page["title"] == "Stepper motor Nema 17 Used"
    assert page["price"] == "75.00 EGP" and page["currency"] == "EGP"
    assert page["stock"] == "in stock"
    assert page["images"][0] == f"{SHOP}/storage/35861/image-2-1.jpg"
    assert len(page["images"]) == 3
    assert page["sku"] == "NE-1703" and page["category"] == "Motors"
    assert "was" not in page
    oos = parse_product_page(_html("product_out_of_stock.html"), SHOP)
    assert oos["id"] == "4" and oos["stock"] == "out of stock"


def test_a_page_that_is_no_product_s_has_no_id():
    assert parse_product_page(_html("category_page1.html"), SHOP) == {}


def test_the_details_are_description_specs_gallery_and_the_sku():
    page = parse_product_page(_html("product_gallery.html"), SHOP)
    details = lc.details_from_page(page, SHOP)
    assert details["description"].startswith("Used Nema 17 Stepper Motor")
    assert details["specs"]["Step angle"].startswith("1.8°")
    # The first photo is the card's.
    assert details["images"] == page["images"][1:]
    # The shop's own code, kept as an attribute: never a part number.
    assert details["sku"] == "NE-1703"
    assert "mfr_part_number" not in details and "brand" not in details


class _Fetcher:
    def __init__(self, pages: dict[str, tuple[int, str]], final: dict[str, str] | None = None):
        self.pages = pages
        self.final = final or {}
        self.asked: list[tuple[str, str]] = []

    async def get(self, label, url, params=None):
        self.asked.append((label, url))
        status, text = self.pages[url]
        request = httpx.Request("GET", self.final.get(url, url))
        response = httpx.Response(status, text=text, request=request)
        if status >= 400:
            raise httpx.HTTPStatusError("error", request=request, response=response)
        return response


def _row(external_id, slug, stock=StockSignal.IN_STOCK):
    return SimpleNamespace(
        external_id=external_id, stock_signal=stock, source_url=f"{SHOP}/products/{slug}"
    )


async def test_fetch_details_reads_the_product_page_by_its_url():
    url = f"{SHOP}/products/stepper-motor-nema-17-used"
    fetcher = _Fetcher({url: (200, _html("product_gallery.html"))})
    details = await _adapter().fetch_details(_row("4243", "stepper-motor-nema-17-used"), fetcher)
    assert fetcher.asked == [("details", url)] and details["description"]
    with pytest.raises(ValueError):
        await _adapter().fetch_details(_row("4244", "stepper-motor-nema-17-used"), fetcher)


# --------------------------------------------------------------------------- #
# Archive candidates
# --------------------------------------------------------------------------- #

SITEMAP = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>{SHOP}/products/stepper-motor-nema-17-used</loc><lastmod>2026-12-18T04:00:26+02:00</lastmod></url>
<url><loc>{SHOP}/products/47uf-16v-tantalum-capacitor</loc></url>
<url><loc>{SHOP}/products/gone-since</loc></url>
<url><loc>{SHOP}/products/moved-away</loc></url>
</urlset>"""


async def test_confirming_checks_the_sitemap_then_reads_the_pages_it_holds():
    fetcher = _Fetcher(
        {
            f"{SHOP}/sitemap-products.xml": (200, SITEMAP),
            f"{SHOP}/products/stepper-motor-nema-17-used": (200, _html("product_gallery.html")),
            f"{SHOP}/products/47uf-16v-tantalum-capacitor": (200, _html("product_gallery.html")),
            f"{SHOP}/products/gone-since": (404, ""),
            f"{SHOP}/products/moved-away": (200, "<html><body>home</body></html>"),
        },
        final={f"{SHOP}/products/moved-away": f"{SHOP}/"},
    )
    rows = [
        _row("4243", "stepper-motor-nema-17-used"),
        _row("4", "47uf-16v-tantalum-capacitor"),  # its URL now serves another product
        _row("9", "gone-since"),
        _row("10", "moved-away"),
        _row("11", "not-in-the-sitemap"),
    ]
    adapter = _adapter()
    out = await adapter.confirm_listed(rows, fetcher)
    assert out.absent == {"9", "10", "11"}
    assert out.notes["sitemap_products"] == 4 and out.notes["held_by_sitemap"] == 4
    assert out.notes["pages_failed"] == 1  # "4": left unasked, not archived
    # Nothing is sent for a candidate the sitemap no longer lists.
    assert f"{SHOP}/products/not-in-the-sitemap" not in [url for _, url in fetcher.asked]
    assert all(label == "confirm" for label, _ in fetcher.asked)
    # Read from its page: kept with its price and stock, its category untouched.
    (item,) = out.items
    assert item.external_id == "4243" and item.price_text == "75.00 EGP"
    assert normalize_item(item).stock_signal == StockSignal.IN_STOCK
    assert adapter.knows_category(item) is False


async def test_confirming_reads_at_most_confirm_pages_a_run():
    urls = {f"{SHOP}/products/{i}": (404, "") for i in "abc"}
    sitemap = "<urlset>" + "".join(f"<loc>{u}</loc>" for u in urls) + "</urlset>"
    fetcher = _Fetcher({f"{SHOP}/sitemap-products.xml": (200, sitemap), **urls})
    out = await _adapter(confirm_pages=2).confirm_listed([_row(i, i) for i in "abc"], fetcher)
    assert out.absent == {"a", "b"}  # "c" unasked: the cycle holds for it


async def test_an_unreadable_sitemap_holds_every_candidate_for_its_page():
    fetcher = _Fetcher({f"{SHOP}/sitemap-products.xml": (404, ""), f"{SHOP}/products/a": (404, "")})
    out = await _adapter().confirm_listed([_row("a", "a")], fetcher)
    assert out.notes["sitemap"] == "unreadable" and out.absent == {"a"}


async def test_a_server_error_stops_confirming():
    fetcher = _Fetcher({f"{SHOP}/sitemap-products.xml": (503, "")})
    out = await _adapter().confirm_listed([_row("a", "a")], fetcher)
    assert out.notes["stopped"] == "HTTP 503" and not out.absent and not out.items
    fetcher = _Fetcher(
        {
            f"{SHOP}/sitemap-products.xml": (200, SITEMAP),
            f"{SHOP}/products/gone-since": (502, ""),
            f"{SHOP}/products/moved-away": (404, ""),
        }
    )
    out = await _adapter().confirm_listed(
        [_row("9", "gone-since"), _row("10", "moved-away")], fetcher
    )
    assert out.notes["stopped"] == "HTTP 502" and not out.absent


async def test_a_confirmed_listing_keeps_its_stored_change_token():
    """The page has no card to hash: a token lost would read as changed to the
    details stage, which would read the product page again."""
    url = f"{SHOP}/products/stepper-motor-nema-17-used"
    fetcher = _Fetcher(
        {f"{SHOP}/sitemap-products.xml": (200, SITEMAP), url: (200, _html("product_gallery.html"))}
    )
    row = _row("4243", "stepper-motor-nema-17-used")
    row.attributes = {"change_token": "from-the-card", "details_token": "from-the-card"}
    adapter = _adapter()
    (item,) = (await adapter.confirm_listed([row], fetcher)).items
    assert adapter.change_token(item) == "from-the-card"
    # A listing stored before it had one gets none, rather than an invented one.
    bare = _row("4243", "stepper-motor-nema-17-used")
    (item,) = (await adapter.confirm_listed([bare], fetcher)).items
    assert adapter.change_token(item) is None


# --------------------------------------------------------------------------- #
# The census
# --------------------------------------------------------------------------- #

CENSUS_SITEMAP = f"""<urlset>
<url><loc>{SHOP}/products/a9-fty-battery-ip-wireless-camera</loc></url>
<url><loc>{SHOP}/products/filed-under-nothing</loc></url>
<url><loc>{SHOP}/products/in-a-new-category</loc></url>
</urlset>"""


def _census_pages(monkeypatch, pages: dict[str, str | int]) -> list[str]:
    sent: list[str] = []

    async def fake_get_text(client, url, params=None):
        sent.append(url)
        answer = pages[url]
        if isinstance(answer, int):
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError(
                "error", request=request, response=httpx.Response(answer, request=request)
            )
        return answer

    monkeypatch.setattr(lc, "get_text", fake_get_text)
    return sent


async def test_the_census_is_swept_last_creates_nothing_and_reports(monkeypatch):
    sent = _census_pages(
        monkeypatch,
        {f"{SHOP}/sitemap-products.xml": CENSUS_SITEMAP, f"{SHOP}/": _html("home_menu.html")},
    )
    adapter = _adapter(partition_keys=["camera", "components/capacitors"])
    assert adapter.partitions()[-1] == "census"
    page = await adapter.fetch_page("census", 1)
    assert page.items == [] and page.has_more is False
    assert sent == [f"{SHOP}/sitemap-products.xml", f"{SHOP}/"]
    assert adapter.extra_requests() == {"census": 1}
    report = adapter.run_report()
    assert report["sitemap_products"] == 3 and report["menu_categories"] == 242
    # Every menu category but the two swept, by slug: a new one would be here.
    assert report["categories_not_swept_count"] == 240
    assert "smart-home (Smart Home)" in report["categories_not_swept"]
    assert "camera (Camera)" not in report["categories_not_swept"]
    # Told what the cycle's sweep saw: the rest of the sitemap, by path.
    adapter.cycle_swept({f"{SHOP}/products/a9-fty-battery-ip-wireless-camera"})
    report = adapter.run_report()
    assert report["sitemap_unseen_count"] == 2
    assert report["sitemap_unseen"] == [
        "/products/filed-under-nothing",
        "/products/in-a-new-category",
    ]
    assert len(report["warnings"]) == 2


async def test_a_missing_sitemap_or_menu_is_reported_not_raised(monkeypatch):
    _census_pages(monkeypatch, {f"{SHOP}/sitemap-products.xml": 404, f"{SHOP}/": "<html/>"})
    adapter = _adapter()
    await adapter.fetch_page("census", 1)
    report = adapter.run_report()
    assert report["sitemap"] == "unreadable" and report["category_menu"] == "unreadable"
    adapter.cycle_swept(set())
    assert "sitemap_unseen_count" not in adapter.run_report()
    # A server error is a failed page, read again next run, as any other.
    _census_pages(monkeypatch, {f"{SHOP}/sitemap-products.xml": 503})
    with pytest.raises(httpx.HTTPStatusError):
        await _adapter().fetch_page("census", 1)


async def test_without_a_census_this_run_the_cycle_check_says_nothing():
    adapter = _adapter()
    adapter.cycle_swept({f"{SHOP}/products/x"})
    assert set(adapter.run_report()) <= {"short_page"}


async def test_confirming_reuses_the_census_sitemap(monkeypatch):
    _census_pages(
        monkeypatch, {f"{SHOP}/sitemap-products.xml": SITEMAP, f"{SHOP}/": _html("home_menu.html")}
    )
    adapter = _adapter()
    await adapter.fetch_page("census", 1)
    fetcher = _Fetcher({f"{SHOP}/products/gone-since": (404, "")})
    out = await adapter.confirm_listed(
        [_row("9", "gone-since"), _row("11", "not-in-the-sitemap")], fetcher
    )
    assert out.absent == {"9", "11"} and out.notes["sitemap_products"] == 4
    assert fetcher.asked == [("confirm", f"{SHOP}/products/gone-since")]


def test_census_is_no_category_key():
    with pytest.raises(ValueError, match="census"):
        _adapter(partition_keys=["camera", "census"])


async def test_a_cycle_reports_what_the_sitemap_lists_and_no_sweep_saw(monkeypatch):
    """Through the pipeline: the sweep's sightings, never the sitemap's, are stored."""
    from makhzan_schemas.db import SessionLocal
    from makhzan_schemas.models import IngestionRun, Listing
    from sqlalchemy import select

    from worker.pipeline import run_source

    _census_pages(
        monkeypatch,
        {
            f"{SHOP}/categories/camera": _html("category_single_page.html"),
            f"{SHOP}/categories/camera?page=2": "<html><body></body></html>",
            f"{SHOP}/sitemap-products.xml": CENSUS_SITEMAP,
            f"{SHOP}/": _html("home_menu.html"),
        },
    )
    adapter = _adapter(partition_keys=["camera"], polite_delay=0)
    await run_source("t", adapter)
    async with SessionLocal() as s:
        urls = set(await s.scalars(select(Listing.source_url).where(Listing.source == "t")))
        stats = await s.scalar(select(IngestionRun.stats).where(IngestionRun.source == "t"))
    assert f"{SHOP}/products/a9-fty-battery-ip-wireless-camera" in urls
    assert not {u for u in urls if "filed-under-nothing" in u or "new-category" in u}
    assert "cycle" in stats  # the census closed the cycle's sweep
    report = stats["source_report"]
    assert report["sitemap_unseen"] == [
        "/products/filed-under-nothing",
        "/products/in-a-new-category",
    ]
    assert stats["requests"].get("census") == 1


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #


def _source(**config) -> Source:
    return Source(
        source_id="locafy-shop",
        adapter="locafy",
        base_url=SHOP,
        supplier={"slug": "locafy-shop", "name": "Shop"},
        enabled=True,
        config=config,
    )


def test_the_registry_builds_it():
    adapter = build_adapter(
        _source(
            partition_keys=[CAPACITORS, "camera"],
            max_pages_per_run=60,
            details={"enabled": True, "per_run": 50},
        )
    )
    assert isinstance(adapter, LocafyAdapter)
    assert adapter.partitions() == [CAPACITORS, "camera", "census"]
    assert adapter.max_pages_per_run == 60
    assert adapter.details.enabled and adapter.details.per_run == 50


@pytest.mark.parametrize(
    "config",
    [
        {"sweep_whole_shop": True},
        {"sort": "newest"},
        {"confirm_pages": -1},
        {"partition_keys": [""]},
    ],
)
def test_a_bad_or_unknown_key_is_refused(config):
    with pytest.raises((TypeError, ValueError)):
        build_adapter(_source(**{"partition_keys": [CAPACITORS], **config}))
