"""WooCommerce shops read from their HTML catalogue pages, not the Store API.

For a shop whose robots.txt closes `/wp-json/` (the Store API) and leaves its
catalogue open: the shop archive (`/shop/`, or wherever the shop put it) is
paged as one partition, `/shop/page/N/`, and each product card is read.
Reusable across WooCommerce shops: everything read here is WooCommerce's own
markup, which themes keep because WooCommerce's scripts and styles rely on it.

What a card carries, and where (WooCommerce's `wc_product_class` and loop
templates):

  - **Id.** `post-<id>` in the card's classes, which is the Store API's product
    id, so a shop switched from the `woocommerce` adapter keeps every listing
    (`external_id`) and product. `data-product_id` on the card or its
    add-to-cart button says the same.
  - **Stock.** `instock`, `outofstock` or `onbackorder` in the card's classes,
    read as the Store API adapter reads its stock partitions.
  - **Categories.** `product_cat-<slug>` for *every* category the product is
    filed under, as the Store API lists them. Cards give slugs; the crosswalk is
    written in names, so each page's category list (WooCommerce's Product
    Categories widget, or a filter form of `product_cat[]` checkboxes) gives
    slug -> name, and its nesting the shop's tree (`shop_category_path`). A
    card naming a slug no list on the page names keeps its stored category
    (`knows_category`), and the run report counts them.
  - **SKU.** `data-product_sku` on the add-to-cart button.
  - **Price.** `.price`: `ins` is the price paid when a sale applies and `del`
    the one struck through; a variable product prints its range, read as the
    Store API reads it (the lowest as the price, the span beside it). No price
    on a card that is not `purchasable` is "contact for price".
  - **Photo.** The card's thumbnail, as the page gives it: a file name says
    nothing reliable about the full-size original.

Not on a card, and so not read: the description, specs, brand, gallery,
documents, tags (only their slugs), variants and stock counts. The product
page has most of them; that is the details stage's (`details = {...}`,
worker/details.py), one request per product, a few a run.

**Out-of-stock products.** A shop with WooCommerce's "Hide out of stock items
from the catalog" leaves them off every catalogue page, so a sweep sees only
what is in stock or on backorder. Before archiving, the cycle's candidates are
asked about (`confirm_listed`): one last read in stock, which has just left the
catalogue, has its product page read (`confirm_pages` a run), which gives its
price and stock, and is kept as out of stock, or archived on a 404. One already
out of stock when last read is archived without a request: the catalogue hides
it, and reading every such page every cycle would cost more than the sweep.
It comes back, the same listing and product, the day the shop restocks it.

Pages: the page after the last is a 404, so a 404 past page 1 ends the
partition. WooCommerce's result count ("Showing 8849–8870 of 8870 results")
says which page is the last one request earlier (`end_on_short_page`, T1).
A page whose count says it holds products but whose grid yields none raises:
a changed theme must not read as an empty shop.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from urllib.parse import unquote, urljoin, urlsplit

import httpx
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.enums import SourceType, StockSignal
from selectolax.parser import HTMLParser, Node

from worker.http import HostBackingOff, get_text, make_client
from worker.normalize import currency_of, parse_price
from worker.richtext import (
    documents_from_html,
    html_to_text,
    merge_specs,
    specs_from_html,
    videos_from_html,
    without_sections,
)
from worker.robots import DisallowedByRobots, RobotsUnavailable
from worker.sources.base import (
    Confirmation,
    ConfirmStopped,
    DetailsSettings,
    Page,
    SourceAdapter,
    SupplierInfo,
)
from worker.sources.short_page import SHADOW, ShortPageEnd
from worker.sources.woocommerce import STOCK_STATUSES, TagCloudCategories

#: The `stats.requests` labels of product pages read to confirm archive
#: candidates, and for their details.
CONFIRM_LABEL = "confirm"
DETAILS_LABEL = "details"
#: Product pages read a run to confirm archive candidates, unless configured.
CONFIRM_PAGES = 20
_MAX_GALLERY = 12
_MAX_DOCUMENTS = 10
_MAX_VIDEOS = 10

#: Where the main grid is looked for, in order. The first selector that
#: matches anything wins, and of its matches the one with the most cards: a
#: theme's own wrapper first, then WooCommerce's loop inside the page's main
#: content, then any product list at all.
GRID_SELECTORS = (".main-products .products", "main .products", ".products")
#: Product lists that are never the catalogue, whatever they are inside.
_NOT_THE_GRID = (".related", ".upsells", ".cross-sells", ".widget")

_POST_ID = re.compile(r"^post-(\d+)$")
_BODY_POST_ID = re.compile(r"^postid-(\d+)$")
#: "Showing 1–28 of 8872 results", any dash, thousands separators allowed.
_SHOWING = re.compile(r"(\d[\d,]*)\s*[–—-]\s*(\d[\d,]*)\s+of\s+(\d[\d,]*)", re.I)
#: "Showing all 5 results", "Showing the single result": everything on one page.
_SHOWING_ALL = re.compile(r"showing\s+(?:all\s+\d|the\s+single)", re.I)
_STOCK_CLASSES = ("instock", "outofstock", "onbackorder")


class WooCommerceHtmlAdapter(TagCloudCategories, SourceAdapter):
    source_type = SourceType.SCRAPED
    #: Every card names every category its product is filed under.
    categories_on_every_pass = True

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
        prefer: tuple[str, ...] | Sequence[str] = (),
        shop_path: str = "/shop/",
        end_on_short_page: str = SHADOW,
        confirm_pages: int = CONFIRM_PAGES,
        strip_description_sections: tuple[str, ...] | Sequence[str] = (),
        details: dict | None = None,
    ) -> None:
        self.source_id = source_id
        self.base_url = base_url.rstrip("/")
        self.supplier = supplier
        self.enabled = enabled
        self._init_categories(categories, tuple(prefer))
        #: The shop archive's path: WooCommerce's Shop page, which a shop may
        #: have moved (`/products/`). Every product in the catalogue is on it.
        if not isinstance(shop_path, str) or not shop_path.startswith("/"):
            raise ValueError(f"shop_path must be a path like '/shop/', got {shop_path!r}")
        self.shop_path = "/" + shop_path.strip("/") + "/" if shop_path.strip("/") else "/"
        #: End the sweep on the page the result count calls the last (T1).
        self.short_page = ShortPageEnd(end_on_short_page)
        if (
            isinstance(confirm_pages, bool)
            or not isinstance(confirm_pages, int)
            or confirm_pages < 0
        ):
            raise ValueError(f"confirm_pages must be a whole number, got {confirm_pages!r}")
        #: Product pages read a run for archive candidates last seen in stock.
        self.confirm_pages = confirm_pages
        #: Headings of boilerplate sections the shop appends to every description.
        self.strip_description_sections = tuple(strip_description_sections)
        #: Product pages, read a few a run: new listings first, then by age.
        #: No change token: the card's fields say nothing about the description.
        self.details = DetailsSettings.from_config(details)
        if polite_delay is not None:
            self.polite_delay = polite_delay
        if max_pages_per_run is not None:
            self.max_pages_per_run = max_pages_per_run
        if max_partitions_per_run is not None:
            self.max_partitions_per_run = max_partitions_per_run
        #: Category slug -> (name, parent slug), from every page read this run.
        self._tree: dict[str, tuple[str, str | None]] = {}
        #: Slugs a card named that no page's category list did, this run.
        self._unnamed: set[str] = set()
        #: The ids of the page before (the repeat check).
        self._prev_ids: set[str] | None = None

    # ------------------------------------------------------------------ #
    # Pages
    # ------------------------------------------------------------------ #

    def page_url(self, page: int) -> str:
        """The archive's page `page`, as WooCommerce links it (`/shop/page/2/`)."""
        if page <= 1:
            return f"{self.base_url}{self.shop_path}"
        return f"{self.base_url}{self.shop_path}page/{page}/"

    def probe_url(self) -> str | None:
        return self.page_url(1)

    async def fetch_page(self, partition: str, page: int) -> Page:
        url = self.page_url(page)
        async with make_client() as client:
            try:
                html = await get_text(client, url)
            except httpx.HTTPStatusError as exc:
                if page > 1 and exc.response.status_code == 404:
                    # WordPress's answer past the last page: the end, not a failure.
                    self.short_page.page(partition, page, [], short=False, end=True)
                    self._prev_ids = None
                    return Page([], has_more=False)
                raise
        tree = HTMLParser(html)
        self._read_categories(tree)
        cards = _grid_cards(tree)
        items = [item for item in (self._card(card) for card in cards) if item]
        showing = _showing(tree)
        if not items and showing is not None and showing[2] > 0 and showing[0] <= showing[2]:
            # The count says this page holds products and no card was read: the
            # markup changed. Ending here would archive the catalogue.
            raise ValueError(f"{url}: the result count shows products but no card was read")
        ids = {item.external_id for item in items}
        # Page 1 is never a repeat: the ids kept may be the previous run's.
        repeated = page > 1 and bool(ids) and ids == self._prev_ids
        self._prev_ids = ids
        stop = self.short_page.page(
            partition,
            page,
            ids,
            short=_count_says_last(tree, showing, page),
            end=not items or repeated,
        )
        return Page(items, has_more=bool(items) and not repeated and not stop)

    # ------------------------------------------------------------------ #
    # Categories
    # ------------------------------------------------------------------ #

    def _read_categories(self, tree: HTMLParser) -> None:
        """Add the page's category list to what this run knows: slug -> (name, parent)."""
        for slug, name, parent in category_list(tree):
            self._tree[slug] = (name, parent)

    def knows_category(self, raw: RawItem) -> bool:
        """False for a product page read at cycle end, and for a card naming an unknown slug.

        Either way the categories it carries are not all of the product's, and
        a partial set must not replace the stored category.
        """
        data = raw.raw or {}
        return not data.get("confirmed") and not data.get("unnamed_categories")

    def _path(self, slugs: list[str]) -> list[str]:
        """The shop's breadcrumb for the deepest of these categories, root first."""
        best: list[str] = []
        for slug in slugs:
            path: list[str] = []
            node: str | None = slug
            while node in self._tree and len(path) < 10:
                name, node = self._tree[node]
                path.insert(0, name)
            if len(path) > len(best):
                best = path
        return best

    def run_report(self) -> dict:
        report = super().run_report()
        if self._unnamed:
            report["unnamed_categories"] = sorted(self._unnamed)[:20]
            report["warnings"] = [
                f"{len(self._unnamed)} category slug(s) named by cards but by no page's"
                " category list: those listings kept their stored category"
            ]
        return report

    # ------------------------------------------------------------------ #
    # Cards
    # ------------------------------------------------------------------ #

    def _card(self, card: Node) -> RawItem | None:
        classes = (card.attributes.get("class") or "").split()
        external_id = product_id(card, classes)
        link = _title_link(card)
        href = (link.attributes.get("href") or "").strip() if link is not None else ""
        if not external_id or not href:
            return None
        title_node = card.css_first(
            ".woocommerce-loop-product__title, .product-name, .product-title, h2, h3"
        )
        title = (title_node.text(strip=True) if title_node is not None else "") or (
            link.text(strip=True) if link is not None else ""
        )

        slugs = [unquote(c[len("product_cat-") :]) for c in classes if c.startswith("product_cat-")]
        named = [self._tree[s][0] for s in slugs if s in self._tree]
        unnamed = [s for s in slugs if s not in self._tree]
        self._unnamed.update(unnamed)
        # The Store API lists a product's categories by name, alphabetically;
        # `category_for` breaks ties by that position, so it is kept.
        names = sorted(named, key=str.casefold)

        price = _card_price(card.css_first(".price"))
        raw: dict = {"platform": "woocommerce", "categories": names}
        sku = _sku(card)
        if sku:
            raw["sku"] = sku
        if unnamed:
            raw["unnamed_categories"] = unnamed
        if path := self._path(slugs):
            raw["shop_category_path"] = path
        if price.regular:
            raw["regular_price"] = price.regular
        if price.low and price.high:
            raw["price_range"] = {"min": price.low, "max": price.high}
        if price.amount is None and "purchasable" not in classes:
            raw["price_on_request"] = True

        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=urljoin(self.base_url + "/", href),
            title=title or None,
            price_text=price.amount,
            currency=price.currency,
            availability_text=_stock(classes),
            category_hint=names[-1] if names else None,
            images=_card_image(card, self.base_url),
            raw=raw,
        )

    # ------------------------------------------------------------------ #
    # Archive candidates
    # ------------------------------------------------------------------ #

    async def confirm_listed(self, listings, fetcher) -> Confirmation | None:
        """Ask about the cycle's archive candidates: product pages for those last seen in stock.

        - Last read out of stock: archived without a request. The catalogue
          hides out-of-stock products, so not seeing one says nothing new, and
          its page every cycle would cost more than the sweep (module doc).
        - Otherwise its product page is read, at most `confirm_pages` a run:
          the product's own page is upserted as read (price and stock, so out
          of stock now when it is), never clearing a category; a 404/410, or a
          redirect to a page that is no product's, archives it; anything else
          leaves that one unasked, and a host that refuses leaves the rest.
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
                item = self._page_item(page, external_id, str(response.url))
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

    def _page_item(self, page: dict, external_id: str, url: str) -> RawItem | None:
        """A product page as a card: what confirming a candidate upserts."""
        if not page.get("title") or not page.get("stock"):
            return None
        raw: dict = {"platform": "woocommerce", "confirmed": True}
        if page.get("sku"):
            raw["sku"] = page["sku"]
        price = page.get("price") or {}
        if price.get("regular"):
            raw["regular_price"] = price["regular"]
        if price.get("low") and price.get("high"):
            raw["price_range"] = {"min": price["low"], "max": price["high"]}
        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=page.get("url") or url,
            title=page["title"],
            price_text=price.get("amount"),
            currency=price.get("currency"),
            availability_text=page["stock"],
            images=page.get("images", [])[:1],
            raw=raw,
        )

    # ------------------------------------------------------------------ #
    # Details
    # ------------------------------------------------------------------ #

    async def fetch_details(self, listing, fetcher) -> dict:
        """The product page, by its URL: description, specs, gallery, documents, videos."""
        if not listing.source_url:
            raise ValueError(f"listing {listing.external_id} has no product URL")
        response = await fetcher.get(DETAILS_LABEL, listing.source_url)
        page = parse_product_page(response.text, self.base_url)
        if page.get("id") != str(listing.external_id):
            raise ValueError(
                f"the page for product {listing.external_id} is not that product's page"
            )
        return details_from_page(page, self.base_url, self.strip_description_sections)


# ---------------------------------------------------------------------- #
# Helpers
# ---------------------------------------------------------------------- #


def _grid_cards(tree: HTMLParser) -> list[Node]:
    """The cards of the page's main product grid, never a side module's or a related list's."""
    for selector in GRID_SELECTORS:
        grids = [g for g in tree.css(selector) if not _inside(g, _NOT_THE_GRID)]
        if not grids:
            continue
        best = max(grids, key=lambda g: len(_cards_of(g)))
        return _cards_of(best)
    return []


