"""Shared normalization: RawItem -> NormalizedListing.

Centralised so every source gets consistent price parsing, Arabic handling,
stock interpretation, and confidence scoring. This is intentionally rule-based
and conservative for V1; an LLM extraction pass can slot in here later for the
messy long tail without changing the adapter contract.
"""

from __future__ import annotations

import html
import re
from decimal import Decimal, InvalidOperation

from makhzan_schemas.contracts import NormalizedListing, RawItem
from makhzan_schemas.enums import DEFAULT_CURRENCY, ReviewReason, StockSignal
from makhzan_schemas.domains import get_profile
from makhzan_schemas.domains.crosswalks import normalize_category_name

# Arabic-Indic digits -> ASCII, so "٣٥٠" parses like "350".
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# Confidence below this routes the item to the review queue instead of going live.
REVIEW_THRESHOLD = 0.6

_ARABIC_RE = re.compile(r"[؀-ۿ]")
_PRICE_RE = re.compile(r"\d[\d,]*\.?\d*")

_OUT_OF_STOCK_HINTS = ("out of stock", "sold out", "غير متوفر", "نفذ", "unavailable")
_IN_STOCK_HINTS = ("in stock", "متوفر", "available")
_ORDER_HINTS = ("made to order", "arriving soon", "بالطلب", "pre-order", "preorder")


def _has_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text))


def clean_text(text: str | None) -> str | None:
    """Decode HTML entities (titles arrive as e.g. 'A &#038; B') and collapse whitespace."""
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return cleaned or None


def clean_description(text: str | None) -> str | None:
    """`clean_text`, line by line: a description keeps the line breaks it came with.

    The product page shows descriptions with `white-space: pre-line`, so a list
    or a spec table an adapter rendered one item per line stays readable instead
    of becoming one paragraph. Blank lines are dropped; text without line breaks
    comes out exactly as `clean_text` would make it.
    """
    if not text:
        return None
    lines = (clean_text(line) for line in text.splitlines())
    cleaned = "\n".join(line for line in lines if line)
    return cleaned or None


#: What a shop may print beside a price, folded (lowercase, no spaces), to an
#: ISO 4217 code. Egyptian shops write the pound many ways; anything else is
#: another currency, and a symbol not listed here is `UNKNOWN_CURRENCY`.
_CURRENCY_SYMBOLS = {
    "le": "EGP",
    "l.e": "EGP",
    "l.e.": "EGP",
    "e£": "EGP",
    "egp": "EGP",
    "ج.م": "EGP",
    "ج.م.": "EGP",
    "جم": "EGP",
    "جنيه": "EGP",
    "€": "EUR",
    "$": "USD",
    "us$": "USD",
    "£": "GBP",
    "ر.س": "SAR",
    "د.إ": "AED",
}

#: ISO 4217's "no currency": a symbol we cannot read. Never EGP, so a price
#: shown beside it is stored unpriced (`normalize_item`) and counted.
UNKNOWN_CURRENCY = "XXX"

#: `attributes` key of a price shown in another currency, stored unpriced.
FOREIGN_PRICE = "foreign_price"
#: `attributes` key of a placeholder the shop showed instead of a price
#: (`placeholder_prices` in its source config), stored unpriced.
PLACEHOLDER_PRICE = "placeholder_price"


def currency_of(shown: str | None) -> str | None:
    """The ISO code for what a shop printed beside a price, or None when it printed nothing.

    A three-letter code is taken as written ("EUR"); a symbol is looked up
    ("€", "LE"); anything else is `UNKNOWN_CURRENCY`, never EGP.
    """
    folded = re.sub(r"\s+", "", (shown or "").replace("\xa0", " ")).lower()
    if not folded:
        return None
    if re.fullmatch(r"[a-z]{3}", folded):
        return folded.upper()
    return _CURRENCY_SYMBOLS.get(folded, UNKNOWN_CURRENCY)


def parse_price(price_text: str | None) -> Decimal | None:
    if not price_text:
        return None
    normalized = price_text.translate(_ARABIC_DIGITS)
    match = _PRICE_RE.search(normalized)
    if not match:
        return None
    try:
        value = Decimal(match.group(0).replace(",", ""))
    except InvalidOperation:
        return None
    # A price of 0 (or less) means "unpriced", not free.
    return value if value > 0 else None


def parse_stock(availability_text: str | None) -> StockSignal:
    if not availability_text:
        return StockSignal.UNKNOWN
    text = availability_text.strip().lower()
    if any(h in text for h in _OUT_OF_STOCK_HINTS):
        return StockSignal.OUT_OF_STOCK
    if any(h in text for h in _ORDER_HINTS):
        return StockSignal.MADE_TO_ORDER
    if any(h in text for h in _IN_STOCK_HINTS):
        return StockSignal.IN_STOCK
    return StockSignal.UNKNOWN


