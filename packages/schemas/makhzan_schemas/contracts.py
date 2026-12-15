"""Pydantic contracts.

Two families:
  - Ingestion DTOs (RawItem -> NormalizedListing): the pipeline's internal
    hand-off shape, produced by source adapters and consumed by the upsert step.
  - API read models: what the FastAPI backend returns to the frontend.

Keeping these here (next to the ORM) is what lets the writer (ingestion) and
the reader (api) share one definition of truth.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    computed_field,
    field_validator,
    model_validator,
)

from makhzan_schemas.condition import Condition
from makhzan_schemas.contact import (
    ShopReach,
    https_url,
    resolve_contact,
    shop_reach,
)
from makhzan_schemas.enums import (
    DEFAULT_CURRENCY,
    ListingStatus,
    StockSignal,
)
from makhzan_schemas.matching import MatchedBy
from makhzan_schemas.search import category_ref, price_on_request

# --------------------------------------------------------------------------- #
# Ingestion DTOs
# --------------------------------------------------------------------------- #


class RawItem(BaseModel):
    """Loosely-typed output of a source adapter's fetch/parse step.

    Adapters do source-specific extraction and emit these; normalization is a
    shared step so cleaning/confidence rules stay consistent across all sources.
    Everything the adapter couldn't map cleanly goes into `raw`.
    """

    source: str  # adapter id, e.g. "shop-a"
    external_id: str | None = None  # supplier's own SKU/id for the item
    source_url: str | None = None

    title: str | None = None  # as-seen, language unknown
    description: str | None = None
    part_number: str | None = None
    brand: str | None = None

    price_text: str | None = None  # unparsed, e.g. "٣٥٠ ج.م" or "350 EGP"
    currency: str | None = None
    availability_text: str | None = None  # unparsed stock hint
    unit_text: str | None = None
    category_hint: str | None = None  # supplier's own category label

    images: list[str] = Field(default_factory=list)
    raw: dict = Field(default_factory=dict)  # everything else, kept for review


class NormalizedListing(BaseModel):
    """Cleaned, structured result of normalization — ready to upsert.

    Carries `confidence` and optional `review_reasons`; the pipeline decides
    whether it goes live or into the review queue.
    """

    source: str
    external_id: str | None = None
    source_url: str | None = None

    title_en: str | None = None
    title_ar: str | None = None
    description_en: str | None = None
    description_ar: str | None = None
    part_number: str | None = None
    brand: str | None = None

    price: Decimal | None = None
    currency: str = DEFAULT_CURRENCY
    unit: str | None = None
    stock_signal: StockSignal = StockSignal.UNKNOWN

    category_slug: str | None = None  # resolved to a Category at upsert
    images: list[str] = Field(default_factory=list)
    attributes: dict = Field(default_factory=dict)

    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    review_reasons: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# API read models
# --------------------------------------------------------------------------- #


#: A web link a page may show: https only, no whitespace, a sane length.
_https = https_url


class SupplierRead(BaseModel):
    """A shop as an offer or a listing carries it.

    `area`, `governorate` and `contact` are resolved (makhzan_schemas.contact):
    what a person listed from the shop's own pages, with what the crawler read
    filling the gaps. `contact` is the compact form, the first phone, WhatsApp
    and email, so a product page can offer "Contact the shop" without the full
    block of addresses and hours, which is the shop page's.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    name_ar: str | None = None
    area: str | None = None
    governorate: str | None = None
    website_url: str | None = None
    contact: ShopReach | None = None

    @model_validator(mode="before")
    @classmethod
    def _from_supplier(cls, data: object) -> object:
        if isinstance(data, dict):
            return data
        resolved = resolve_contact(data)
        return {
            "id": getattr(data, "id", None),
            "slug": getattr(data, "slug", None),
            "name": getattr(data, "name", None),
            "name_ar": getattr(data, "name_ar", None),
            "area": resolved.area if resolved else None,
            "governorate": resolved.governorate if resolved else None,
            "website_url": getattr(data, "website_url", None),
            "contact": shop_reach(resolved),
        }


class CategoryRead(BaseModel):
    """A category as embedded in a listing or product payload.

    Carries `domain` and the derived `ref` because a bare slug does not identify
    a category: slugs are unique per domain, so "measurement" names both an
    electronics leaf and a tools one. A consumer that builds a browse link from
    `slug` alone silently filters across every vertical that uses that slug.
    """

    model_config = ConfigDict(from_attributes=True)

    domain: str
    slug: str
    name_en: str
    name_ar: str | None = None

    @computed_field
    @property
    def ref(self) -> str:
        """Canonical `domain:slug` identity — what browse links and filters use."""
        # Single definition, shared with the search documents and /categories:
        # two spellings of a ref is how one of them ends up subtly different.
        # `slug` is required here, so this never falls through to None.
        return category_ref(self.domain, self.slug) or self.slug


