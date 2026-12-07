"""OpenCart (Journal 3) product pages: the details stage (worker/sources/opencart.py).

Fixtures `*_page_<id>.html` are real product pages of the three PC-hardware
shops (OpenCart 4 `oc4`, OpenCart 3 `oc3` and `oc3b`), read by product id with
the crawler's own client and cut down to the gallery, the product block and the
tabs, inline styles and scripts removed.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from makhzan_schemas.models import Source

from worker.sources import opencart as oc
from worker.sources.base import TOKEN_CARD_HASH, SupplierInfo
from worker.sources.opencart import OpenCartAdapter, parse_product_page
from worker.sources.registry import build_adapter

FIXTURES = Path(__file__).parent / "fixtures" / "opencart"
BASE = "https://shop.example.test"
PAGES = {
    "oc4_page_7919.html": "7919",
    "oc4_page_121.html": "121",
    "oc4_page_2515.html": "2515",
    "oc3_page_2183.html": "2183",
    "oc3_page_1342.html": "1342",
    "oc3_page_3673.html": "3673",
    "oc3b_page_4589.html": "4589",
    "oc3b_page_2304.html": "2304",
    "oc3b_page_2561.html": "2561",
}


def _page(name: str) -> dict:
    return parse_product_page((FIXTURES / name).read_text(), BASE)


@pytest.mark.parametrize("name,product_id", PAGES.items())
def test_every_page_is_its_product_s_and_parses(name, product_id):
    html = (FIXTURES / name).read_text()
    assert oc.product_page_id(html) == product_id
    details = parse_product_page(html, BASE)
    assert details.get("brand")  # every one of these pages names its brand
    assert "stock" not in " ".join(details)  # never a stock count or status
    # The page's stats are attributes, never the keys that become identifiers.
    assert not {"part_number", "mfr_part_number"} & set(details)


def test_oc4_description_specs_and_stats():
    details = _page("oc4_page_7919.html")
    assert details["description"].startswith("Core Identifiers & Architecture")
    assert details["specs"]["Tray Part Numbers (MPN)"] == "CM8071505093012"
    assert details["brand"] == "Intel"
    assert details["model"] == "Intel Core i5-14400 (Tray)"
    assert details["mpn"] == "CM8071505093012"
    assert "images" not in details  # its one photo is the card's


def test_a_page_with_no_description():
    details = _page("oc3_page_1342.html")
    assert "description" not in details and "specs" not in details
    # Five more photos than the card's, at their largest size.
    assert len(details["images"]) == 5
    assert all(url.endswith("-1500x1500.jpg") for url in details["images"])
    # This shop's stats are copied from another product: kept, never trusted.
    assert details["model"] == "220-GT-0750-Y2"
    assert details["mpn"].startswith("Corsair HX1000")


def test_a_page_with_no_specs():
    details = _page("oc3_page_2183.html")
    assert details["description"].startswith("Available Color")
    assert "specs" not in details
    assert len(details["images"]) == 7


def test_a_description_table_is_read_as_specs_name_then_value():
    details = _page("oc3b_page_2304.html")
    assert details["specs"]["Brand"] == "AMD"
    assert details["specs"]["Name"] == "Ryzen 5 5500"
    assert details["model"] == "100-100000457BOX"


def test_the_tab_s_description_not_another_block_of_that_class():
    # The page also has an "Ask a Question About This Product" block with
    # the same class outside the tabs.
    details = _page("oc3b_page_4589.html")
    assert "Ask a Question" not in details["description"]
    assert details["specs"]["Series"] == "Ryzen 9 9000 Series"


def test_a_looping_gallery_does_not_repeat_the_card_s_photo():
    details = _page("oc3b_page_4589.html")
    assert (
        details["images"] == [url for url in details["images"] if "61w+diTqiuL" not in url]
        and len(details["images"]) == 1
    )


def test_a_specification_tab_is_read():
    # Synthetic: OpenCart's own Specification tab (attribute groups). None of
    # the three shops fills attribute groups on the pages read.
    html = """<div id="product"><input name="product_id" value="1"></div>
    <div id="tab-specification"><table class="table table-bordered">
    <thead><tr><td colspan="2"><strong>Memory</strong></td></tr></thead>
    <tbody><tr><td>Capacity</td><td>16GB</td></tr><tr><td>Speed</td><td>3200MHz</td></tr></tbody>
    </table></div>"""
    assert parse_product_page(html, BASE)["specs"] == {"Capacity": "16GB", "Speed": "3200MHz"}


def test_a_page_that_is_not_a_product_page_is_an_error():
    with pytest.raises(ValueError):
        parse_product_page("<html><body><h1>Product not found!</h1></body></html>", BASE)


# --------------------------------------------------------------------------- #
# fetch_details, the change token, the registry
# --------------------------------------------------------------------------- #


class _Listing:
    def __init__(self, external_id):
        self.external_id = external_id
        self.source_url = f"{BASE}/some-product"


class _Fetcher:
    def __init__(self, html):
        self.html = html
        self.asked = []

    async def get(self, label, url, params=None):
        self.asked.append((label, url, params))
        return httpx.Response(200, text=self.html, request=httpx.Request("GET", url))


def _adapter(**kw) -> OpenCartAdapter:
    return OpenCartAdapter("t", BASE, SupplierInfo(slug="t", name="T"), **kw)


async def test_fetch_details_reads_the_page_by_id():
    fetcher = _Fetcher((FIXTURES / "oc3_page_3673.html").read_text())
    details = await _adapter(details={"enabled": True}).fetch_details(_Listing("3673"), fetcher)
    assert fetcher.asked == [
        ("details", f"{BASE}/index.php", {"route": "product/product", "product_id": "3673"})
    ]
    assert details["specs"]["Memory Capacity"] == "32GB (2 x 16GB)"


async def test_fetch_details_refuses_another_product_s_page():
    fetcher = _Fetcher((FIXTURES / "oc3_page_3673.html").read_text())
    with pytest.raises(ValueError, match="not that product"):
        await _adapter().fetch_details(_Listing("2183"), fetcher)
    with pytest.raises(ValueError):
        await _adapter().fetch_details(_Listing("abc"), fetcher)


async def _cards(monkeypatch, name, partition):
    async def fake_get_text(client, url, params=None):
        return (FIXTURES / name).read_text()

    monkeypatch.setattr(oc, "get_text", fake_get_text)
    return {i.external_id: i for i in (await _adapter().fetch_page(partition, 1)).items}


async def test_the_change_token_is_a_hash_of_the_card(monkeypatch):
    adapter = _adapter()
    assert adapter.token_kind == TOKEN_CARD_HASH
    one = (await _cards(monkeypatch, "oc4_category_page1.html", "cpu"))["7919"]
    other = (await _cards(monkeypatch, "oc4_category_page1.html", "107_99"))["7919"]
    token = adapter.change_token(one)
    assert token and token.startswith("h")
    # The category it was seen under is not part of it.
    assert adapter.change_token(other) == token
    html = (FIXTURES / "oc4_category_page1.html").read_text().replace("8,999EGP", "8,499EGP")

    async def fake_get_text(client, url, params=None):
        return html

    monkeypatch.setattr(oc, "get_text", fake_get_text)
    repriced = {i.external_id: i for i in (await adapter.fetch_page("cpu", 1)).items}["7919"]
    assert adapter.change_token(repriced) != token


def _source(**config) -> Source:
    return Source(
        source_id="pc-shop",
        adapter="opencart",
        base_url=BASE,
        supplier={"slug": "pc-shop", "name": "PC Shop"},
        enabled=True,
        config=config,
    )


def test_the_registry_accepts_details():
    adapter = build_adapter(_source(details={"enabled": True, "per_run": 20, "max_age_days": 60}))
    assert adapter.details.enabled and adapter.details.per_run == 20
    assert not build_adapter(_source()).details.enabled


def test_the_registry_refuses_an_unknown_details_key():
    with pytest.raises(TypeError):
        build_adapter(_source(details={"enabled": True, "per_rn": 5}))
