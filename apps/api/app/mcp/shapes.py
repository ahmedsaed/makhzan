"""What the MCP tools return: compact models, and the conversions from the API's shapes.

The routers return what the website renders: photos, both languages of every
title, the whole `_ShopDetails` bag per offer. An agent's context is far
smaller than a page, so these keep what a buyer's question needs and the two
links that hand the buyer on: `url`, the makhzan page, and on each offer
`shop_url`, the shop's own page for it. Links to a shop's pages are tagged as
the website tags them (`shop_link`), so the shop can count the visitors an
assistant sent; ways to reach a shop (its contact sources, maps) are not.

Field names are a public interface from the first release (renaming a tool's
field breaks the agents built on it), so add fields, never rename them.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from makhzan_schemas.condition import LABELS as CONDITION_LABELS
from makhzan_schemas.contracts import OfferRead, ProductRead
from makhzan_schemas.freshness import STALE_AFTER_DAYS, fresh_since
from pydantic import BaseModel, Field

#: The tags on every link to a shop's own pages, as apps/web/lib/shop-url.ts adds
#: them on the website (rule P4), with the medium that says an assistant sent
#: the visitor: what a shop's analytics (Google Analytics, Shopify,
#: WooCommerce) reports as "makhzan.merope.dev / ai-assistant". ChatGPT replaces
#: `utm_source` with its own ("chatgpt.com") on the links it shows, so `ref` and
#: `utm_campaign` carry our name too: those it leaves alone.
SHOP_LINK_TAGS = {
    "ref": "makhzan.merope.dev",
    "utm_source": "makhzan.merope.dev",
    "utm_medium": "ai-assistant",
    "utm_campaign": "makhzan",
}
#: The tags on every link to makhzan's own pages, so the site's analytics
#: (Umami) counts the visits assistants send: "mcp / ai-assistant", or
#: "chatgpt.com / ai-assistant" where ChatGPT replaced the source.
OWN_LINK_TAGS = "utm_source=mcp&utm_medium=ai-assistant"

#: Caps on what one offer's details carry (`get_product(include_details=true)`).
MAX_SPECS = 10
MAX_DOCUMENTS = 3
MAX_VARIANTS = 6
MAX_PRICE_BREAKS = 5
MAX_COMPATIBLE = 8
MAX_BRANCHES = 5

StockState = Literal["in_stock", "low_stock", "out_of_stock", "made_to_order", "unknown"]
#: makhzan_schemas.condition's vocabulary. A product's offers share one.
ConditionState = Literal["new", "used", "refurbished", "open_box"]
#: What search_products' `condition` takes: one condition, or "all".
ConditionFilter = Literal["new", "used", "refurbished", "open_box", "all"]


# --- product addresses, as apps/web/lib/routes.ts builds them -----------------

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_WORD = re.compile(r"[a-z0-9]+")
#: Longest slug, in characters; cut at a word (routes.ts `MAX_SLUG`).
MAX_SLUG = 60


def slugify(title: str | None) -> str:
    """routes.ts `slugify`: lowercase Latin letters and digits joined by hyphens,
    "MG90S Metal Gear Servo (180°)" → "mg90s-metal-gear-servo-180"; empty for a
    title with no Latin text. The two must agree, or every link redirects
    (tests/test_mcp_tools.py runs the web's own cases)."""
    text = unicodedata.normalize("NFKD", title or "")
    text = re.sub("[\u0300-\u036f]", "", text).lower()
    words = _WORD.findall(text)
    if not words:
        return ""
    slug = ""
    for word in words:
        joined = f"{slug}-{word}" if slug else word
        if len(joined) > MAX_SLUG:
            break
        slug = joined
    return slug or words[0][:MAX_SLUG]


def product_param(product_id: str, title: str | None) -> str:
    """routes.ts `productParam`: only a UUID id takes a slug."""
    slug = slugify(title) if len(product_id) == 36 and _UUID.fullmatch(product_id) else ""
    return f"{product_id}-{slug}" if slug else quote(product_id, safe="")


class Links:
    """Absolute makhzan URLs, built from the site's public origin."""

    def __init__(self, site_url: str) -> None:
        self.site = site_url.rstrip("/")

    def product(self, product_id: object, title: str | None = None) -> str:
        """The product page's own address, `/products/{id}-{slug}`, so a link is
        the URL the page answers 200 on, not one it redirects (as the sitemap),
        tagged (`OWN_LINK_TAGS`); the page names its untagged address canonical."""
        return f"{self.site}/products/{product_param(str(product_id), title)}?{OWN_LINK_TAGS}"

    def shop(self, slug: str) -> str:
        return f"{self.site}/shops/{quote(slug, safe='')}?{OWN_LINK_TAGS}"

    def category(self, ref: str) -> str:
        domain, _, slug = ref.partition(":")
        return (
            f"{self.site}/departments/{quote(domain, safe='')}/{quote(slug, safe='')}"
            f"?{OWN_LINK_TAGS}"
        )

    def department(self, domain: str) -> str:
        return f"{self.site}/departments/{quote(domain, safe='')}?{OWN_LINK_TAGS}"


# --- shared pieces ----------------------------------------------------------------------------


class CategoryRef(BaseModel):
    ref: str = Field(description="domain:slug, the value search_products' `category` takes")
    name: str | None = None


class Filters(BaseModel):
    """The stock and freshness filters a call applied, defaults included."""

    in_stock: bool
    fresh: bool


class SearchFilters(Filters):
    """A search's filters: stock, freshness and the condition shown."""

    condition: ConditionFilter = Field(
        "new", description="new unless asked; a product's offers share one condition"
    )


def parse_time(value: Any) -> datetime | None:
    """A check time, from the index's epoch seconds or the API's datetime."""
    if value is None:
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, UTC)
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def is_fresh(checked: datetime | None, now: datetime | None = None) -> bool:
    """Checked within STALE_AFTER_DAYS (the site's C2b line, `fresh_since`)."""
    return checked is not None and checked.timestamp() > fresh_since(now)


