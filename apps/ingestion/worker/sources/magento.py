"""Magento 2 shops, read through their storefront GraphQL API.

Magento 2 serves its storefront's catalogue at `POST /graphql`, the API its
own PWA front ends use. The request is a POST with a JSON body; it goes through
`worker.http._request` like any page, so it waits its turn at the host's pace
gate (`take_turn`), is checked against robots.txt on its full URL, follows
redirects hop by hop and is logged for `stats.pacing`: the shop cannot tell it
from a page. Reusable across Magento 2 shops: nothing here is one theme's.

**Partitions.** The configured category ids (the crosswalk's `partitions`,
else its keys), each paged through
`products(filter: {category_id: {eq: "<id>"}})` in the category's own order.
Magento's `page_info.total_pages` says which page is the last, so a partition
ends there without asking for the page after it. A category id is the shop's
own key, so the crosswalk is keyed by id, as OpenCart's id paths are; the same
request asks for the category's name and breadcrumb (`categoryList`), kept on
the listing as `shop_category_path`, and a configured id the shop no longer
has is reported (`missing_categories`) rather than read as an empty category.
A parent category repeats its children's products, so configure parents and
children together only where the parent holds products no child does, and let
the crosswalk's `prefer` rank the children (no shop tree is read:
`category_parent` is None).

**What a product gives.** Its entity id (`id`, the listing's external id), the
SKU (a private code at the shops seen: kept, never an identifier), name, URL
(`url_key` and `url_suffix`, under the store code when the shop puts it in its
URLs), stock status, `price_range` (the final price is the price; a higher
regular price is the struck-through "was" price; a configurable product's span
is kept as `price_range`) and its photo gallery. `store_code` is sent as the
`Store` header, which selects the store view (its language and prices).
Brand, specs and the long description are the product page's: the details
stage reads it (`fetch_details`), one request per product, a few a run.

**No change token from the shop.** Magento's `updated_at` would be one, but a
shop's nightly import can stamp every product at once (the Magento shop's
287 of 287 sampled were stamped the same day), which would make every listing
due every day. The token is a hash of the card instead (TOKEN_CARD_HASH), so a
description edited alone is caught by `details.max_age_days`.

**Out-of-stock products.** Magento's "Display Out of Stock Products" off (the
default) leaves them out of every listing and of GraphQL, while their product
pages stay up, marked OutOfStock in their JSON-LD. So the cycle's archive
candidates are asked about as the WooCommerce HTML adapter asks
(`confirm_listed`): one last read in stock has its product page read
(`confirm_pages` a run) and is kept, out of stock now, or archived when the
page is gone (404/410, or a redirect robots.txt does not let us follow, such as
a shop's redirect of an unknown URL to its search page). One already out of
stock is archived without a request; it comes back, the same listing and
product, when the shop restocks it.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from html import unescape

import httpx
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.domains.crosswalks import fold_crosswalk, normalize_category_name
from makhzan_schemas.enums import SourceType, StockSignal
from selectolax.parser import HTMLParser

from worker.http import HostBackingOff, get_json, make_client
from worker.richtext import (
    documents_from_html,
    html_to_text,
    merge_specs,
    specs_from_html,
    videos_from_html,
)
from worker.robots import DisallowedByRobots, RobotsUnavailable
from worker.sources.base import (
    TOKEN_CARD_HASH,
    Confirmation,
    ConfirmStopped,
    DetailsSettings,
    Page,
    SourceAdapter,
    SupplierInfo,
    card_hash,
)

#: The `stats.requests` labels of product pages read to confirm archive
#: candidates, and for their details.
CONFIRM_LABEL = "confirm"
DETAILS_LABEL = "details"
#: Product pages read a run to confirm archive candidates, unless configured.
CONFIRM_PAGES = 20
#: Products a GraphQL page asks for. Magento's own ceiling is 300 by default.
PAGE_SIZE = 100
MAX_PAGE_SIZE = 300
_MAX_GALLERY = 12
_MAX_DOCUMENTS = 10
_MAX_VIDEOS = 10

#: Rows of the product page's attribute table that are the shop's navigation,
#: not the product's specs.
_NOT_SPECS = frozenset({"select from category"})

#: Magento's answer to a page past the last one, which a resumed cursor can
#: ask for when a category has shrunk since: the end of the partition.
_PAST_THE_END = re.compile(r"currentPage value \d+ specified is greater than", re.I)

_CATEGORY_PAGE = """
query MakhzanCategoryPage($category: String!, $pageSize: Int!, $currentPage: Int!) {
  products(
    filter: {category_id: {eq: $category}}
    pageSize: $pageSize
    currentPage: $currentPage
    sort: {position: ASC}
  ) {
    total_count
    page_info { current_page page_size total_pages }
    items {
      __typename
      id
      sku
      name
      url_key
      url_suffix
      stock_status
      price_range {
        minimum_price {
          regular_price { value currency }
          final_price { value currency }
        }
        maximum_price {
          final_price { value currency }
        }
      }
      small_image { url }
      media_gallery { url position disabled }
    }
  }
  categoryList(filters: {ids: {eq: $category}}) {
    id
    name
    breadcrumbs { category_name }
  }
}
""".strip()


class MagentoAdapter(SourceAdapter):
    source_type = SourceType.SCRAPED
    #: Its category is the partition's, so a product filed under several is
    #: seen once under each, and filed by the owner's rule (categories_seen).
    records_categories_seen = True

    def __init__(
        self,
        source_id: str,
        base_url: str,
        supplier: SupplierInfo,
        *,
        enabled: bool = True,
        polite_delay: float | None = None,
        max_pages_per_run: int | None = None,
        max_partitions_per_run: int | None = None,
        categories: dict[str, tuple[str, str]] | None = None,
        partition_keys: tuple[str, ...] | Sequence[str] | None = None,
        store_code: str | None = None,
        store_code_in_url: bool = False,
        page_size: int = PAGE_SIZE,
        confirm_pages: int = CONFIRM_PAGES,
        details: dict | None = None,
    ) -> None:
        self.source_id = source_id
        self.base_url = base_url.rstrip("/")
        self.supplier = supplier
        self.enabled = enabled
        #: Crosswalk from the shop's category id to (domain, leaf).
        self.categories = categories or {}
        self._folded_categories = fold_crosswalk(self.categories)
        #: Category ids to sweep: the crosswalk's `partitions`, else its keys.
        #: Wider than the mapping on purpose, as for Odoo: a category swept but
        #: unmapped still keeps its listings seen.
        self.partition_keys = tuple(str(k).strip() for k in (partition_keys or self.categories))
        if not self.partition_keys:
            raise ValueError(
                "a Magento source needs category ids to sweep: a crosswalk with "
                "`partitions` or keys (GraphQL has no whole-catalogue listing)"
            )
        bad = [k for k in self.partition_keys if not k.isdigit()]
        if bad:
            raise ValueError(f"Magento partitions are category ids, got {bad[:5]}")
        # Browsed by category: a miss stays uncategorized, never inferred.
        self.authoritative_categories = bool(self.categories)
        if store_code is not None and (
            not isinstance(store_code, str) or not re.fullmatch(r"[a-z0-9_]+", store_code)
        ):
            raise ValueError(
                f"store_code must be a Magento store code like 'en', got {store_code!r}"
            )
        #: The store view asked for (the `Store` header), as the shop names it.
        self.store_code = store_code
        if store_code_in_url and not store_code:
            raise ValueError("store_code_in_url needs store_code")
        #: Whether the shop's URLs carry the store code (`/en/<product>.html`).
        self.store_code_in_url = bool(store_code_in_url)
        if isinstance(page_size, bool) or not isinstance(page_size, int):
            raise ValueError(f"page_size must be a whole number, got {page_size!r}")
        if not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}, got {page_size}")
        self.page_size = page_size
        if (
            isinstance(confirm_pages, bool)
            or not isinstance(confirm_pages, int)
            or confirm_pages < 0
        ):
            raise ValueError(f"confirm_pages must be a whole number, got {confirm_pages!r}")
        #: Product pages read a run for archive candidates last seen in stock.
        self.confirm_pages = confirm_pages
        #: Product pages: brand, specs and the long description.
        self.details = DetailsSettings.from_config(details)
        if polite_delay is not None:
            self.polite_delay = polite_delay
        if max_pages_per_run is not None:
            self.max_pages_per_run = max_pages_per_run
        if max_partitions_per_run is not None:
            self.max_partitions_per_run = max_partitions_per_run
        #: Configured ids the shop's `categoryList` did not return, this run.
        self._missing: set[str] = set()

    # ------------------------------------------------------------------ #
    # Pages
    # ------------------------------------------------------------------ #

    @property
    def graphql_url(self) -> str:
        return f"{self.base_url}/graphql"

    def _headers(self) -> dict[str, str]:
        return {"Store": self.store_code} if self.store_code else {}

    def partitions(self) -> list[str]:
        return list(self.partition_keys)

    async def fetch_page(self, partition: str, page: int) -> Page:
        body = {
            "query": _CATEGORY_PAGE,
            "variables": {"category": partition, "pageSize": self.page_size, "currentPage": page},
        }
        async with make_client() as client:
            data = await get_json(
                client, self.graphql_url, method="POST", json=body, headers=self._headers()
            )
        errors = [str(e.get("message", e)) for e in (data or {}).get("errors") or []]
        if errors:
            if page > 1 and all(_PAST_THE_END.search(e) for e in errors):
                return Page([], has_more=False)  # the category shrank since the cursor
            raise ValueError(f"GraphQL errors for category {partition}: {errors[:3]}")
        result = ((data or {}).get("data") or {}).get("products")
        if not isinstance(result, dict):
            raise ValueError(f"GraphQL answered no products for category {partition}")
        path = self._category_path(partition, (data.get("data") or {}).get("categoryList"))
        products = result.get("items") or []
        items = [item for item in (self._item(p, partition, path) for p in products) if item]
        total = result.get("total_count") or 0
        if products and not items:
            # Products came back and none could be read: the schema changed,
            # and ending here would archive the category.
            raise ValueError(f"category {partition}: {len(products)} products, none readable")
        if (
            not products
            and total
            and page <= ((result.get("page_info") or {}).get("total_pages") or 0)
        ):
            raise ValueError(f"category {partition}: total_count {total} but page {page} is empty")
        pages = (result.get("page_info") or {}).get("total_pages") or 0
        return Page(items, has_more=bool(items) and page < pages)

    def _category_path(self, partition: str, found: object) -> list[str]:
        """The category's breadcrumb, root first; notes a configured id the shop lacks."""
        node = next(
            (
                c
                for c in (found if isinstance(found, list) else [])
                if isinstance(c, dict) and str(c.get("id")) == partition
            ),
            None,
        )
        if node is None:
            self._missing.add(partition)
            return []
        names = [
            (crumb.get("category_name") or "").strip()
            for crumb in node.get("breadcrumbs") or []
            if isinstance(crumb, dict)
        ]
        return [n for n in [*names, (node.get("name") or "").strip()] if n]

    def product_url(self, url_key: str, url_suffix: str | None) -> str:
        store = f"/{self.store_code}" if self.store_code_in_url else ""
        return f"{self.base_url}{store}/{url_key}{url_suffix or ''}"

    def _item(self, product: dict, partition: str, path: list[str]) -> RawItem | None:
        if not isinstance(product, dict):
            return None
        external_id = _product_id(product)
        name = (product.get("name") or "").strip()
        url_key = (product.get("url_key") or "").strip()
        if not external_id or not name or not url_key:
            return None
        minimum = ((product.get("price_range") or {}).get("minimum_price")) or {}
        final = _money(minimum.get("final_price"))
        regular = _money(minimum.get("regular_price"))
        high = _money(
            ((product.get("price_range") or {}).get("maximum_price") or {}).get("final_price")
        )
        currency = (
            (minimum.get("final_price") or {}).get("currency")
            or (minimum.get("regular_price") or {}).get("currency")
            or None
        )
        raw: dict = {"platform": "magento", "category": partition}
        if sku := (product.get("sku") or "").strip():
            raw["sku"] = sku[:80]
        if kind := product.get("__typename"):
            raw["product_type"] = str(kind)
        if path:
            raw["shop_category_path"] = path
        if final is not None and regular is not None and regular > final:
            raw["compare_at_price"] = _text(regular)
        if final is not None and high is not None and high > final:
            raw["price_range"] = {"min": _text(final), "max": _text(high)}
        images = _gallery(product)
        stock = _STOCK.get(str(product.get("stock_status") or "").upper())
        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=self.product_url(url_key, product.get("url_suffix")),
            title=unescape(name),
            price_text=_text(final) if final is not None else None,
            currency=currency,
            availability_text=stock,
            category_hint=path[-1] if path else partition,
            images=images,
            raw=raw,
        )

    def run_report(self) -> dict:
        report = super().run_report()
        if self._missing:
            report["missing_categories"] = sorted(self._missing)
            report["warnings"] = [
                f"{len(self._missing)} configured category id(s) the shop no longer has:"
                f" {', '.join(sorted(self._missing)[:10])}"
            ]
        return report

    # ------------------------------------------------------------------ #
    # Categories
    # ------------------------------------------------------------------ #

    def source_categories(self, raw: RawItem) -> list[str]:
        category = (raw.raw or {}).get("category")
        return [category] if category else []

    def knows_category(self, raw: RawItem) -> bool:
        """False for a product page read at cycle end: it names no category."""
        return not (raw.raw or {}).get("confirmed")

    def category_for(self, raw: RawItem) -> tuple[str, str] | None:
        category = (raw.raw or {}).get("category")
        if not category:
            return None
        return self._folded_categories.get(normalize_category_name(category))

    # ------------------------------------------------------------------ #
    # Change token
    # ------------------------------------------------------------------ #

    token_kind = TOKEN_CARD_HASH

    def change_token(self, raw: RawItem) -> str | None:
        data = raw.raw or {}
        return card_hash(
            {
                "title": raw.title,
                "price": raw.price_text,
                "was": data.get("compare_at_price"),
                "range": data.get("price_range"),
                "stock": raw.availability_text,
                "images": raw.images,
            }
        )

    # ------------------------------------------------------------------ #
    # Archive candidates
    # ------------------------------------------------------------------ #

    async def confirm_listed(self, listings, fetcher) -> Confirmation | None:
        """Ask about the cycle's archive candidates: product pages for those last seen in stock.

        - Last read out of stock: archived without a request (module doc).
        - Otherwise its product page is read, at most `confirm_pages` a run: a
          page that is this product's is upserted as read (price and stock,
          so out of stock now when it is), never clearing a category; a
          404/410, or a redirect robots.txt does not let us follow (the shop's
          search page), archives it; anything else leaves that one unasked,
          and a host that refuses leaves the rest.
        """
        out = Confirmation(notes={"via": "product_page"})
        to_read = []
        hidden = 0
        for row in listings:
            if row.stock_signal == StockSignal.OUT_OF_STOCK or not row.source_url:
                out.absent.add(row.external_id)
                hidden += 1
            else:
                to_read.append(row)
        if hidden:
            out.notes["out_of_stock_hidden"] = hidden
        failed = 0
        for row in to_read[: self.confirm_pages]:
            external_id = str(row.external_id or "")
            try:
                response = await fetcher.get(CONFIRM_LABEL, row.source_url)
            except DisallowedByRobots:
                # The page itself, or where it now redirects (an unknown URL
                # goes to the shop's search page): not a product we may read.
                out.absent.add(row.external_id)
                continue
            except (ConfirmStopped, HostBackingOff, RobotsUnavailable, httpx.TransportError) as exc:
                out.notes["stopped"] = f"{type(exc).__name__}: {exc}"[:200]
                break
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status in (404, 410):
                    out.absent.add(row.external_id)
                    continue
                failed += 1
                if status >= 500:
                    out.notes["stopped"] = f"HTTP {status}"
                    break
                continue
            page = parse_product_page(response.text)
            if page.get("id") == external_id:
                item = self._page_item(page, external_id, str(response.url))
                if item is not None:
                    out.items.append(item)
                    continue
            failed += 1
        if failed:
            out.notes["pages_failed"] = failed
        return out

    def _page_item(self, page: dict, external_id: str, url: str) -> RawItem | None:
        """A product page as a card: what confirming a candidate upserts."""
        if not page.get("title") or not page.get("stock"):
            return None
        raw: dict = {"platform": "magento", "confirmed": True}
        price = page.get("price")
        was = page.get("was")
        if price and was and Decimal(was) > Decimal(price):
            raw["compare_at_price"] = was
        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=page.get("url") or url,
            title=page["title"],
            price_text=price,
            currency=page.get("currency"),
            availability_text=page["stock"],
            images=page.get("images", [])[:_MAX_GALLERY],
            raw=raw,
        )

    # ------------------------------------------------------------------ #
    # Details
    # ------------------------------------------------------------------ #

    async def fetch_details(self, listing, fetcher) -> dict:
        """The product page, by its URL: brand, the attribute table, the description."""
        if not listing.source_url:
            raise ValueError(f"listing {listing.external_id} has no product URL")
        response = await fetcher.get(DETAILS_LABEL, listing.source_url)
        page = parse_product_page(response.text)
        if page.get("id") != str(listing.external_id):
            raise ValueError(
                f"the page for product {listing.external_id} is not that product's page"
            )
        return details_from_page(page, self.base_url)