class DocumentRead(BaseModel):
    """A file the shop links from its listing — a datasheet or a manual."""

    url: str
    label: str | None = None


# What a listing's `attributes` may show the public, and nothing else. The bag
# also holds the shop's crossed-out "before" price (no discounts are shown: some
# are standing markups) and internal keys (SKUs, platform ids), so it is never
# passed through wholesale.
_MAX_SPECS = 40
_MAX_DOCUMENTS = 10
#: Also the width of `products.min_price_option`, which holds an option title.
_MAX_TEXT = 200


def _short_text(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    text = str(value).strip()
    return text if text and len(text) <= _MAX_TEXT else None


def public_specs(attributes: object) -> dict[str, str]:
    """The shop's own name → value spec rows, from a listing's attributes."""
    specs = attributes.get("specs") if isinstance(attributes, dict) else None
    if not isinstance(specs, dict):
        return {}
    out: dict[str, str] = {}
    for raw_name, raw_value in specs.items():
        name, value = _short_text(raw_name), _short_text(raw_value)
        if name and value and len(out) < _MAX_SPECS:
            out[name] = value
    return out


def public_documents(attributes: object) -> list[DocumentRead]:
    """Datasheet links from a listing's attributes: bare URLs or {url, label}."""
    docs = attributes.get("documents") if isinstance(attributes, dict) else None
    if not isinstance(docs, list):
        return []
    out: list[DocumentRead] = []
    seen: set[str] = set()
    for doc in docs:
        url, label = doc, None
        if isinstance(doc, dict):
            url, label = doc.get("url"), _short_text(doc.get("label"))
        url = url.strip() if isinstance(url, str) else ""
        # Only web links: anything else (javascript:, data:) is not a shop's file.
        if not url.lower().startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        out.append(DocumentRead(url=url, label=label))
        if len(out) >= _MAX_DOCUMENTS:
            break
    return out


_MAX_VARIANTS = 50
_MAX_PRICE_BREAKS = 10
_MAX_COMPATIBLE = 20
_MAX_VIDEOS = 10


class VariantRead(BaseModel):
    """One option of a listing ("1 kg / Black"), with its own price and stock."""

    title: str
    price: float | None = None
    in_stock: bool | None = None
    stock_quantity: int | None = None
    sku: str | None = None


class PriceBreakRead(BaseModel):
    """Buy at least `min_quantity` and pay `price` each."""

    min_quantity: int
    price: float


class VideoRead(BaseModel):
    """A video the shop links from its listing."""

    url: str
    label: str | None = None


def _attribute(attributes: object, key: str) -> object:
    return attributes.get(key) if isinstance(attributes, dict) else None


def _number(value: object) -> float | None:
    """A non-negative, finite number, from a number or a numeric string."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if value >= 0 else None


def _whole(value: object) -> int | None:
    """A non-negative whole number, from an int, an integral float or a digit string."""
    number = _number(value)
    return int(number) if number is not None and number == int(number) else None


def _variant(value: object) -> VariantRead | None:
    if not isinstance(value, dict):
        return None
    title = _short_text(value.get("title"))
    if not title:
        return None
    in_stock = value.get("in_stock")
    return VariantRead(
        title=title,
        price=_number(value.get("price")) or None,
        in_stock=in_stock if isinstance(in_stock, bool) else None,
        stock_quantity=_whole(value.get("stock_quantity")),
        sku=_short_text(value.get("sku")),
    )


def _price_break(value: object) -> PriceBreakRead | None:
    if not isinstance(value, dict):
        return None
    quantity, price = _whole(value.get("min_quantity")), _number(value.get("price"))
    if quantity is None or quantity < 2 or not price:
        return None
    return PriceBreakRead(min_quantity=quantity, price=price)


def _video(value: object) -> VideoRead | None:
    if not isinstance(value, dict):
        return None
    url = _https(value.get("url"))
    return VideoRead(url=url, label=_short_text(value.get("label"))) if url else None


def _items(attributes: object, key: str, read, cap: int) -> list:
    values = _attribute(attributes, key)
    if not isinstance(values, list):
        return []
    return [item for item in (read(v) for v in values) if item is not None][:cap]


def variants_of(attributes: object) -> list[VariantRead]:
    """A listing's options, as `_ShopDetails.variants` reads them."""
    return _items(attributes, "variants", _variant, _MAX_VARIANTS)


def variants_checked_at_of(attributes: object) -> datetime | None:
    """When the options were read, as `_ShopDetails.variants_checked_at` reads it.

    None without options, or when the source reads them with the listing
    itself and stamps nothing (they are then as fresh as the listing)."""
    if not variants_of(attributes):
        return None
    stamp = _attribute(attributes, "variants_checked_at")
    if not isinstance(stamp, str):
        return None
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return when if when.tzinfo is not None else None


def _quantity_of(attributes: object, key: str) -> int | None:
    number = _whole(_attribute(attributes, key))
    return number if number is not None and number > 1 else None


def min_quantity_of(attributes: object) -> int | None:
    """The shop's minimum order, as `_ShopDetails.min_quantity` reads it (None: sold singly)."""
    return _quantity_of(attributes, "min_quantity")


def min_order_of(attributes: object) -> int | None:
    """The fewest a buyer can actually order: the minimum, or the step when it is
    larger (sold only in tens means at least ten). None: sold singly."""
    rules = [q for q in (min_quantity_of(attributes), _quantity_of(attributes, "multiple_of")) if q]
    return max(rules) if rules else None


def is_price_on_request(price: object, attributes: object) -> bool:
    """The shop sells it and publishes no price. A price, when there is one, wins."""
    return price is None and _attribute(attributes, "price_on_request") is True


class _ShopDetails(BaseModel):
    """What the shop published beyond title and price, read from the listing's attributes.

    Every field validates from the ORM's `attributes` column and keeps only the
    whitelisted, well-formed part of it — links https only, numbers numeric,
    lists capped — then serialises under its own name. The shop's breadcrumb
    (`shop_category_path`) and its private codes stay internal.
    """

    specs: dict[str, str] = Field(default_factory=dict, validation_alias="attributes")
    documents: list[DocumentRead] = Field(default_factory=list, validation_alias="attributes")
    #: The unit of sale: the shop sells at least this many...
    min_quantity: int | None = Field(default=None, validation_alias="attributes")
    #: ...and only in multiples of this. `price` stays the price of one.
    multiple_of: int | None = Field(default=None, validation_alias="attributes")
    #: The shop sells it but publishes no price: ask the shop. `price` is null.
    price_on_request: bool = Field(default=False, validation_alias="attributes")
    #: A stock count the shop itself shows the public.
    stock_quantity: int | None = Field(default=None, validation_alias="attributes")
    variants: list[VariantRead] = Field(default_factory=list, validation_alias="attributes")
    #: When `variants` were read from the shop. They are refreshed once a cycle,
    #: so can be weeks older than `last_verified_at`, which dates the price.
    variants_checked_at: datetime | None = Field(default=None, validation_alias="attributes")
    price_breaks: list[PriceBreakRead] = Field(default_factory=list, validation_alias="attributes")
    #: What the part fits, as the shop states it. Display only.
    compatible_with: list[str] = Field(default_factory=list, validation_alias="attributes")
    ships_from_abroad: bool | None = Field(default=None, validation_alias="attributes")
    #: A manufacturer part number the shop states explicitly.
    mfr_part_number: str | None = Field(default=None, validation_alias="attributes")
    videos: list[VideoRead] = Field(default_factory=list, validation_alias="attributes")

    @field_validator("specs", mode="before")
    @classmethod
    def _specs(cls, value: object) -> dict[str, str]:
        return public_specs(value)

    @field_validator("documents", mode="before")
    @classmethod
    def _documents(cls, value: object) -> list[DocumentRead]:
        return public_documents(value)

    @field_validator("min_quantity", "multiple_of", mode="before")
    @classmethod
    def _quantity_rule(cls, value: object, info: ValidationInfo) -> int | None:
        return _quantity_of(value, info.field_name)

    @field_validator("stock_quantity", mode="before")
    @classmethod
    def _stock_quantity(cls, value: object) -> int | None:
        return _whole(_attribute(value, "stock_quantity"))

    @field_validator("price_on_request", mode="before")
    @classmethod
    def _price_on_request(cls, value: object) -> bool:
        return _attribute(value, "price_on_request") is True

    @field_validator("ships_from_abroad", mode="before")
    @classmethod
    def _ships_from_abroad(cls, value: object) -> bool | None:
        flag = _attribute(value, "ships_from_abroad")
        return flag if isinstance(flag, bool) else None

    @field_validator("mfr_part_number", mode="before")
    @classmethod
    def _mfr_part_number(cls, value: object) -> str | None:
        text = _short_text(_attribute(value, "mfr_part_number"))
        return text if text and len(text) <= 60 else None

    @field_validator("variants", mode="before")
    @classmethod
    def _variants(cls, value: object) -> list[VariantRead]:
        return _items(value, "variants", _variant, _MAX_VARIANTS)

    @field_validator("variants_checked_at", mode="before")
    @classmethod
    def _variants_checked_at(cls, value: object) -> datetime | None:
        # Only beside variants: on its own it dates nothing.
        return variants_checked_at_of(value)

    @field_validator("price_breaks", mode="before")
    @classmethod
    def _price_breaks(cls, value: object) -> list[PriceBreakRead]:
        breaks = _items(value, "price_breaks", _price_break, _MAX_PRICE_BREAKS)
        return sorted(breaks, key=lambda b: b.min_quantity)

    @field_validator("compatible_with", mode="before")
    @classmethod
    def _compatible_with(cls, value: object) -> list[str]:
        return _items(value, "compatible_with", _short_text, _MAX_COMPATIBLE)

    @field_validator("videos", mode="before")
    @classmethod
    def _videos(cls, value: object) -> list[VideoRead]:
        return _items(value, "videos", _video, _MAX_VIDEOS)

    @model_validator(mode="after")
    def _priced_is_not_on_request(self):
        # A price is the answer to "on request": a stale flag must not hide it.
        if getattr(self, "price", None) is not None:
            self.price_on_request = False
        return self


#: The detail fields too heavy for a list row (a shop page of 24 listings).
#: List endpoints exclude them; the product and listing pages show them.
HEAVY_DETAILS = frozenset(
    {
        "specs",
        "documents",
        "variants",
        "variants_checked_at",
        "price_breaks",
        "compatible_with",
        "videos",
    }
)


class ListingRead(_ShopDetails):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    #: The canonical product this listing is an offer of. Without it a listing
    #: page is a dead end — it can send a buyer to this one supplier but not back
    #: up to the comparison, which is the only thing makhzan does that the
    #: supplier's own site cannot.
    product_id: uuid.UUID | None = None
    title_en: str | None = None
    title_ar: str | None = None
    description_en: str | None = None
    description_ar: str | None = None
    part_number: str | None = None
    brand: str | None = None
    price: float | None = None
    currency: str
    unit: str | None = None
    stock_signal: StockSignal
    #: New, used, refurbished or open box (makhzan_schemas.condition).
    condition: Condition = Condition.NEW
    status: ListingStatus
    images: list[str] = Field(default_factory=list)
    source_url: str | None = None
    last_verified_at: datetime
    supplier: SupplierRead | None = None
    category: CategoryRead | None = None


class OfferRead(_ShopDetails):
    """One supplier's offer of a product — a listing, on the product page."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title_en: str | None = None
    title_ar: str | None = None
    price: float | None = None
    currency: str
    stock_signal: StockSignal
    #: The product's condition: a product's offers share one (grouping).
    condition: Condition = Condition.NEW
    source_url: str | None = None
    images: list[str] = Field(default_factory=list)
    last_verified_at: datetime
    supplier: SupplierRead | None = None
    brand: str | None = None
    #: How it came to be an offer of this product: by the grouping rules, or
    #: by AI matching (`makhzan_schemas.matching`; "rules" for every offer
    #: until AI matching exists). The page badges the "ai" ones.
    matched_by: MatchedBy = "rules"


class PhotoShop(BaseModel):
    """A shop as a product names it: whose photo it is (the badge on it), whose
    offer sets the lowest price."""

    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str


class ProductSummary(BaseModel):
    """A product without its offers — the shape a result row or rail needs.

    Every list surface shows the same six things: what it is, what the cheapest
    offer costs, how many suppliers have it, whether any of them has stock, and
    how recently that was checked. Fetching the offers to render a row would
    mean a join per result.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    part_number: str | None = None
    title_en: str | None = None
    title_ar: str | None = None
    brand: str | None = None
    image: str | None = None
    #: Whose photo `image` is (`Product.image_supplier`), for the badge on it.
    #: Null without a photo, or before the product's first rebuild that
    #: recorded it.
    image_shop: PhotoShop | None = Field(
        default=None, validation_alias=AliasChoices("image_shop", "image_supplier")
    )
    supplier_count: int
    offer_count: int
    #: The range of the offers' prices of one (makhzan_schemas.pricing). Each
    #: offer counts its cheapest in-stock option, else its listing price.
    #: Counted: the fresh offers (every offer only when none is fresh), and of
    #: those the in-stock ones, else the ones not known to be gone, else all,
    #: as the web's summarizeOffers. Offers on request never enter it. Null
    #: when no counted offer has a price: see `price_on_request`.
    min_price: float | None = None
    max_price: float | None = None
    #: The offer whose price of one is `min_price` (an id in `offers` on the
    #: product page), and its shop.
    min_price_offer_id: uuid.UUID | None = Field(
        default=None, validation_alias=AliasChoices("min_price_offer_id", "min_price_listing_id")
    )
    min_price_shop: PhotoShop | None = Field(
        default=None, validation_alias=AliasChoices("min_price_shop", "min_price_supplier")
    )
    #: The option of that offer that sets `min_price`, when its price is not
    #: the listing's own ("Lowest is the “Without headers” option").
    min_price_option: str | None = None
    #: That offer's minimum order, or its step when larger (sold only in tens:
    #: 10). `min_price` is then "each", and the least
    #: a buyer can spend there is `min_price` x this. Null: sold singly.
    min_price_quantity: int | None = None
    #: Some offer in the range has a minimum order: the range reads "each".
    price_each: bool = False
    #: Offers on request among the counted ones (see `min_price`).
    on_request_count: int = 0
    currency: str
    in_stock: bool
    #: New, used, refurbished or open box: every offer's, since listings of
    #: different conditions are never one product (makhzan_schemas.condition).
    condition: Condition = Condition.NEW
    last_verified_at: datetime | None = None
    category: CategoryRead | None = None

    @computed_field
    @property
    def price_on_request(self) -> Literal["all", "some"] | None:
        """ "all": no offer counted has a price, and some are on request, so the
        product reads "Price on request". "some": priced, plus offers on
        request ("· 1 more on request"). Null: none on request; with no
        `min_price` either, no price is listed at all."""
        return price_on_request(self.min_price, self.on_request_count)


class ProductRead(ProductSummary):
    """A canonical product with its offers, for the product page.

    `offers` are the active ones only. A product whose offers have all gone is
    still served, as `status = "delisted"` with no offers: its id is permanent
    (docs/decisions/0004-stable-product-ids.md), and its page says it is no
    longer listed. `min_price`/`max_price` are then the last range seen,
    `last_verified_at` when it was last read, and `delisted_at` when the last
    offer went.
    """

    status: Literal["listed", "delisted"] = "listed"
    delisted_at: datetime | None = None
    offers: list[OfferRead] = Field(default_factory=list)
    #: How many of `offers` AI matching put here (`matched_by == "ai"`), for
    #: the page's "2 of 5 offers were matched automatically by AI" note.
    ai_matched_count: int = 0
    #: The offer whose listing the product's title, brand and category come
    #: from (`grouping.representative`, chosen by the regroup): what the page's
    #: shop view picks on a plain load, so its h1 and <title> name the same
    #: listing. An id in `offers`; null only with no offers.
    representative_offer_id: uuid.UUID | None = None


class PricePoint(BaseModel):
    """A listing's price and stock from `observed_at` until the next point.

    A point is a change, not a check: a listing rechecked daily at one price has
    one point, so a chart steps from each point to the next, and the last holds
    until now.
    """

    model_config = ConfigDict(from_attributes=True)

    observed_at: datetime
    #: None is "price on request".
    price: float | None = None
    currency: str
    stock_signal: StockSignal
    #: False while the listing was archived, as well as while it was out of stock.
    in_stock: bool
    #: False from when the listing was archived (the shop stopped listing it)
    #: until it was seen again. Its price and stock signal are then only the
    #: last ones read, not an offer.
    available: bool = True


class ListingHistory(BaseModel):
    """One offer's change points over a window, oldest first.

    The first point may predate `since`: it is the value already in force when
    the window opened, so "lowest in 90 days" counts a price that never changed.
    `truncated` means older points in the window were dropped to the cap.
    """

    listing_id: uuid.UUID
    since: datetime
    points: list[PricePoint] = Field(default_factory=list)
    truncated: bool = False


class ProductHistory(BaseModel):
    """Every offer's history for a product page, keyed to the offers by listing id."""

    product_id: uuid.UUID
    since: datetime
    offers: list[ListingHistory] = Field(default_factory=list)