def _cards_of(grid: Node) -> list[Node]:
    own = grid.mem_id
    return [
        card for card in grid.css(".type-product") if (_nearest_grid(card) or grid).mem_id == own
    ]


def _nearest_grid(card: Node) -> Node | None:
    node = card.parent
    while node is not None:
        if "products" in (node.attributes.get("class") or "").split():
            return node
        node = node.parent
    return None


def _inside(node: Node, selectors: tuple[str, ...]) -> bool:
    classes = {s.lstrip(".") for s in selectors}
    parent = node.parent
    while parent is not None:
        if classes & set((parent.attributes.get("class") or "").split()):
            return True
        parent = parent.parent
    return False


def product_id(node: Node, classes: list[str] | None = None) -> str | None:
    """The product id of a card or product element: `post-<id>`, else `data-product_id`."""
    for cls in classes if classes is not None else (node.attributes.get("class") or "").split():
        if match := _POST_ID.match(cls):
            return match.group(1)
    value = (node.attributes.get("data-product_id") or "").strip()
    if not value:
        button = node.css_first("[data-product_id]")
        value = (button.attributes.get("data-product_id") or "").strip() if button else ""
    return value if value.isdigit() else None


def _title_link(card: Node) -> Node | None:
    for selector in (
        "a.woocommerce-LoopProduct-link",
        ".woocommerce-loop-product__title a",
        ".product-name a",
        "h2 a",
        "h3 a",
    ):
        node = card.css_first(selector)
        if node is not None and node.attributes.get("href"):
            return node
    for node in card.css("a[href]"):
        href = node.attributes.get("href") or ""
        if href and not href.startswith("#") and "add-to-cart=" not in href:
            return node
    return None