# ---------------------------------------------------------------------- #
# Helpers
# ---------------------------------------------------------------------- #

#: GraphQL's `stock_status`, worded as the shared stock parser reads it.
_STOCK = {"IN_STOCK": "in stock", "OUT_OF_STOCK": "out of stock"}


def _product_id(product: dict) -> str | None:
    """The product's entity id: `id`, else the base64 `uid` Magento 2.4 also gives."""
    value = product.get("id")
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str) and value.isdigit():
        return value
    uid = product.get("uid")
    if isinstance(uid, str) and uid:
        try:
            decoded = base64.b64decode(uid, validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            return None
        return decoded if decoded.isdigit() else None
    return None


def _money(node: object) -> Decimal | None:
    """A GraphQL `Money` value as a positive Decimal; zero or missing is no price."""
    if not isinstance(node, dict):
        return None
    value = node.get("value")
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


def _text(amount: Decimal) -> str:
    return f"{amount:.2f}"


def _gallery(product: dict) -> list[str]:
    """The product's photos in the shop's order, the disabled ones left out."""
    entries = [
        e
        for e in product.get("media_gallery") or []
        if isinstance(e, dict) and e.get("url") and not e.get("disabled")
    ]
    entries.sort(key=lambda e: e.get("position") if isinstance(e.get("position"), int) else 0)
    urls: list[str] = []
    for entry in entries:
        url = str(entry["url"])
        if url not in urls and "/placeholder/" not in url:
            urls.append(url)
    if not urls:
        small = (product.get("small_image") or {}).get("url")
        if small and "/placeholder/" not in small:
            urls.append(str(small))
    return urls[:_MAX_GALLERY]


# ---------------------------------------------------------------------- #
# Product pages
# ---------------------------------------------------------------------- #

_PRICE_CONFIG_ID = re.compile(r'"priceConfig"\s*:\s*\{\s*"productId"\s*:\s*"(\d+)"')
_FORM_PRODUCT_ID = re.compile(r'<input[^>]*name="product"[^>]*value="(\d+)"')
_GALLERY_FULL = re.compile(r'"full"\s*:\s*"((?:[^"\\]|\\.)+)"')
_JSON_LD = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I)
_AVAILABILITY = {
    "instock": "in stock",
    "outofstock": "out of stock",
    "soldout": "out of stock",
    "discontinued": "out of stock",
    "preorder": "pre-order",
    "backorder": "backorder",
    "limitedavailability": "in stock",
    "onlineonly": "in stock",
}