def price_note(
    *,
    price_on_request: str | bool | None,
    min_quantity: int | None,
    price_each: bool = False,
) -> str | None:
    """The words that must travel with a price so it is not misquoted."""
    if price_on_request == "all" or price_on_request is True:
        return "price on request"
    if min_quantity:
        return f"each, minimum order {min_quantity}"
    if price_each:
        return "each; some shops have a minimum order"
    return None


# --- search_products --------------------------------------------------------------------------


class SearchHit(BaseModel):
    id: str
    title: str | None = None
    title_ar: str | None = Field(None, description="The Arabic title, when it differs")
    part_number: str | None = None
    brand: str | None = None
    category: CategoryRef | None = None
    price_min: float | None = Field(None, description="Lowest price of one, EGP")
    price_max: float | None = None
    currency: str = "EGP"
    price_note: str | None = None
    cheapest_shop: str | None = None
    shops: int = Field(0, description="How many shops sell it")
    in_stock: bool | None = None
    condition: ConditionState = Field(
        "new", description="new, used, refurbished or open_box; never mixed in one product"
    )
    last_verified_at: datetime | None = Field(
        None, description="When a shop's offer was last checked"
    )
    url: str = Field(description="The makhzan product page")


class SearchResult(BaseModel):
    query: str
    identifier_query: bool = Field(
        description="True when the query looked like a part number, which ranks part numbers first"
    )
    filters: SearchFilters
    total: int | None = None
    offset: int
    limit: int
    next_offset: int | None = None
    results: list[SearchHit]
    note: str | None = None


def search_hit(hit: dict, links: Links) -> SearchHit:
    title_en, title_ar = hit.get("title_en"), hit.get("title_ar")
    ref = hit.get("category_ref")
    shop = hit.get("min_price_shop") or {}
    return SearchHit(
        id=str(hit["id"]),
        title=title_en or title_ar,
        title_ar=title_ar if title_en and title_ar and title_ar != title_en else None,
        part_number=hit.get("part_number"),
        brand=hit.get("brand"),
        category=CategoryRef(ref=ref, name=hit.get("category_name")) if ref else None,
        price_min=hit.get("min_price"),
        price_max=hit.get("max_price"),
        currency=hit.get("currency") or "EGP",
        price_note=price_note(
            price_on_request=hit.get("price_on_request"),
            min_quantity=hit.get("min_price_quantity"),
            price_each=bool(hit.get("price_each")),
        ),
        cheapest_shop=shop.get("name") if isinstance(shop, dict) else None,
        shops=hit.get("supplier_count") or 0,
        in_stock=hit.get("in_stock"),
        condition=hit.get("condition") or "new",
        last_verified_at=parse_time(hit.get("last_verified_at")),
        url=links.product(
            hit["id"], hit.get("title_en") or hit.get("title_ar") or hit.get("part_number")
        ),
    )


