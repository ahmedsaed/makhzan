"""Shops on the Locafy storefront (Laravel + Livewire), read from their category pages.

The platform names itself only in the robots.txt it generates ("Locafy v2");
its pages are Laravel Blade rendered on the server, with Livewire components
for the interactive parts. Everything read here is in the HTML a plain GET
returns: robots.txt closes `/livewire/` (the component updates), `/api/`,
`/search` and the `sort=`/`filter=` query variants, and none of them is sent.

What the shop offers, and what this adapter takes from it:

  - **Categories.** `/categories/<slug>`, paged `?page=N`, 24 cards a page.
    A parent's page lists its children's products as well as its own
    (1,373 under one shop's "Components", 202 of them under its
    "Capacitors" child), so partitions are the **leaves**, plus whichever
    parents the shop files products under directly. A partition key is the
    category's slug path in the shop's tree, root first
    (`components/capacitors`): the URL takes its last segment (slugs are
    unique across the shop), and the shop's tree is read off the key
    (`category_parent`), so a product seen under a parent and its child is
    filed by the child (`categories_seen.choose`). The tree is in every
    product page and the home page as the mega menu's JSON
    (`categoriesData`); `python -m worker.sources.locafy <base_url>` prints it
    as a crosswalk's `partitions`.
  - **No whole-shop pass.** `/products` loads its later pages only through
    Livewire, which robots.txt closes. Products filed under no swept category
    are therefore never seen by a sweep; the products sitemap is the census
    (see below), and the gap was measured before the shop was added.
  - **Cards.** One per product: the numeric product id (in the Livewire
    `productId` of its wishlist and add-to-cart buttons), the link
    (`/products/<slug>`), the English title, the price paid, a struck-through
    "was" price on a sale, the photo, and an "Out of Stock" badge. A card
    without the badge can be added to the cart: in stock. The cards'
    vendor line is the shop's own name on every product, and is not a brand.
    The page also carries a JSON-LD ItemList of the same products, which
    misses a card now and then, so the cards are what is read.
  - **Pages.** The pager's "Showing 1 to 24 of 202 results" says which page is
    the last one request earlier (`end_on_short_page`, T1). A page past the
    last answers 200 with no cards, which ends the partition; one whose
    heading still counts products there ("202 Products", the category's
    total) but that yields no card raises instead: a changed theme must not
    read as an empty shop. A category the shop deleted answers 404 on page 1
    and is an empty partition, which crosswalk drift reports as `unused`.

**The census, swept last each cycle** (`census` partition, two requests): the
products sitemap and the home page's category menu. It creates nothing (the
sitemap gives an address, no price or stock, and sitemap presence is never a
sighting). It reports, in `stats.source_report`, any category in the menu that
no partition sweeps (`categories_not_swept`: a new category, which the
crosswalk drift cannot see, since drift reads only what a sweep visited) and,
when the cycle's sweep completes in the same run (`cycle_swept`), every product
the sitemap lists that no sweep saw this cycle (`sitemap_unseen`). Both are
`warnings`, which `make status` prints.

**Archive candidates** are checked against the products sitemap
(`/sitemap-products.xml`, one request): a candidate it does not list is
archived; one it lists has its product page read (`confirm_pages` a run),
which gives its price and stock, and is kept as read, never clearing its
category; a 404 archives it. A sitemap that cannot be read holds nothing back:
every candidate then has its page read, capped the same way.

**Product pages are the details stage's** (worker/details.py, `details =
{...}`), one request per product by its URL: the long description (flattened
to text, its tables and "Name: value" lines read as specs), the gallery after
the first photo (the JSON-LD's full-size images), documents and videos the
description links, and the shop's SKU as an attribute. The SKU is the shop's
own catalogue code ("CM-23751"), which the page's JSON-LD repeats as `mpn` and
`productID`: never a part number. Its JSON-LD `brand` is the shop's own name on
every product and is not read.

**The change token is a hash of the card** (TOKEN_CARD_HASH): title, price,
"was" price and photo; stock is left out, as on OpenCart. The alternative, the
products sitemap's `lastmod`, is not one: the shop refreshes it nightly for
nearly every product (4,758 of 5,492 carried the same day's date on
2026-12-18), so it would send every product page back to the details stage
daily, and reading it per run would cost a 1 MB request besides. A card hash
cannot see an edit to the description alone; the age-based refresh
(`max_age_days`) catches that.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from html import unescape as html_unescape
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.domains.crosswalks import fold_crosswalk, normalize_category_name
from makhzan_schemas.enums import SourceType
from selectolax.parser import HTMLParser, Node

from worker.http import HostBackingOff, get_text, make_client
from worker.normalize import currency_of, parse_price
from worker.richtext import documents_from_html, html_to_text, specs_from_html, videos_from_html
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
from worker.sources.short_page import SHADOW, ShortPageEnd

#: The `stats.requests` labels of the confirmation's requests and of product pages.
CONFIRM_LABEL = "confirm"
DETAILS_LABEL = "details"
#: Product pages read a run to confirm archive candidates the sitemap still lists.
CONFIRM_PAGES = 20
#: Cards a category page holds.
PAGE_SIZE = 24
#: The products sitemap: every published product, one `<loc>` each.
PRODUCTS_SITEMAP = "/sitemap-products.xml"
#: The partition swept last in every cycle: the products sitemap and the home
#: page's category menu, read to report what the category sweep did not cover.
CENSUS_PARTITION = "census"
#: The `stats.requests` label of the census's second request (the home page).
CENSUS_LABEL = "census"
#: Paths and categories kept in a run's report, beside their counts.
_REPORT_SAMPLE = 50
_MAX_GALLERY = 12
_MAX_DOCUMENTS = 10

_PRODUCT_ID = re.compile(r"productId:\s*(\d+)")
_SHOWING = re.compile(r"Showing\s+(\d[\d,]*)\s+to\s+(\d[\d,]*)\s+of\s+(\d[\d,]*)", re.I)
_TOTAL = re.compile(r"^(\d[\d,]*)\s+Products?$", re.I)
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_CATEGORIES_DATA = re.compile(r"categoriesData:\s*JSON\.parse\('((?:[^'\\]|\\.)*)'\)")
#: The Livewire component that renders a category page, and a product page.
_CATEGORY_COMPONENT = "category.category-page"
_PRODUCT_COMPONENT = "product.product-detail"


class LocafyAdapter(SourceAdapter):
    source_type = SourceType.SCRAPED
    #: Its category is the partition's (see `knows_category`).
    records_categories_seen = True
    #: No last-modified stamp worth the name: a hash of the card (module doc).
    token_kind = TOKEN_CARD_HASH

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
        end_on_short_page: str = SHADOW,
        sitemap_veto: bool = True,
        confirm_pages: int = CONFIRM_PAGES,
        details: dict | None = None,
    ) -> None:
        self.source_id = source_id
        self.base_url = base_url.rstrip("/")
        self.supplier = supplier
        self.enabled = enabled
        #: Crosswalk from this shop's category key (its slug path) to (domain, leaf).
        self.categories = categories or {}
        self._folded_categories = fold_crosswalk(self.categories)
        #: Categories to sweep: wider than the crosswalk on purpose, since an
        #: unmapped category must still be visited or its listings are never
        #: seen again and a completed cycle archives them.
        self.partition_keys = tuple(_key(k) for k in (partition_keys or self.categories))
        if not self.partition_keys:
            raise ValueError(
                "a Locafy shop has no whole-shop page a crawler may read: give its"
                " categories (the crosswalk's `partitions`)"
            )
        if any(not key for key in self.partition_keys):
            raise ValueError("a partition key must name a category")
        if CENSUS_PARTITION in self.partition_keys:
            raise ValueError(f"{CENSUS_PARTITION!r} is the census's partition, not a category")
        #: End a partition on the page the pager calls the last (T1).
        self.short_page = ShortPageEnd(end_on_short_page)
        #: Before archiving, hold any candidate the products sitemap still lists.
        self.sitemap_veto = sitemap_veto
        if (
            isinstance(confirm_pages, bool)
            or not isinstance(confirm_pages, int)
            or confirm_pages < 0
        ):
            raise ValueError(f"confirm_pages must be a whole number, got {confirm_pages!r}")
        #: Product pages read a run for archive candidates.
        self.confirm_pages = confirm_pages
        #: Product pages, read a few a run, when the card's hash moved or by age.
        self.details = DetailsSettings.from_config(details)
        # Browsed by category, a crosswalk miss stays uncategorized: inference
        # would put socket wrenches in Connectors & Sockets.
        self.authoritative_categories = bool(self.categories)
        #: Per partition, the ids of the page before (the repeat check).
        self._prev_page_ids: dict[str, set[str]] = {}
        #: This run's census: the sitemap's product paths (None until read, or
        #: when unreadable), the report, and the requests beyond the page.
        self._census_paths: set[str] | None = None
        self._report: dict = {}
        self._census_requests = 0
        if polite_delay is not None:
            self.polite_delay = polite_delay
        if max_pages_per_run is not None:
            self.max_pages_per_run = max_pages_per_run
        if max_partitions_per_run is not None:
            self.max_partitions_per_run = max_partitions_per_run

    # ------------------------------------------------------------------ #
    # Partitions and pages
    # ------------------------------------------------------------------ #

    def partitions(self) -> list[str]:
        """The categories, then the census: last, so it closes the cycle's sweep."""
        return [*self.partition_keys, CENSUS_PARTITION]

    def page_url(self, partition: str, page: int) -> str:
        """The category's page: `/categories/<slug>`, then `?page=N` as the shop links it."""
        slug = partition.rpartition("/")[2]
        url = f"{self.base_url}/categories/{quote(slug, safe='')}"
        return f"{url}?page={page}" if page > 1 else url

    def probe_url(self) -> str | None:
        return self.page_url(self.partition_keys[0], 1)

    async def fetch_page(self, partition: str, page: int) -> Page:
        if partition == CENSUS_PARTITION:
            return await self._read_census()
        url = self.page_url(partition, page)
        async with make_client() as client:
            try:
                html = await get_text(client, url)
            except httpx.HTTPStatusError as exc:
                if page == 1 and exc.response.status_code in (404, 410):
                    # A category the shop deleted. Failing it would hold the
                    # cycle open every run until the crosswalk is edited; its
                    # key never appears again, which drift reports as `unused`.
                    self._prev_page_ids.pop(partition, None)
                    return Page([], has_more=False)
                raise
        tree = HTMLParser(html)
        scope = _component(tree, _CATEGORY_COMPONENT) or tree.body or tree.root
        heading = scope.css_first("h1")
        name = heading.text(strip=True) if heading is not None else None
        items = [
            item for item in (self._card(card, partition, name) for card in _cards(scope)) if item
        ]
        total = _total(scope)
        if not items and total is not None and total > (page - 1) * PAGE_SIZE:
            # The heading counts products on this page and no card was read:
            # the markup changed. Ending here would archive the partition.
            raise ValueError(f"{url}: the category counts {total} products but no card was read")
        ids = {item.external_id for item in items}
        # Page 1 is never a repeat: the ids kept may be the previous run's.
        repeated = page > 1 and bool(ids) and ids == self._prev_page_ids.get(partition)
        self._prev_page_ids[partition] = ids
        stop = self.short_page.page(
            partition,
            page,
            ids,
            short=_says_last(scope, total, page),
            end=not items or repeated,
        )
        return Page(items, has_more=bool(items) and not repeated and not stop)

    # ------------------------------------------------------------------ #
    # The census
    # ------------------------------------------------------------------ #

    async def _read_census(self) -> Page:
        """Read the products sitemap and the category menu; report, create nothing.

        A sitemap or menu the shop no longer serves (4xx), or robots.txt
        closes, is reported rather than raised: a census page failing run
        after run would be passed over as a skipped page, and a cycle with a
        skipped page archives nothing. A server error or a host backing off
        still raises, as on any page, and the next run reads it again.
        """
        report: dict = {}
        warnings: list[str] = []
        async with make_client() as client:
            try:
                sitemap = await get_text(client, f"{self.base_url}{PRODUCTS_SITEMAP}")
            except (httpx.HTTPStatusError, DisallowedByRobots) as exc:
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500:
                    raise
                sitemap = ""
            self._census_paths = _product_paths(sitemap)
            if self._census_paths is None:
                report["sitemap"] = "unreadable"
                warnings.append("the products sitemap could not be read: nothing compared")
            else:
                report["sitemap_products"] = len(self._census_paths)
            self._census_requests += 1
            try:
                home = await get_text(client, f"{self.base_url}/")
            except (httpx.HTTPStatusError, DisallowedByRobots) as exc:
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500:
                    raise
                home = ""
        tree = category_tree(home)
        if not tree:
            report["category_menu"] = "unreadable"
            warnings.append("the home page's category menu could not be read")
        else:
            swept = {key.rpartition("/")[2] for key in self.partition_keys}
            new = [(path, name) for path, name in tree if path.rpartition("/")[2] not in swept]
            report["menu_categories"] = len(tree)
            if new:
                report["categories_not_swept"] = [
                    f"{path} ({name})" for path, name in new[:_REPORT_SAMPLE]
                ]
                report["categories_not_swept_count"] = len(new)
                warnings.append(
                    f"{len(new)} categor{'y' if len(new) == 1 else 'ies'} in the shop's menu"
                    " that no partition sweeps (add to the crosswalk's partitions): "
                    + ", ".join(path for path, _ in new[:5])
                )
        if warnings:
            report["warnings"] = warnings
        self._report = report
        return Page([], has_more=False)

    def cycle_swept(self, seen_urls: set[str]) -> None:
        """Compare the census's sitemap with the products the cycle's sweep saw.

        Only in the run that read the census, which is swept last and so is
        the run whose sweep completes the cycle; told before the archive
        candidates are confirmed, so a product kept only by its page being
        read still counts as unseen by the sweep.
        """
        if self._census_paths is None:
            return
        seen = {_path_of(url) for url in seen_urls}
        unseen = sorted(self._census_paths - seen)
        self._report["sitemap_unseen_count"] = len(unseen)
        if unseen:
            self._report["sitemap_unseen"] = unseen[:_REPORT_SAMPLE]
            self._report.setdefault("warnings", []).append(
                f"{len(unseen)} product(s) in the sitemap that no category sweep saw this"
                " cycle (a category not swept, or filed under none): " + ", ".join(unseen[:5])
            )

    def run_report(self) -> dict:
        return {**super().run_report(), **self._report}

    def extra_requests(self) -> dict[str, int]:
        return {CENSUS_LABEL: self._census_requests} if self._census_requests else {}

    # ------------------------------------------------------------------ #
    # Categories
    # ------------------------------------------------------------------ #

    def source_categories(self, raw: RawItem) -> list[str]:
        category = (raw.raw or {}).get("category")
        return [category] if category else []

    def knows_category(self, raw: RawItem) -> bool:
        """False for a product page read to confirm a candidate: it names one category only."""
        data = raw.raw or {}
        return not data.get("confirmed") and bool(data.get("category"))

    def category_for(self, raw: RawItem) -> tuple[str, str] | None:
        category = (raw.raw or {}).get("category")
        if not category:
            return None
        return self._folded_categories.get(normalize_category_name(category))

    def category_parent(self, name: str) -> str | None:
        """The shop's parent of a category, from its key: `components` of `components/capacitors`."""
        head, sep, _ = _key(name).rpartition("/")
        return head if sep and head else None

    # ------------------------------------------------------------------ #
    # Cards
    # ------------------------------------------------------------------ #

    def _card(self, card: Node, partition: str, category_name: str | None) -> RawItem | None:
        external_id = _card_id(card)
        link = card.css_first("a[href*='/products/']")
        href = (link.attributes.get("href") or "").strip() if link is not None else ""
        if not external_id or not href:
            return None
        title_node = card.css_first("h3")
        title = (title_node.text(strip=True) if title_node is not None else "") or (
            (link.attributes.get("aria-label") or "").strip()
        )
        now, was = _card_prices(card)
        out_of_stock = any(
            span.text(strip=True).casefold() == "out of stock" for span in card.css("span")
        )
        images = _card_image(card, self.base_url)

        raw: dict = {"platform": "locafy", "category": partition}
        if category_name:
            raw["category_name"] = category_name
        if was and (old := parse_price(was)) is not None:
            paid = parse_price(now)
            if paid is None or old > paid:
                raw["compare_at_price"] = str(old)
        if now is None:
            raw["price_on_request"] = True
        raw["change_token"] = card_hash(
            {"title": title, "price": now, "old": was, "image": images[0] if images else None}
        )
        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=urljoin(self.base_url + "/", href),
            title=title or None,
            price_text=now,
            currency=_currency(now),
            availability_text="out of stock" if out_of_stock else "in stock",
            category_hint=category_name or partition,
            images=images,
            raw=raw,
        )

    # ------------------------------------------------------------------ #
    # Archive candidates
    # ------------------------------------------------------------------ #

    async def confirm_listed(self, listings, fetcher) -> Confirmation | None:
        """The products sitemap as a veto on archiving, then the product page as the proof.

        One request for the sitemap (none when this run's census read it). A
        candidate it does not list is archived.
        One it lists is held and its product page read, at most
        `confirm_pages` a run: the page of the product itself is upserted as
        read (its price and stock), never clearing a category; a 404/410, or
        a page that is no product's after a redirect, archives it; anything
        else leaves that one unasked, and a host that refuses leaves the rest.
        A sitemap that cannot be read vetoes nothing on its own: every
        candidate is then held for its page.
        """
        out = Confirmation(notes={"via": "sitemap" if self.sitemap_veto else "product_page"})
        held = list(listings)
        if self.sitemap_veto:
            # Read by this run's census, if it was swept this run: not asked twice.
            listed = self._census_paths
            try:
                if listed is None:
                    listed = await self._sitemap_paths(fetcher)
            except (ConfirmStopped, HostBackingOff, RobotsUnavailable, httpx.TransportError) as exc:
                out.notes["stopped"] = f"{type(exc).__name__}: {exc}"[:200]
                return out  # nothing asked: every candidate waits for the next run
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code >= 500:
                    out.notes["stopped"] = f"HTTP {exc.response.status_code}"
                    return out
                listed = None
            if listed is None:
                out.notes["sitemap"] = "unreadable"
            else:
                out.notes["sitemap_products"] = len(listed)
                held = []
                for row in listings:
                    if _path_of(row.source_url) in listed:
                        held.append(row)
                    else:
                        out.absent.add(row.external_id)
                out.notes["held_by_sitemap"] = len(held)
        failed = 0
        for row in held[: self.confirm_pages]:
            external_id = str(row.external_id or "")
            if not row.source_url:
                out.absent.add(row.external_id)  # no page to ask: as before
                continue
            try:
                response = await fetcher.get(CONFIRM_LABEL, row.source_url)
            except DisallowedByRobots:
                out.absent.add(row.external_id)  # not ours to read: as before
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
            page = parse_product_page(response.text, self.base_url)
            if page.get("id") == external_id:
                # The listing keeps the change token its last card gave: the
                # page has no card to hash, and a token lost would send the
                # product to the details stage as changed.
                token = (getattr(row, "attributes", None) or {}).get("change_token")
                item = self._page_item(page, external_id, str(response.url), token)
                if item is not None:
                    out.items.append(item)
                    continue
                failed += 1
            elif page.get("id") is None and str(response.url) != row.source_url:
                out.absent.add(row.external_id)  # sent elsewhere: no such product now
            else:
                failed += 1
        if failed:
            out.notes["pages_failed"] = failed
        return out

    async def _sitemap_paths(self, fetcher) -> set[str] | None:
        """The product paths the sitemap lists, or None when it is no usable census."""
        try:
            response = await fetcher.get(CONFIRM_LABEL, f"{self.base_url}{PRODUCTS_SITEMAP}")
        except DisallowedByRobots:
            return None
        return _product_paths(response.text)

    def _page_item(
        self, page: dict, external_id: str, url: str, token: str | None = None
    ) -> RawItem | None:
        """A product page as a card: what confirming a candidate upserts."""
        if not page.get("title") or not page.get("stock"):
            return None
        raw: dict = {"platform": "locafy", "confirmed": True}
        if token:
            raw["change_token"] = token
        if page.get("was") and page.get("price"):
            was, now = parse_price(page["was"]), parse_price(page["price"])
            if was is not None and (now is None or was > now):
                raw["compare_at_price"] = str(was)
        if not page.get("price"):
            raw["price_on_request"] = True
        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=page.get("url") or url,
            title=page["title"],
            price_text=page.get("price"),
            currency=page.get("currency") if page.get("price") else None,
            availability_text=page["stock"],
            images=page.get("images", [])[:1],
            raw=raw,
        )

    # ------------------------------------------------------------------ #
    # Details
    # ------------------------------------------------------------------ #

    def change_token(self, raw: RawItem) -> str | None:
        return (raw.raw or {}).get("change_token")

    async def fetch_details(self, listing, fetcher) -> dict:
        """The product page, by its URL: description, specs, gallery, documents, videos, SKU."""
        if not listing.source_url:
            raise ValueError(f"listing {listing.external_id} has no product URL")
        response = await fetcher.get(DETAILS_LABEL, listing.source_url)
        page = parse_product_page(response.text, self.base_url)
        if page.get("id") != str(listing.external_id):
            raise ValueError(
                f"the page for product {listing.external_id} is not that product's page"
            )
        return details_from_page(page, self.base_url)


