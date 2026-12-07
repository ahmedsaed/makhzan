"""An Odoo card's currency is read, never assumed, and a price not in pounds is stored unpriced.

One shop serves its euro pricelist to a visitor outside Egypt: the same product
read from abroad shows `43.68 €` where an Egyptian address sees `2,551.43 LE`.
The adapter used to default every card without microdata to EGP, which would
have stored euros as pounds. The two cards below are that shape (Odoo 17, no
`priceCurrency` microdata, the symbol printed after the value), names changed.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

import pytest
from selectolax.parser import HTMLParser
from worker.normalize import FOREIGN_PRICE, UNKNOWN_CURRENCY, currency_of, normalize_item
from worker.sources.base import SupplierInfo
from worker.sources.odoo import OdooAdapter

BASE = "https://shop.example.test"


def _card(value: str, symbol: str, *, was: str | None = None, before: bool = False) -> str:
    shown = (
        f'{symbol}&nbsp;<span class="oe_currency_value">{value}</span>'
        if before
        else (f'<span class="oe_currency_value">{value}</span>&nbsp;{symbol}')
    )
    struck = (
        f'<del aria-label="Original price" class="me-1 mb-0"><small data-oe-type="monetary">'
        f'<span class="oe_currency_value">{was}</span>&nbsp;{symbol}</small></del>'
        if was
        else ""
    )
    return f"""
<div class="oe_product" data-name="Product"><article class="oe_product_cart">
  <a class="oe_product_image_link" href="/shop/acme-voltage-tester-ut-1-2267">
    <img src="/web/image/product.product/1/image_1024/x?unique=abc1234"></a>
  <h6 class="o_wsale_products_item_title"><a href="/shop/acme-voltage-tester-ut-1-2267">
    <span>Acme AC/DC Voltage Tester</span></a></h6>
  <div class="product_price" aria-label="Price information">
    <span class="mb-0 fw-bold" aria-label="Sale price" data-oe-type="monetary">{shown}</span>
    {struck}
  </div>
</article></div>"""


def _raw(html: str):
    adapter = OdooAdapter("t", BASE, SupplierInfo(slug="t", name="T"))
    card = HTMLParser(html).css_first("div.oe_product")
    return adapter._to_raw(card)


def test_an_egyptian_card_is_read_as_pounds():
    raw = _raw(_card("2,551.43", "LE"))
    assert raw.currency == "EGP"
    norm = normalize_item(raw)
    assert norm.price == Decimal("2551.43") and norm.currency == "EGP"
    assert FOREIGN_PRICE not in (norm.attributes or {})


def test_a_euro_card_is_stored_unpriced_never_as_pounds():
    raw = _raw(_card("43.68", "€", was="50.00"))
    assert raw.currency == "EUR"
    norm = normalize_item(raw)
    assert norm.price is None
    assert norm.currency == "EUR"
    assert norm.attributes[FOREIGN_PRICE] == {"currency": "EUR", "price": "43.68"}
    # The struck-through list price is in euros too: not kept as a "was" price.
    assert "compare_at_price" not in norm.attributes


def test_a_symbol_printed_before_the_value_is_read():
    assert _raw(_card("12.00", "$", before=True)).currency == "USD"


def test_the_struck_list_price_does_not_decide_the_currency():
    html = _card("43.68", "€").replace(
        '<div class="product_price" aria-label="Price information">',
        '<div class="product_price"><del><span><span class="oe_currency_value">9</span>'
        "&nbsp;LE</span></del>",
    )
    assert _raw(html).currency == "EUR"


def test_a_card_showing_no_currency_is_still_read_as_pounds():
    html = _card("120.00", "").replace("&nbsp;", "")
    raw = _raw(html)
    assert raw.currency == "EGP"
    assert normalize_item(raw).price == Decimal("120.00")


def test_microdata_and_symbol_disagreeing_is_unknown():
    """Never guess which one the number is in: a euro price stored as pounds is the bug."""
    html = _card("43.68", "€").replace(
        "</article>", '<span itemprop="priceCurrency" content="EGP"></span></article>'
    )
    assert _raw(html).currency == UNKNOWN_CURRENCY


@pytest.mark.parametrize(
    "shown,code",
    [
        ("\xa0LE", "EGP"),
        ("L.E.", "EGP"),
        ("ج.م", "EGP"),
        ("EGP", "EGP"),
        ("€", "EUR"),
        ("eur", "EUR"),
        ("$", "USD"),
        ("₪", UNKNOWN_CURRENCY),
        ("", None),
        (None, None),
    ],
)
def test_currency_of(shown, code):
    assert currency_of(shown) == code


def test_an_unknown_symbol_is_never_pounds():
    raw = _raw(_card("10.00", "₪"))
    norm = normalize_item(raw)
    assert norm.price is None and norm.currency == UNKNOWN_CURRENCY


async def test_the_run_counts_foreign_prices(monkeypatch):
    """`_ingest_item` counts each foreign price into the run's tally by currency."""
    from worker import pipeline

    counted: Counter = Counter()
    raw = _raw(_card("43.68", "€"))
    adapter = OdooAdapter("t", BASE, SupplierInfo(slug="t", name="T"))

    class Stop(Exception):
        pass

    async def stop(*args, **kwargs):
        raise Stop

    monkeypatch.setattr(pipeline, "_upsert_listing", stop)
    with pytest.raises(Stop):
        await pipeline._ingest_item(None, None, adapter, None, {}, raw, foreign_prices=counted)
    assert counted == Counter({f"{FOREIGN_PRICE}:EUR": 1})