# --- get_product ------------------------------------------------------------------------------


class OfferShop(BaseModel):
    slug: str
    name: str
    area: str | None = None
    governorate: str | None = None
    url: str = Field(description="The shop's makhzan page (contact details: get_shop)")


class Variant(BaseModel):
    title: str
    price: float | None = None
    in_stock: bool | None = None


class PriceBreak(BaseModel):
    min_quantity: int
    price: float


class Document(BaseModel):
    url: str
    label: str | None = None


class OfferDetails(BaseModel):
    specs: dict[str, str] = Field(default_factory=dict)
    documents: list[Document] = Field(default_factory=list)
    variants: list[Variant] = Field(default_factory=list)
    price_breaks: list[PriceBreak] = Field(default_factory=list)
    min_quantity: int | None = None
    multiple_of: int | None = None
    stock_quantity: int | None = None
    compatible_with: list[str] = Field(default_factory=list)
    mfr_part_number: str | None = None
    ships_from_abroad: bool | None = None
    truncated: bool = Field(False, description="True when lists above were cut short")


class Offer(BaseModel):
    shop: OfferShop
    title: str | None = None
    price: float | None = Field(None, description="The shop's listed price, EGP")
    currency: str = "EGP"
    price_note: str | None = None
    stock: StockState
    condition: ConditionState = "new"
    last_verified_at: datetime
    stale: bool = Field(description=f"Last checked over {STALE_AFTER_DAYS} days ago")
    shop_url: str | None = Field(None, description="The product on the shop's own site")
    matched_by: Literal["rules", "ai"] = "rules"
    source: Literal["makhzan"] = "makhzan"
    details: OfferDetails | None = None


class HiddenOffers(BaseModel):
    out_of_stock: int = 0
    stale: int = 0


class Product(BaseModel):
    id: str
    moved_from: str | None = Field(
        None, description="The id asked for, when it was merged into this product"
    )
    title: str | None = None
    title_ar: str | None = None
    part_number: str | None = None
    brand: str | None = None
    category: CategoryRef | None = None
    status: Literal["listed", "delisted"]
    price_min: float | None = None
    price_max: float | None = None
    currency: str = "EGP"
    price_note: str | None = None
    cheapest_shop: str | None = None
    shops: int = 0
    in_stock: bool | None = None
    condition: ConditionState = Field(
        "new", description="new, used, refurbished or open_box: every offer's"
    )
    last_verified_at: datetime | None = None
    url: str
    filters: Filters
    offer_count: int = Field(description="Every active offer, shown or not")
    offers: list[Offer]
    hidden_offers: HiddenOffers
    note: str | None = None


def _details(offer: OfferRead) -> OfferDetails:
    specs = dict(list(offer.specs.items())[:MAX_SPECS])
    truncated = (
        len(offer.specs) > MAX_SPECS
        or len(offer.documents) > MAX_DOCUMENTS
        or len(offer.variants) > MAX_VARIANTS
        or len(offer.price_breaks) > MAX_PRICE_BREAKS
        or len(offer.compatible_with) > MAX_COMPATIBLE
    )
    return OfferDetails(
        specs=specs,
        documents=[Document(url=d.url, label=d.label) for d in offer.documents[:MAX_DOCUMENTS]],
        variants=[
            Variant(title=v.title, price=v.price, in_stock=v.in_stock)
            for v in offer.variants[:MAX_VARIANTS]
        ],
        price_breaks=[
            PriceBreak(min_quantity=b.min_quantity, price=b.price)
            for b in offer.price_breaks[:MAX_PRICE_BREAKS]
        ],
        min_quantity=offer.min_quantity,
        multiple_of=offer.multiple_of,
        stock_quantity=offer.stock_quantity,
        compatible_with=offer.compatible_with[:MAX_COMPATIBLE],
        mfr_part_number=offer.mfr_part_number,
        ships_from_abroad=offer.ships_from_abroad,
        truncated=truncated,
    )