# ---------------------------------------------------------------------- #
# Helpers
# ---------------------------------------------------------------------- #


def _key(value: str) -> str:
    """A partition key as written: the slug path without slashes around it.

    A category URL (`https://shop/categories/capacitors`) is cut to its slug.
    """
    text = value.strip()
    parts = urlsplit(text)
    if parts.scheme or parts.netloc:
        text = parts.path
    text = unquote(text).strip("/")
    if text.startswith("categories/"):
        text = text[len("categories/") :]
    return text


def _product_paths(text: str) -> set[str] | None:
    """The product paths a products sitemap lists, or None when it is no usable census."""
    if "<urlset" not in text:
        return None
    paths = {
        _path_of(html_unescape(loc))
        for loc in _LOC.findall(text)
        if _path_of(html_unescape(loc)).startswith("/products/")
    }
    # A sitemap with no products is not evidence that none exist.
    return paths or None


def _path_of(url: str | None) -> str:
    """A product URL's path, unquoted, without a trailing slash: how the sitemap is matched."""
    return unquote(urlsplit((url or "").strip()).path).rstrip("/")


def _component(tree: HTMLParser, name: str) -> Node | None:
    """The element of the Livewire component `name` (its `wire:snapshot` names it)."""
    # Lexbor's selectors cannot name an attribute with a colon in it.
    for node in tree.css("div"):
        snapshot = node.attributes.get("wire:snapshot")
        if (
            snapshot
            and f'"name":"{name}"' in snapshot
            and _snapshot(node).get("memo", {}).get("name") == name
        ):
            return node
    return None