def _sku(card: Node) -> str | None:
    node = card.css_first("[data-product_sku]")
    value = (node.attributes.get("data-product_sku") or "").strip() if node is not None else ""
    return value[:80] or None


def _stock(classes: list[str]) -> str | None:
    """The card's stock class, as the Store API adapter names its stock partitions."""
    for cls in _STOCK_CLASSES:
        if cls in classes:
            return STOCK_STATUSES[cls]
    return None


class _Price:
    __slots__ = ("amount", "currency", "regular", "low", "high")

    def __init__(self) -> None:
        self.amount: str | None = None
        self.currency: str | None = None
        self.regular: str | None = None
        self.low: str | None = None
        self.high: str | None = None


def _amount(node: Node) -> tuple[str | None, str | None]:
    """One `.woocommerce-Price-amount`: (the number as "1500.00", the currency)."""
    symbol = node.css_first(".woocommerce-Price-currencySymbol")
    shown = symbol.text(strip=True) if symbol is not None else None
    text = node.text(separator=" ", strip=True)
    if shown:
        text = text.replace(shown, " ")
    value = parse_price(text)
    if value is None:
        return None, None
    return f"{value:.2f}", currency_of(shown)


def _card_price(box: Node | None) -> _Price:
    """`.price` as the Store API adapter reads `prices`: a sale's two, or a range's ends."""
    out = _Price()
    if box is None:
        return out

    def amounts(scope: Node) -> list[tuple[str, str | None]]:
        found = []
        for node in scope.css(".woocommerce-Price-amount"):
            if _inside(node, (".screen-reader-text",)):
                continue
            value, currency = _amount(node)
            if value is not None:
                found.append((value, currency))
        return found

    ins, struck = box.css_first("ins"), box.css_first("del")
    if ins is not None and amounts(ins):
        now = amounts(ins)[0]
        out.amount, out.currency = now
        was = amounts(struck) if struck is not None else []
        if was and float(was[0][0]) > float(now[0]):
            out.regular = was[0][0]
        return out
    found = amounts(box)
    if not found:
        return out
    out.amount, out.currency = found[0]
    if len(found) >= 2 and found[0][0] != found[-1][0]:
        # A variable product's "7.00 – 25.00": the lowest is its price, as the
        # Store API gives it, and the span is kept beside it.
        out.low, out.high = found[0][0], found[-1][0]
    return out