def offer(read: OfferRead, links: Links, *, details: bool, now: datetime | None = None) -> Offer:
    seller = read.supplier
    return Offer(
        shop=OfferShop(
            slug=seller.slug,
            name=seller.name,
            area=seller.area,
            governorate=seller.governorate,
            url=links.shop(seller.slug),
        ),
        title=read.title_en or read.title_ar,
        price=read.price,
        currency=read.currency,
        price_note=price_note(
            price_on_request=read.price_on_request,
            min_quantity=max(read.min_quantity or 0, read.multiple_of or 0) or None,
        ),
        stock=read.stock_signal.value,
        condition=read.condition.value,
        last_verified_at=read.last_verified_at,
        stale=not is_fresh(read.last_verified_at, now),
        shop_url=shop_link(read.source_url),
        matched_by=read.matched_by,
        details=_details(read) if details else None,
    )


def split_offers(
    offers: list[OfferRead], now: datetime | None = None
) -> tuple[list[OfferRead], list[OfferRead], list[OfferRead]]:
    """The product page's three lists (apps/web/lib/product.ts `splitOffers`).

    Listed, out of stock, stale: a stale offer is folded whatever its stock,
    unless every offer is stale; the out-of-stock fold holds the recently
    checked offers that say they are gone, unless that is all of them. A fold
    is never the whole list. The API's order (cheapest price of one first) is
    kept within each.
    """
    fresh = [o for o in offers if is_fresh(o.last_verified_at, now)]
    if not fresh:
        fresh, stale = offers, []
    else:
        stale = [o for o in offers if not is_fresh(o.last_verified_at, now)]
    gone = [o for o in fresh if o.stock_signal.value == "out_of_stock"]
    if len(gone) == len(fresh):
        return fresh, [], stale
    return [o for o in fresh if o.stock_signal.value != "out_of_stock"], gone, stale


def product(
    read: ProductRead,
    links: Links,
    *,
    max_offers: int,
    include_out_of_stock: bool,
    include_stale: bool,
    include_details: bool,
    moved_from: str | None = None,
    now: datetime | None = None,
) -> Product:
    listed, gone, stale = split_offers(read.offers, now)
    shown_ids = {o.id for o in listed}
    if include_out_of_stock:
        shown_ids |= {o.id for o in gone}
    if include_stale:
        shown_ids |= {o.id for o in stale}
    shown = [o for o in read.offers if o.id in shown_ids]
    hidden = HiddenOffers(
        out_of_stock=0 if include_out_of_stock else len(gone),
        stale=0 if include_stale else len(stale),
    )
    notes = []
    if len(shown) > max_offers:
        notes.append(f"{len(shown) - max_offers} more offers; raise max_offers to see them.")
    if hidden.out_of_stock or hidden.stale:
        notes.append(
            "Some offers are hidden as the website hides them by default: "
            "pass include_out_of_stock=true or include_stale=true to see them."
        )
    if read.status == "delisted":
        notes.append("No shop lists this product any more; prices are the last seen.")
    if read.condition != "new":
        label = CONDITION_LABELS[read.condition][0].lower()
        notes.append(f"Sold {label}, not new: say so when quoting its price.")
    title_en, title_ar = read.title_en, read.title_ar
    category = read.category
    return Product(
        id=str(read.id),
        moved_from=moved_from,
        title=title_en or title_ar,
        title_ar=title_ar if title_en and title_ar and title_ar != title_en else None,
        part_number=read.part_number,
        brand=read.brand,
        category=(
            CategoryRef(ref=f"{category.domain}:{category.slug}", name=category.name_en)
            if category
            else None
        ),
        status=read.status,
        price_min=read.min_price,
        price_max=read.max_price,
        currency=read.currency,
        price_note=price_note(
            price_on_request=read.price_on_request,
            min_quantity=read.min_price_quantity,
            price_each=read.price_each,
        ),
        cheapest_shop=read.min_price_shop.name if read.min_price_shop else None,
        shops=read.supplier_count,
        in_stock=read.in_stock,
        condition=read.condition.value,
        last_verified_at=read.last_verified_at,
        url=links.product(read.id, read.title_en or read.title_ar or read.part_number),
        filters=Filters(in_stock=not include_out_of_stock, fresh=not include_stale),
        offer_count=len(read.offers),
        offers=[offer(o, links, details=include_details, now=now) for o in shown[:max_offers]],
        hidden_offers=hidden,
        note=" ".join(notes) or None,
    )