def _snapshot(node: Node) -> dict:
    try:
        return json.loads(node.attributes.get("wire:snapshot") or "{}")
    except ValueError:
        return {}


def _cards(scope: Node) -> list[Node]:
    """The product cards of the category's grid, one per product, in the page's order.

    A card is the element around a product's buttons (wishlist, quick add,
    add to cart, each naming its `productId`) that also holds its link.
    """
    out: list[Node] = []
    seen: set[str] = set()
    for button in scope.css("button[onclick*='productId']"):
        match = _PRODUCT_ID.search(button.attributes.get("onclick") or "")
        if match is None or match.group(1) in seen:
            continue
        card = button.parent
        # Up to the element that holds the product link too: the card itself.
        while card is not None and not _holds_link(card):
            card = card.parent
        if card is None:
            continue
        seen.add(match.group(1))
        out.append(card)
    return out


def _holds_link(node: Node) -> bool:
    """Whether a product link is inside `node` (lexbor's `css` also matches the node itself)."""
    return any(link.mem_id != node.mem_id for link in node.css("a[href*='/products/']"))


def _card_id(card: Node) -> str | None:
    ids = {
        match.group(1)
        for button in card.css("button[onclick*='productId']")
        if (match := _PRODUCT_ID.search(button.attributes.get("onclick") or ""))
    }
    # One card, one product: a node holding two ids is not a card.
    return ids.pop() if len(ids) == 1 else None