def _card_image(card: Node, base_url: str) -> list[str]:
    """The card's photo: the largest its srcset offers, else its src, never a placeholder."""
    img = card.css_first("img.attachment-woocommerce_thumbnail") or card.css_first("img")
    if img is None:
        return []
    srcset = img.attributes.get("data-srcset") or img.attributes.get("srcset") or ""
    best, width = None, -1
    for part in srcset.split(","):
        bits = part.strip().split()
        if not bits:
            continue
        size = int(bits[1][:-1]) if len(bits) > 1 and bits[1][:-1].isdigit() else 0
        if size > width:
            best, width = bits[0], size
    src = img.attributes.get("data-src") or img.attributes.get("src") or ""
    url = best or src
    if not url or url.startswith("data:") or "woocommerce-placeholder" in url:
        return []
    return [urljoin(base_url + "/", url)]


def _showing(tree: HTMLParser) -> tuple[int, int, int] | None:
    """WooCommerce's result count, "Showing A–B of N results", or None."""
    node = tree.css_first(".woocommerce-result-count")
    match = _SHOWING.search(node.text(separator=" ") if node is not None else "")
    if not match:
        return None
    return tuple(int(g.replace(",", "")) for g in match.groups())  # type: ignore[return-value]


def _count_says_last(tree: HTMLParser, showing: tuple[int, int, int] | None, page: int) -> bool:
    """Whether the result count says this page is the last."""
    if showing is not None:
        return showing[1] >= showing[2]
    node = tree.css_first(".woocommerce-result-count")
    return node is not None and page == 1 and bool(_SHOWING_ALL.search(node.text()))