def parse_product_page(page_html: str) -> dict:
    """What a Magento 2 product page says about its product.

    `id` (the price box's `productId`, which Magento renders for the main
    product only, else the add-to-cart form's), `title`, `url` (the canonical
    link), `stock` (the JSON-LD offer's availability), `price` and `was`
    (the main price box's final and old price, else the JSON-LD offer's
    price), `currency`, `brand` (JSON-LD), `images` (the gallery's full-size
    photos), `description_html` and `attributes_html` (the "More Information"
    table). A page that is no product's gives no `id`.
    """
    out: dict = {}
    match = _PRICE_CONFIG_ID.search(page_html) or _FORM_PRODUCT_ID.search(page_html)
    if match is None:
        return out
    product_id = match.group(1)
    out["id"] = product_id
    tree = HTMLParser(page_html)

    ld = _json_ld_product(page_html)
    title = tree.css_first("h1.page-title")
    if title is not None and title.text(strip=True):
        out["title"] = title.text(strip=True)
    elif isinstance(ld.get("name"), str):
        out["title"] = unescape(ld["name"]).strip()
    canonical = tree.css_first("link[rel=canonical]")
    if canonical is not None and canonical.attributes.get("href"):
        out["url"] = canonical.attributes["href"]

    offer = ld.get("offers")
    if isinstance(offer, list):
        offer = offer[0] if offer else None
    offer = offer if isinstance(offer, dict) else {}
    availability = str(offer.get("availability") or "").rsplit("/", 1)[-1].lower()
    if stock := _AVAILABILITY.get(availability):
        out["stock"] = stock
    if currency := offer.get("priceCurrency"):
        out["currency"] = str(currency)

    final = _price_amount(tree, f"product-price-{product_id}")
    if final is None:
        final = _money({"value": offer.get("price")})
    if final is not None:
        out["price"] = _text(final)
    if (was := _price_amount(tree, f"old-price-{product_id}")) is not None:
        out["was"] = _text(was)

    brand = ld.get("brand")
    if isinstance(brand, dict):
        brand = brand.get("name")
    if isinstance(brand, str) and brand.strip():
        out["brand"] = unescape(brand).strip()

    images: list[str] = []
    for raw_url in _GALLERY_FULL.findall(page_html):
        url = raw_url.replace("\\/", "/")
        if url.startswith("http") and "/placeholder/" not in url and url not in images:
            images.append(url)
    out["images"] = images

    description = tree.css_first("#description .product.attribute.description .value") or (
        tree.css_first(".product.attribute.description .value")
    )
    if description is not None:
        out["description_html"] = description.html
    table = tree.css_first("#product-attribute-specs-table")
    if table is not None:
        out["attributes_html"] = table.html
    return out