def _card_prices(card: Node) -> tuple[str | None, str | None]:
    """(the price paid, the struck-through "was" price), as the card prints them."""
    now = was = None
    for span in card.css("span"):
        text = span.text(strip=True)
        if not re.search(r"\d", text):
            continue
        classes = (span.attributes.get("class") or "").split()
        if "line-through" in classes:
            was = was or text
        elif "font-bold" in classes:
            now = now or text
    return now, was


def _currency(price_text: str | None) -> str | None:
    """What the shop printed beside the number ("65.00 EGP" -> EGP), never assumed."""
    if not price_text:
        return None
    rest = re.sub(r"\d[\d,.\s]*\d|\d", " ", price_text, count=1).strip()
    return currency_of(rest) or "EGP"


def _card_image(card: Node, base_url: str) -> list[str]:
    img = card.css_first("img")
    src = (img.attributes.get("src") or "").strip() if img is not None else ""
    if not src or src.startswith("data:"):
        return []
    return [urljoin(base_url + "/", src)]


def _total(scope: Node) -> int | None:
    """The category's product count, from its heading ("202 Products")."""
    for node in scope.css("div"):
        if any(child.tag == "div" for child in node.iter()):
            continue
        match = _TOTAL.match(node.text(strip=True))
        if match:
            return int(match.group(1).replace(",", ""))
    return None