# --- list_categories --------------------------------------------------------------------------


class CategoryRow(BaseModel):
    ref: str
    name: str
    parent: str | None = None
    count: int = Field(description="Listed products in it and beneath it")


class Department(BaseModel):
    slug: str = Field(description="search_products' `department` value")
    name: str
    count: int = Field(description="Listed products in its categories")
    url: str


class CategoryList(BaseModel):
    department: str | None = None
    departments: list[Department]
    categories: list[CategoryRow]
    note: str | None = None


# --- list_shops / get_shop --------------------------------------------------------------------


class DepartmentCount(BaseModel):
    department: str
    count: int


class ShopRow(BaseModel):
    slug: str
    name: str
    name_ar: str | None = None
    website_url: str | None = None
    listing_count: int
    in_stock_count: int
    last_verified_at: datetime | None = None
    stale: bool
    departments: list[DepartmentCount]
    url: str


class ShopList(BaseModel):
    shops: list[ShopRow]


class Branch(BaseModel):
    name: str | None = None
    address: str | None = None
    area: str | None = None
    governorate: str | None = None
    phones: list[str] = Field(default_factory=list)
    maps_url: str | None = None


class ContactSource(BaseModel):
    origin: Literal["listed", "read"] = Field(
        description="listed: copied by makhzan from the page named; read: read by the crawler"
    )
    url: str | None = None
    checked_on: str | None = None
    fields: list[str] = Field(default_factory=list)


class Contact(BaseModel):
    phones: list[str] = Field(default_factory=list)
    whatsapp: str | None = None
    email: str | None = None
    address: str | None = None
    area: str | None = None
    governorate: str | None = None
    maps_url: str | None = None
    opening_hours: list[str] = Field(default_factory=list)
    branches: list[Branch] = Field(default_factory=list)
    sources: list[ContactSource] = Field(
        default_factory=list, description="Where each field was published, and when it was read"
    )


class ShopCategory(BaseModel):
    ref: str
    name: str
    count: int = Field(description="This shop's active listings in it")


class Shop(ShopRow):
    area: str | None = None
    governorate: str | None = None
    contact: Contact | None = None
    top_categories: list[ShopCategory]


def shop_link(url: str | None) -> str | None:
    """A shop's URL with our tags, its own parameters and fragment kept; a value
    that is not an absolute http(s) URL is returned as it was (a link without
    the tags beats none)."""
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return url
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in SHOP_LINK_TAGS
    ]
    query += list(SHOP_LINK_TAGS.items())
    return urlunsplit(parts._replace(query=urlencode(query)))


def shop_row(row: dict, links: Links, now: datetime | None = None) -> ShopRow:
    checked = parse_time(row.get("last_verified_at"))
    return ShopRow(
        slug=row["slug"],
        name=row["name"],
        name_ar=row.get("name_ar"),
        website_url=shop_link(row.get("website_url")),
        listing_count=row.get("listing_count", 0),
        in_stock_count=row.get("in_stock_count", 0),
        last_verified_at=checked,
        stale=not is_fresh(checked, now),
        departments=[
            DepartmentCount(department=d["domain"], count=d["count"])
            for d in row.get("domains", [])
        ],
        url=links.shop(row["slug"]),
    )


def shop(row: dict, links: Links, now: datetime | None = None) -> Shop:
    contact = row.get("contact")
    if contact:
        contact = Contact.model_validate(
            {
                **contact,
                "branches": contact.get("branches", [])[:MAX_BRANCHES],
            }
        )
    return Shop(
        **shop_row(row, links, now).model_dump(),
        area=row.get("area"),
        governorate=row.get("governorate"),
        contact=contact or None,
        top_categories=[
            ShopCategory(ref=c["ref"], name=c["name_en"], count=c["count"])
            for c in row.get("top_categories", [])
        ],
    )