def category_list(tree: HTMLParser) -> list[tuple[str, str, str | None]]:
    """Every category a page's category list names: (slug, name, parent slug).

    Two shapes: WooCommerce's Product Categories widget (`li.cat-item` with a
    link to `/product-category/.../<slug>/`), and a filter form of
    `product_cat[]` checkboxes whose value is the slug and whose label the
    name. Either nests a child's list inside its parent's item.
    """
    out: dict[str, tuple[str, str | None]] = {}
    for box in tree.css("input[name='product_cat[]']"):
        slug = (box.attributes.get("value") or "").strip()
        label = (
            tree.css_first(f"label[for='{box.attributes.get('id')}']")
            if box.attributes.get("id")
            else None
        )
        name = label.text(deep=False, strip=True) if label is not None else ""
        if slug and name and slug not in out:
            out[slug] = (name, _parent_slug(box, "input[name='product_cat[]']", "value"))
    for link in tree.css("li.cat-item > a[href*='/product-category/']"):
        slug = _slug_of(link.attributes.get("href") or "")
        name = link.text(deep=False, strip=True) or link.text(strip=True)
        if slug and name and slug not in out:
            out[slug] = (name, _parent_slug(link, "li.cat-item > a", "href"))
    return [(slug, name, parent) for slug, (name, parent) in out.items()]