def _showing(scope: Node) -> tuple[int, int, int] | None:
    """The pager's "Showing A to B of N results", or None when the page has no pager."""
    for p in scope.css("nav p, p"):
        match = _SHOWING.search(p.text(separator=" ", strip=True))
        if match:
            return tuple(int(g.replace(",", "")) for g in match.groups())  # type: ignore[return-value]
    return None


def _says_last(scope: Node, total: int | None, page: int) -> bool:
    """Whether the pager says this page is the last: it shows the last product.

    Laravel renders no pager for a category of one page, so on page 1 the
    heading's count decides.
    """
    showing = _showing(scope)
    if showing is not None:
        return showing[1] >= showing[2]
    return page == 1 and total is not None and total <= PAGE_SIZE


# ---------------------------------------------------------------------- #
# Product pages
# ---------------------------------------------------------------------- #


def parse_product_page(page_html: str, base_url: str) -> dict:
    """What a Locafy product page says about its product.

    `id` (the product-detail component's model key, the cards' `productId`),
    and from the page's JSON-LD Product: `title`, `url`, `price` (as
    "5.50 EGP"), `currency`, `stock`, `images` (full size, in order), `sku`
    and `category`. From the markup: `was` (a sale's struck-through price),
    `description_html` (the long description) and `overview_html` (the short
    one beside the photo). A page that is no product's gives no `id`.
    """
    tree = HTMLParser(page_html)
    out: dict = {}
    root = _component(tree, _PRODUCT_COMPONENT)
    if root is None:
        return out
    model = _snapshot(root).get("data", {}).get("product")
    if isinstance(model, list) and len(model) == 2 and isinstance(model[1], dict):
        key = model[1].get("key")
        if key is not None and str(key).isdigit():
            out["id"] = str(key)
    product = _json_ld_product(tree)
    if product.get("name"):
        out["title"] = str(product["name"]).strip()
    if product.get("url"):
        out["url"] = str(product["url"])
    offers = product.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    price = parse_price(str(offers.get("price") or ""))
    currency = str(offers.get("priceCurrency") or "").strip() or None
    if price is not None:
        out["price"] = f"{price} {currency or ''}".strip()
        out["currency"] = currency_of(currency) if currency else "EGP"
    availability = str(offers.get("availability") or "").rsplit("/", 1)[-1].casefold()
    if availability in ("instock", "limitedavailability", "onlineonly"):
        out["stock"] = "in stock"
    elif availability in ("outofstock", "soldout", "discontinued"):
        out["stock"] = "out of stock"
    elif availability in ("preorder", "presale", "backorder"):
        out["stock"] = "made to order" if availability == "backorder" else "arriving soon"
    images = product.get("image") or []
    if isinstance(images, str):
        images = [images]
    out["images"] = [
        urljoin(base_url + "/", str(src))
        for src in images
        if src and not str(src).startswith("data:")
    ]
    if product.get("sku"):
        out["sku"] = str(product["sku"]).strip()[:80]
    if product.get("category"):
        out["category"] = str(product["category"]).strip()

    # The box under the title holds the price: a sale strikes the old one through.
    title = root.css_first("h1")
    info = title.parent if title is not None else None
    struck = info.css_first("span.line-through") if info is not None else None
    if struck is not None and parse_price(struck.text(strip=True)) is not None:
        out["was"] = struck.text(strip=True)

    for heading in root.css("h2"):
        if heading.text(strip=True).casefold() == "description":
            body = heading.next
            while body is not None and body.tag != "div":
                body = body.next
            if body is not None:
                out["description_html"] = body.html
            break
    for heading in root.css("h3"):
        if heading.text(strip=True).casefold() == "overview":
            body = heading.next
            while body is not None and body.tag != "div":
                body = body.next
            if body is not None:
                out["overview_html"] = body.html
            break
    return out