# Shop catalogues carry entries that are not stock: a placeholder a theme or an
# app created ("Item", "point1"), a delivery fee a checkout app sells as a product,
# a service. Published as products, they are the first thing a shop notices.
_PLACEHOLDER_TITLE = re.compile(r"(?:items?|points?|products?|test|untitled|sample)\s*-?\s*\d*")
_FEE_TITLE = re.compile(
    r"(?:local |express |home |free |standard )?(?:delivery|shipping)"
    r"(?: (?:fees?|charges?|costs?|services?))?"
)
#: A shop filing a listing under one of these says itself that it is not stock.
_SERVICE_CATEGORIES = {"service", "services"}


def not_a_product(
    title: str | None,
    categories: list[str] | None = None,
    service_categories: tuple[str, ...] | list[str] = (),
) -> str | None:
    """Why a catalogue entry is not a product, or None if it is one.

    Deliberately narrow — the whole title has to be the placeholder or the fee,
    and the category has to be exactly "Services" — because a false positive is
    a real product silently dropped. "Disc Brake Pad & Caliper Service Tool Kit"
    and "Automatic Delivery System for Greases" are products; "Local Delivery"
    and "3D Printing Service" filed under Services are not. A shop that files
    services under a name of its own ("Custom Printing Service") lists it in its
    source's `service_categories`, matched exactly like "Services".
    """
    services = _SERVICE_CATEGORIES | {normalize_category_name(c) for c in service_categories}
    text = normalize_category_name(title)
    if _PLACEHOLDER_TITLE.fullmatch(text):
        return "placeholder title"
    if _FEE_TITLE.fullmatch(text):
        return "delivery fee"
    if any(normalize_category_name(c) in services for c in categories or []):
        return "filed as a service"
    return None


def _first_identifier(domain: str | None, title: str | None, attributes: object) -> str | None:
    found = get_profile(domain).identifier_candidates(
        title, attributes if isinstance(attributes, dict) else None
    )
    return found[0].value if found else None


def normalize_item(raw: RawItem, domain: str | None = None) -> NormalizedListing:
    reasons: list[str] = []

    # Title: decode entities/whitespace, then route to EN or AR by script.
    title = clean_text(raw.title)
    title_en = title_ar = None
    if title:
        if _has_arabic(title):
            title_ar = title
        else:
            title_en = title

    # A missing/zero price is common on real sites (unpriced / "price on request")
    # — it's shown as unavailable, NOT treated as an extraction error.
    price = parse_price(raw.price_text)
    currency = (raw.currency or DEFAULT_CURRENCY).upper()[:3]
    # An adapter-supplied part number is remembered, so the regroup that
    # owns `part_number` (grouping.assign_identifiers) keeps it.
    attributes = (
        {**(raw.raw or {}), "adapter_part_number": raw.part_number} if raw.part_number else raw.raw
    )
    if price is not None and currency != DEFAULT_CURRENCY:
        # The directory compares prices in pounds only. A price in another
        # currency (a shop serving a euro pricelist to an address abroad) is
        # stored unpriced, never as pounds, and kept here so the run counts it
        # (`stats.foreign_prices`) and `make status` shows it.
        attributes = {
            **{k: v for k, v in (attributes or {}).items() if k != "compare_at_price"},
            FOREIGN_PRICE: {"currency": currency, "price": str(price)},
        }
        price = None

    stock = parse_stock(raw.availability_text)

    # Confidence gates the review queue. A confident title is what matters; a
    # missing price does not lower confidence.
    confidence = 1.0
    if not (title_en or title_ar):
        confidence -= 0.6
        reasons.append(ReviewReason.AMBIGUOUS_PARSE)
    if raw.category_hint is None:
        confidence -= 0.1
    confidence = max(0.0, round(confidence, 2))

    if confidence < REVIEW_THRESHOLD and ReviewReason.LOW_CONFIDENCE not in reasons:
        reasons.append(ReviewReason.LOW_CONFIDENCE)

    description = clean_description(raw.description)
    desc_is_ar = bool(description and _has_arabic(description))

    return NormalizedListing(
        source=raw.source,
        external_id=raw.external_id,
        source_url=raw.source_url,
        title_en=title_en,
        title_ar=title_ar,
        description_en=None if desc_is_ar else description,
        description_ar=description if desc_is_ar else None,
        # Prefer an adapter-provided MPN; otherwise the title's identifier, then
        # what the shop states. Only a new listing keeps this: the regroup
        # (`grouping.assign_identifiers`), which needs the whole catalogue for
        # its family guard, is what writes `part_number` from then on.
        part_number=raw.part_number or _first_identifier(domain, title, raw.raw),
        brand=raw.brand,
        price=price,
        currency=currency,
        unit=raw.unit_text,
        stock_signal=stock,
        category_slug=None,  # category mapping is a later step
        images=raw.images,
        attributes=attributes,
        confidence=confidence,
        review_reasons=reasons,
    )