def _slug_of(href: str) -> str | None:
    path = urlsplit(href).path.rstrip("/")
    if "/product-category/" not in path + "/":
        return None
    return unquote(path.rpartition("/")[2]) or None


def _parent_slug(node: Node, selector: str, attribute: str) -> str | None:
    """The slug of the list item enclosing this one's item, if it is nested."""
    item = node.parent
    while item is not None and item.tag != "li":
        item = item.parent
    parent = item.parent if item is not None else None
    while parent is not None and parent.tag != "li":
        parent = parent.parent
    if parent is None:
        return None
    for candidate in parent.css(selector):
        # The enclosing item's own entry is its first; the rest are descendants'.
        value = candidate.attributes.get(attribute) or ""
        return _slug_of(value) if attribute == "href" else (value.strip() or None)
    return None


# ---------------------------------------------------------------------- #
# Product pages
# ---------------------------------------------------------------------- #


def parse_product_page(page_html: str, base_url: str) -> dict:
    """What a WooCommerce product page says about its product.

    `id` (from the body's `postid-<id>`, else the product element's
    `post-<id>`), `title`, `url` (the canonical link), `stock`, `price` (as a
    card's), `sku`, `images` (the gallery's full-size photos, in order),
    `description_html`, `short_description_html` and `attributes_html` (the
    Additional information table). A page that is no product's gives no `id`.
    """
    tree = HTMLParser(page_html)
    out: dict = {}
    body = tree.css_first("body")
    for cls in (body.attributes.get("class") or "").split() if body is not None else []:
        if match := _BODY_POST_ID.match(cls):
            out["id"] = match.group(1)
    main = None
    for node in tree.css(".type-product"):
        if not _inside(node, (".products",)):
            main = node
            break
    if main is None:
        return out
    classes = (main.attributes.get("class") or "").split()
    out.setdefault("id", product_id(main, classes))
    title = tree.css_first(".product_title") or main.css_first("h1")
    if title is not None and title.text(strip=True):
        out["title"] = title.text(strip=True)
    canonical = tree.css_first("link[rel=canonical]")
    if canonical is not None and canonical.attributes.get("href"):
        out["url"] = canonical.attributes["href"]
    if stock := _stock(classes):
        out["stock"] = stock
    summary = main.css_first(".summary") or main
    price = _card_price(summary.css_first(".price"))
    out["price"] = {k: getattr(price, k) for k in _Price.__slots__ if getattr(price, k)}
    sku = main.css_first(".sku")
    if sku is not None and (value := sku.text(strip=True)) and value.upper() != "N/A":
        out["sku"] = value[:80]

    images: list[str] = []
    for slide in main.css(".woocommerce-product-gallery__image"):
        link = slide.css_first("a[href]")
        img = slide.css_first("img")
        src = (link.attributes.get("href") if link is not None else None) or (
            (img.attributes.get("data-large_image") or img.attributes.get("src")) if img else None
        )
        if src and not src.startswith("data:"):
            url = urljoin(base_url + "/", src)
            if url not in images:
                images.append(url)
    out["images"] = images

    description = tree.css_first("#tab-description") or tree.css_first(
        ".woocommerce-Tabs-panel--description"
    )
    if description is not None:
        out["description_html"] = description.html
    short = main.css_first(".woocommerce-product-details__short-description")
    if short is not None:
        out["short_description_html"] = short.html
    table = main.css_first("table.woocommerce-product-attributes") or tree.css_first(
        "table.shop_attributes"
    )
    if table is not None:
        out["attributes_html"] = table.html
    return out