def _json_ld_product(tree: HTMLParser) -> dict:
    for script in tree.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.text())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "Product":
                return item
    return {}


def details_from_page(page: dict, base_url: str) -> dict:
    """The details stage's fields from a parsed product page.

    The description as text (the long one, else the overview), its tables and
    "Name: value" lines as specs, the gallery after its first photo (the
    card's), documents and videos it links, and the shop's SKU, kept as an
    attribute: never a part number.
    """
    description = page.get("description_html")
    overview = page.get("overview_html")
    out: dict = {}
    if text := html_to_text(description) or html_to_text(overview):
        out["description"] = text
    specs = specs_from_html(description) or specs_from_html(overview)
    if specs:
        out["specs"] = specs
    if images := page.get("images", [])[1:]:
        out["images"] = images[:_MAX_GALLERY]
    documents: list[dict] = []
    videos: list[dict] = []
    for field in (description, overview):
        for doc in documents_from_html(field, base_url):
            if all(doc["url"] != known["url"] for known in documents):
                documents.append(doc)
        for video in videos_from_html(field):
            if all(video["url"] != known["url"] for known in videos):
                videos.append(video)
    if documents:
        out["documents"] = documents[:_MAX_DOCUMENTS]
    if videos:
        out["videos"] = videos
    if page.get("sku"):
        out["sku"] = page["sku"]
    return out