def _price_amount(tree: HTMLParser, element_id: str) -> Decimal | None:
    node = tree.css_first(f'[id="{element_id}"]')
    if node is None:
        return None
    return _money({"value": node.attributes.get("data-price-amount")})


def _json_ld_product(page_html: str) -> dict:
    """The page's schema.org Product, from its JSON-LD blocks; {} when there is none."""
    for block in _JSON_LD.findall(page_html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and node.get("@type") == "Product":
                return node
    return {}


def details_from_page(page: dict, base_url: str) -> dict:
    """The details stage's fields from a parsed product page.

    The description as text; specs from the "More Information" table (less
    the shop's navigation rows), then the description's own tables and
    "Name: value" lines (the table's value wins a name both give); the brand
    from the page's JSON-LD, else the table's "Brand"; documents and videos
    the description links. The gallery is the card's already (GraphQL gives
    it whole), so no photos are returned.
    """
    description = page.get("description_html")
    out: dict = {}
    if text := html_to_text(description):
        out["description"] = text
    specs = {
        name: value
        for name, value in specs_from_html(page.get("attributes_html")).items()
        if normalize_category_name(name) not in _NOT_SPECS
    }
    specs = merge_specs(specs, specs_from_html(description))
    if specs:
        out["specs"] = specs
    brand = page.get("brand") or next(
        (value for name, value in specs.items() if normalize_category_name(name) == "brand"), None
    )
    if brand:
        out["brand"] = brand
    if documents := documents_from_html(description, base_url):
        out["documents"] = documents[:_MAX_DOCUMENTS]
    if videos := videos_from_html(description):
        out["videos"] = videos[:_MAX_VIDEOS]
    return out