def details_from_page(page: dict, base_url: str, strip_sections: tuple[str, ...] = ()) -> dict:
    """The details stage's fields from a parsed product page.

    The description as text (the long one, else the short one); specs from the
    Additional information table, then the description's own tables and
    "Name: value" lines (the table's value wins a name both give); the gallery
    after its first photo, which is the card's; documents and videos the
    description links.
    """
    description = without_sections(page.get("description_html"), strip_sections)
    short = page.get("short_description_html")
    out: dict = {}
    if text := html_to_text(description) or html_to_text(short):
        out["description"] = text
    specs = specs_from_html(page.get("attributes_html"))
    for field in (description, short):
        specs = merge_specs(specs, specs_from_html(field))
    if specs:
        out["specs"] = specs
    if images := page.get("images", [])[1:]:
        out["images"] = images[:_MAX_GALLERY]
    documents: list[dict] = []
    videos: list[dict] = []
    for field in (description, short):
        for doc in documents_from_html(field, base_url):
            if all(doc["url"] != known["url"] for known in documents):
                documents.append(doc)
        for video in videos_from_html(field):
            if all(video["url"] != known["url"] for known in videos):
                videos.append(video)
    if documents:
        out["documents"] = documents[:_MAX_DOCUMENTS]
    if videos:
        out["videos"] = videos[:_MAX_VIDEOS]
    return out