# ---------------------------------------------------------------------- #
# Authoring a crosswalk's partitions
# ---------------------------------------------------------------------- #


def category_tree(page_html: str) -> list[tuple[str, str]]:
    """The shop's categories as (slug path, name), parents before their children.

    Read from the mega menu's JSON (`categoriesData: JSON.parse('...')`), which
    the home page and every product page carry.
    """
    match = _CATEGORIES_DATA.search(page_html)
    if not match:
        return []
    # A JavaScript string literal holding JSON: undo the literal's escapes first.
    text = re.sub(
        r"\\(u[0-9a-fA-F]{4}|.)",
        lambda m: chr(int(m.group(1)[1:], 16)) if len(m.group(1)) == 5 else m.group(1),
        match.group(1),
    )
    out: list[tuple[str, str]] = []

    def walk(nodes: list, parent: str) -> None:
        for node in nodes:
            if not isinstance(node, dict) or not node.get("slug"):
                continue
            path = f"{parent}/{node['slug']}" if parent else str(node["slug"])
            out.append((path, str(node.get("name") or "").strip()))
            walk(node.get("children") or [], path)

    walk(json.loads(text), "")
    return out


async def _print_categories(base_url: str) -> None:
    """Print a shop's categories as a crosswalk's `partitions`, with what is not in its menu.

    `python -m worker.sources.locafy https://shop.example` — two requests (and
    robots.txt), through the crawler's own client, as makhzanbot: the home
    page's menu and the categories sitemap.
    """
    from worker.identity import MAKHZANBOT, identity_for, using_identity

    base = base_url.rstrip("/")
    with using_identity(identity_for(MAKHZANBOT)):
        async with make_client() as client:
            home = await get_text(client, f"{base}/")
            sitemap = await get_text(client, f"{base}/sitemap-categories.xml")
    tree = category_tree(home)
    parents = {path.rpartition("/")[0] for path, _ in tree}
    print("partitions = [")
    for path, name in tree:
        kind = "parent" if path in parents else "leaf"
        print(f'  "{path}",  # {name} ({kind})')
    print("]")
    in_menu = {path.rpartition("/")[2] for path, _ in tree}
    missing = sorted(
        _key(loc) for loc in _LOC.findall(sitemap) if _key(loc) not in in_menu and _key(loc)
    )
    print(f"# in the sitemap, not in the menu: {', '.join(missing) or 'none'}")


if __name__ == "__main__":
    import asyncio
    import sys

    asyncio.run(_print_categories(sys.argv[1]))
