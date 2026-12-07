"""OpenCart shops on the Journal 3 theme, read from their HTML listing pages.

OpenCart has no public catalogue API, so its category pages are parsed. Every
shop this was written for runs the Journal 3 theme (on OpenCart 3 and on
OpenCart 4), whose listing grid is `.main-products`, one `.product-layout` card
per product carrying the product id in `data-product-id`. The grid is read and
nothing else on the page: the same page carries side modules ("Bestsellers",
"Latest") built from the same cards, and a listing page has up to 36 of them.

Platform behaviour handled here, none of it specific to one shop:
  - **Pages.** `?page=N`, 12 cards a page (Journal's default; robots.txt on
    these shops forbids `limit=`, `sort=` and `order=`, and none is ever sent).
    The page after the last is a page with no grid at all, so an empty page is
    the end. The pager's "Showing 13 to 24 of 56 (5 Pages)" says which page is
    the last one request earlier: `end_on_short_page` (T1), shadow by default.
    A page whose pager counts products but whose grid yields none raises
    instead of ending the partition: a changed theme must not read as an empty
    shop, whose completed cycle would archive everything.
  - **Repeats.** A page with the same ids as the one before it ends the
    partition too, as on Odoo, in case a shop clamps `page` to the last.
  - **Categories.** A category is addressed by its SEO path (`cpu`,
    `cpu-●-mobo/processors/amd-processor`) when it has one, else by its id path
    (`107_75`, read as `index.php?route=product/category&path=107_75`). Either
    form is a partition key and the listing's source category, as the Odoo
    adapter's slugs are. A parent's page lists its children's products too
    (1,574 under one shop's HARDWARE, against 145 under its CPU child), so a
    crosswalk's `partitions` should name leaves; `category_tree` lists them
    from the shop's sitemap page. The shop's tree is read off the keys
    themselves (`category_parent`): `108_34_77` is under `108_34`, and
    `a/b/c` under `a/b`. A category with an SEO path of one segment says
    nothing about its parent, and gets none.
  - **The whole shop.** Journal's `index.php?route=product/catalog` lists
    every product ("All Products"). It is the source's only pass without a
    crosswalk, and with one (`sweep_whole_shop`) it is swept first and knows no
    category, so products filed under no leaf are still seen without clearing
    a category a leaf set.
  - **Product URLs.** A card links the product under the category being
    browsed (`/ram/<product>`, or `<product>?path=107`). OpenCart resolves the
    product's own SEO keyword alone, which is the page's `og:url`, so that is
    what is stored: one URL per product whichever category it was seen under.
  - **Prices.** `.price-new` is the price the buyer pays when a special
    applies, `.price-old` the struck-through one; otherwise `.price-normal`.
    The currency is whatever the shop prints beside the number ("EGP",
    "L.E"), never assumed. Zero is stored unpriced, as everywhere.
  - **Stock.** The card's "Stock:" stat is OpenCart's stock status: "In
    Stock", or for a product with no quantity the status the shop chose ("Out
    Of Stock", "Pre-Order", "2-3 Days", "Coming soon"). "N-M Days" is orderable
    with a delay and read as made to order, and "Coming soon" as arriving soon,
    as Odoo's ribbon of that name is. A card without the stat says nothing; a Journal
    "Out Of Stock" label still counts. `stock_signal = false` reads none of it.
  - **Model.** OpenCart's "Model" field, which some shops show as a stat, is
    kept as an attribute and used as the part number only when the source
    opts in (`model_is_part_number`, measured first like `sku_is_part_number`).

Archive candidates are confirmed on their product page by id
(`index.php?route=product/product&product_id=N`): OpenCart answers 404 for a
product that is gone or disabled, and the page of the product otherwise.

**Product pages are the details stage's** (worker/details.py, `details =
{...}`), one request per product by id, a few a run: the Description tab
(flattened to text, with its "Name: value" lines and tables read as specs, as
these shops write their specifications there), a Specification tab where a
shop fills OpenCart's attribute groups, the gallery's further photos, documents
and videos linked from the description, and the page's stats (brand, Model,
SKU, MPN, EAN, UPC). Those stats are kept as attributes only and never become a
part number: one shop's EVGA power supply carries "MPN: Corsair HX1000 1000
Watt ..." copied from another product. A listing card carries no last-modified
stamp (Journal's image cache path does not change on an edit), so the change
token is a hash of the card (TOKEN_CARD_HASH, as on Wix): title, price, old
price, photo, brand and Model; stock is left out. It cannot see an edit to the
description alone; the age-based refresh catches that.

Not read: the card's description, which Journal truncates mid-word.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

import httpx
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.domains.crosswalks import fold_crosswalk, normalize_category_name
from makhzan_schemas.enums import SourceType
from selectolax.parser import HTMLParser, Node

from worker.http import HostBackingOff, get_text, make_client
from worker.richtext import documents_from_html, html_to_text, specs_from_html, videos_from_html
from worker.normalize import currency_of, parse_price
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

#: The `stats.requests` label of the requests that confirm archive candidates.
CONFIRM_LABEL = "confirm"
#: The `stats.requests` label of product pages read for their details.
DETAILS_LABEL = "details"
#: More photos than this on one product is a gallery, not a product's pictures.
_MAX_GALLERY = 12
_MAX_DOCUMENTS = 10
#: Product-page stats kept as attributes, by their label: never a part number.
_PAGE_STATS = ("model", "sku", "mpn", "ean", "upc")
#: Product pages read a run to confirm archive candidates.
CONFIRM_PAGES = 20

#: The route of Journal 3's "All Products" page, the whole-shop pass.
CATALOG_ROUTE = "product/catalog"
#: An id path: "107", "107_75", "108_34_77".
_ID_PATH = re.compile(r"\d+(?:_\d+)*")
_SHOWING = re.compile(r"Showing\s+(\d+)\s+to\s+(\d+)\s+of\s+(\d+)", re.I)
#: "2-3 Days", "7 days": OpenCart's stock status for an orderable product with none in hand.
_DAYS = re.compile(r"^\d+(?:\s*-\s*\d+)?\s*days?$", re.I)
#: Labels that are price decoration, not something the shop says about the product.
_PRICE_LABEL = re.compile(r"^(?:save|from|-?\d+\s*%)$", re.I)


@dataclass(frozen=True)
class CategoryNode:
    """One category of the shop's sitemap page."""

    key: str
    name: str
    parent: str | None
    leaf: bool


class OpenCartAdapter(SourceAdapter):
    source_type = SourceType.SCRAPED
    #: Its category is the partition's (see `knows_category`).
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
        sweep_whole_shop: bool = False,
        end_on_short_page: str = SHADOW,
        product_page_veto: bool = True,
        stock_signal: bool = True,
        model_is_part_number: bool = False,
        details: dict | None = None,
    ) -> None:
        self.source_id = source_id
        self.base_url = base_url.rstrip("/")
        self.supplier = supplier
        self.enabled = enabled
        #: Crosswalk from this shop's own category key to (domain, leaf).
        self.categories = categories or {}
        self._folded_categories = fold_crosswalk(self.categories)
        #: Categories to sweep: leaves, and wider than the crosswalk on purpose,
        #: since an unmapped category must still be visited or its listings are
        #: never seen again and a completed cycle archives them.
        self.partition_keys = tuple(_partition_key(k) for k in (partition_keys or self.categories))
        #: Also sweep the "All Products" page, for products under no swept leaf.
        self.sweep_whole_shop = sweep_whole_shop
        #: End a partition on the page the pager calls the last (T1).
        self.short_page = ShortPageEnd(end_on_short_page)
        #: Before archiving, read each candidate's product page by id.
        self.product_page_veto = product_page_veto
        #: Whether the cards' stock stat is read. Without it, stock is unknown.
        self.stock_signal = stock_signal
        #: The card's "Model" is the manufacturer's part number, verified.
        self.model_is_part_number = model_is_part_number
        #: Product pages, read a few a run and only when the card's hash moved.
        self.details = DetailsSettings.from_config(details)
        # Browsed by category, a crosswalk miss stays uncategorized: inference
        # would put socket wrenches in Connectors & Sockets.
        self.authoritative_categories = bool(self.categories)
        #: Per partition, the ids of the page before (the repeat check).
        self._prev_page_ids: dict[str, set[str]] = {}
        if polite_delay is not None:
            self.polite_delay = polite_delay
        if max_pages_per_run is not None:
            self.max_pages_per_run = max_pages_per_run
        if max_partitions_per_run is not None:
            self.max_partitions_per_run = max_partitions_per_run

    # ------------------------------------------------------------------ #
    # Partitions and URLs
    # ------------------------------------------------------------------ #

    def partitions(self) -> list[str]:
        """One partition per category, the whole-shop pass first; or the whole shop alone.

        First, as on Odoo: the whole-shop pass is the biggest partition by far,
        and left to the end of a cycle capped by partitions it starts last and
        stretches the cycle.
        """
        keys = list(self.partition_keys)
        if self.sweep_whole_shop:
            keys.insert(0, "")
        return keys or [""]

    def _listing_url(self, partition: str) -> tuple[str, dict]:
        """The listing page's URL and its query, without `page`."""
        if not partition:
            return f"{self.base_url}/index.php", {"route": CATALOG_ROUTE}
        if _ID_PATH.fullmatch(partition):
            return f"{self.base_url}/index.php", {"route": "product/category", "path": partition}
        return f"{self.base_url}/{quote(partition, safe='/')}", {}

    def _params(self, partition: str, page: int) -> tuple[str, dict]:
        url, params = self._listing_url(partition)
        # Page 1 is the page without `page`, as the shop links it.
        return url, {**params, "page": page} if page > 1 else params

    def probe_url(self) -> str | None:
        url, params = self._params(self.partitions()[0], 1)
        return str(httpx.URL(url, params=params)) if params else url

    async def fetch_page(self, partition: str, page: int) -> Page:
        url, params = self._params(partition, page)
        async with make_client() as client:
            try:
                html = await get_text(client, url, params or None)
            except httpx.HTTPStatusError as exc:
                if partition and page == 1 and exc.response.status_code in (404, 410):
                    # OpenCart answers 404 for a category the shop deleted or
                    # disabled. Failing it would hold the cycle open every run
                    # (and the details stage with it) until the crosswalk is
                    # edited; its products are still seen by the whole-shop
                    # pass, so it is an empty partition. Its key then never
                    # appears, which the crosswalk drift report calls `unused`.
                    self._prev_page_ids.pop(partition, None)
                    return Page([], has_more=False)
                raise
        tree = HTMLParser(html)
        grid = tree.css_first(".main-products")
        cards = grid.css(".product-layout") if grid is not None else []
        items = [item for item in (self._to_raw(c, partition, tree) for c in cards) if item]
        showing = _showing(tree)
        if not items and showing is not None and showing[2] > 0 and showing[0] <= showing[2]:
            # The pager counts products on this page and no card was read: the
            # markup changed. Ending here would archive the partition.
            raise ValueError(f"{url} {params}: the pager shows products but no card was read")
        ids = {item.external_id for item in items}
        # Page 1 is never a repeat: the ids kept are the previous run's last page.
        repeated = page > 1 and bool(ids) and ids == self._prev_page_ids.get(partition)
        self._prev_page_ids[partition] = ids
        stop = self.short_page.page(
            partition,
            page,
            ids,
            short=_pager_says_last(showing, page),
            end=not items or repeated,
        )
        return Page(items, has_more=bool(items) and not repeated and not stop)

    # ------------------------------------------------------------------ #
    # Categories
    # ------------------------------------------------------------------ #

    def source_categories(self, raw: RawItem) -> list[str]:
        category = (raw.raw or {}).get("category")
        return [category] if category else []

    def knows_category(self, raw: RawItem) -> bool:
        """False for the whole-shop pass, which carries no category at all."""
        if not self.categories:
            return True  # no crosswalk: the whole-shop pass is the only pass there is
        return bool((raw.raw or {}).get("category"))

    def category_for(self, raw: RawItem) -> tuple[str, str] | None:
        category = (raw.raw or {}).get("category")
        if not category:
            return None
        return self._folded_categories.get(normalize_category_name(category))

    def category_parent(self, name: str) -> str | None:
        """The shop's parent of a category, from its key: `108_34` of `108_34_77`, `a/b` of `a/b/c`."""
        key = _partition_key(name)
        if _ID_PATH.fullmatch(key):
            head, sep, _ = key.rpartition("_")
        else:
            head, sep, _ = key.rpartition("/")
        return head if sep and head else None

    # ------------------------------------------------------------------ #
    # Archive candidates
    # ------------------------------------------------------------------ #

    async def confirm_listed(self, listings, fetcher) -> Confirmation | None:
        """Each candidate's product page, by id, at most `CONFIRM_PAGES` a run.

        OpenCart answers 404 for a product that does not exist or is disabled:
        that archives it. The page of the product itself keeps it (`seen`: no
        price is read from it). Anything else (another product, a page with no
        product form, a 5xx) leaves that candidate unasked rather than guess;
        a host that refuses, or a run that may send no more, leaves the rest.
        """
        if not self.product_page_veto:
            return None
        out = Confirmation(notes={"via": "product_page"})
        failed = 0
        for row in listings[:CONFIRM_PAGES]:
            external_id = str(row.external_id or "")
            if not external_id.isdigit():
                out.absent.add(row.external_id)  # no product id to ask by: as before
                continue
            try:
                response = await fetcher.get(
                    CONFIRM_LABEL,
                    f"{self.base_url}/index.php",
                    {"route": "product/product", "product_id": external_id},
                )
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
                    # The origin is down (El Badr answered 521 sixteen times in
                    # one read): asking the rest would only send more requests
                    # to it. They stay unasked, as the details stage leaves them.
                    out.notes["stopped"] = f"HTTP {status}"
                    break
                continue
            if product_page_id(response.text) == external_id:
                out.seen.add(row.external_id)
            else:
                failed += 1
        if failed:
            out.notes["pages_failed"] = failed
        return out

    # ------------------------------------------------------------------ #
    # Details
    # ------------------------------------------------------------------ #

    #: No last-modified stamp on the card: a hash of it (see the module docstring).
    token_kind = TOKEN_CARD_HASH

    def change_token(self, raw: RawItem) -> str | None:
        return (raw.raw or {}).get("change_token")

    async def fetch_details(self, listing, fetcher) -> dict:
        """The product page, by id: what `parse_product_page` reads from it."""
        external_id = str(listing.external_id or "")
        if not external_id.isdigit():
            raise ValueError(f"{external_id!r} is not an OpenCart product id")
        response = await fetcher.get(
            DETAILS_LABEL,
            f"{self.base_url}/index.php",
            {"route": "product/product", "product_id": external_id},
        )
        if product_page_id(response.text) != external_id:
            raise ValueError(f"the page for product {external_id} is not that product's page")
        return parse_product_page(response.text, self.base_url)

    # ------------------------------------------------------------------ #
    # Cards
    # ------------------------------------------------------------------ #

    def _to_raw(self, card: Node, partition: str, tree: HTMLParser) -> RawItem | None:
        external_id = (card.attributes.get("data-product-id") or "").strip()
        hidden = card.css_first("input[name=product_id]")
        if not external_id and hidden is not None:
            external_id = (hidden.attributes.get("value") or "").strip()
        link = card.css_first(".name a") or card.css_first("a.product-img")
        href = (link.attributes.get("href") or "").strip() if link else ""
        if not external_id.isdigit() or not href:
            return None
        title = link.text(strip=True) or link.attributes.get("title") or None

        price_text, old_text = _prices(card)
        stats = _stats(card)
        labels = [
            text
            for text in (label.text(strip=True) for label in card.css(".product-label"))
            if text and not _PRICE_LABEL.match(text)
        ]

        raw: dict = {"platform": "opencart", "category": partition or None}
        if partition:
            heading = tree.css_first("h1")
            if heading is not None and heading.text(strip=True):
                raw["category_name"] = heading.text(strip=True)
        if old_text and (was := parse_price(old_text)) is not None:
            now = parse_price(price_text)
            if now is None or was > now:
                raw["compare_at_price"] = str(was)
        if stock := stats.get("stock"):
            raw["stock_status"] = stock
        if model := stats.get("model"):
            raw["model"] = model
        if labels:
            raw["labels"] = labels

        images = _image(card, self.base_url)
        raw["change_token"] = card_hash(
            {
                "title": title,
                "price": price_text,
                "old": old_text,
                "image": images[0] if images else None,
                "brand": stats.get("brand"),
                "model": stats.get("model"),
            }
        )
        return RawItem(
            source=self.source_id,
            external_id=external_id,
            source_url=product_url(href, self.base_url, external_id),
            title=title,
            brand=stats.get("brand") or None,
            price_text=price_text,
            # What the card prints beside the price, never assumed; a card
            # printing no currency at all is read as pounds, as on Odoo.
            currency=(currency_of(_currency_text(price_text)) or "EGP") if price_text else None,
            availability_text=self._stock(stats.get("stock"), labels)
            if self.stock_signal
            else None,
            category_hint=partition or None,
            images=images,
            part_number=stats.get("model") if self.model_is_part_number else None,
            raw=raw,
        )

    @staticmethod
    def _stock(status: str | None, labels: list[str]) -> str | None:
        """The availability the card states, or None when it states none."""
        if status:
            folded = status.strip().lower()
            if _DAYS.match(folded):
                return "made to order"  # orderable, shipped in the days stated
            if folded == "coming soon":
                return "arriving soon"  # not in hand yet: never "in stock", never unknown
            return status.strip()
        if any("out of stock" in label.lower() for label in labels):
            return "out of stock"
        return None


# ---------------------------------------------------------------------- #
# Helpers
# ---------------------------------------------------------------------- #


def _partition_key(value: str) -> str:
    """A category key as written: the SEO path without slashes around it, or the id path.

    A whole URL (as the sitemap links it) is cut to its path, and an id-path
    link (`/?path=107_75`, `index.php?route=product/category&path=107_75`) to
    its `path`.
    """
    text = value.strip()
    parts = urlsplit(text)
    if parts.query:
        path = parse_qs(parts.query).get("path")
        if path:
            return path[0]
    if parts.scheme or parts.netloc:
        text = parts.path
    return unquote(text).strip("/")


def _showing(tree: HTMLParser) -> tuple[int, int, int] | None:
    """The pager's "Showing A to B of N", or None when the page has none."""
    results = tree.css_first(".pagination-results")
    text = results.text(separator=" ") if results is not None else ""
    match = _SHOWING.search(text)
    return tuple(int(g) for g in match.groups()) if match else None  # type: ignore[return-value]


def _pager_says_last(showing: tuple[int, int, int] | None, page: int) -> bool:
    """Whether the pager says this page is the last: it shows the last product.

    No pager on page 1 is one page; on a later page it says nothing.
    """
    if showing is None:
        return page == 1
    _first, last, total = showing
    return last >= total


def _prices(card: Node) -> tuple[str | None, str | None]:
    """(the price paid, the struck-through price), as the card prints them."""
    box = card.css_first(".price")
    if box is None:
        return None, None
    new = box.css_first(".price-new")
    old = box.css_first(".price-old")
    normal = box.css_first(".price-normal")
    now = new or normal
    return (
        now.text(strip=True) if now is not None else None,
        old.text(strip=True) if old is not None and new is not None else None,
    )


def _currency_text(price_text: str | None) -> str | None:
    """What the shop printed beside the number: "35,499EGP" -> "EGP", "4,500 L.E" -> "L.E"."""
    if not price_text:
        return None
    rest = re.sub(r"\d[\d,.\s]*\d|\d", " ", price_text, count=1)
    return rest.strip() or None


def _stats(card: Node) -> dict[str, str]:
    """Journal's card stats ("Brand:", "Model:", "Stock:"), keyed by label, lowercase."""
    out: dict[str, str] = {}
    for label in card.css(".stats .stats-label"):
        stat = label.parent
        if stat is None:
            continue
        key = label.text(strip=True).rstrip(":").strip().lower()
        shown = label.text(separator=" ", strip=True)
        value = stat.text(separator=" ", strip=True)
        value = value[len(shown) :].strip() if value.startswith(shown) else value
        if key and value and key not in out:
            out[key] = value
    return out


def _image(card: Node, base_url: str) -> list[str]:
    """The card's first photo, at the largest size its srcset offers."""
    img = card.css_first("img.img-first") or card.css_first("img")
    if img is None:
        return []
    srcset = img.attributes.get("data-srcset") or img.attributes.get("srcset") or ""
    candidates = [part.strip().split(" ")[0] for part in srcset.split(",") if part.strip()]
    src = img.attributes.get("data-src") or img.attributes.get("src") or ""
    best = candidates[-1] if candidates else src
    if not best or best.startswith("data:"):
        best = src if src and not src.startswith("data:") else ""
    return [urljoin(base_url + "/", best)] if best else []


def product_url(href: str, base_url: str, external_id: str) -> str:
    """The product's own address: its SEO keyword at the shop's root, or the route by id.

    A card links the product under the category being browsed; the keyword
    alone is what the product page gives as its `og:url`.
    """
    parts = urlsplit(urljoin(base_url + "/", href))
    segment = parts.path.rstrip("/").rpartition("/")[2]
    base_path = urlsplit(base_url).path.rstrip("/")
    if not segment or segment == "index.php" or parts.path.rstrip("/") == base_path:
        return f"{base_url}/index.php?route=product/product&product_id={external_id}"
    return f"{base_url}/{segment}"


def product_page_id(page_html: str) -> str | None:
    """The product id of a product page's own form (`#product`), not its related products'."""
    tree = HTMLParser(page_html)
    form = tree.css_first("#product")
    field = form.css_first("input[name=product_id]") if form is not None else None
    value = (field.attributes.get("value") or "").strip() if field is not None else ""
    return value or None


def parse_product_page(page_html: str, base_url: str) -> dict:
    """What a Journal 3 product page adds to its card.

    - `description`: the Description tab (`.product-extra-description`, or
      OpenCart's own `#tab-description`), flattened to text;
    - `specs`: its "Name: value" lines and tables, then a Specification tab's
      attribute groups (`#tab-specification`, or a Journal tab of that name);
    - `images`: the gallery's photos after the first, which is the card's, at
      their largest size;
    - `documents` and `videos` linked from the description;
    - `brand`, and the stats Model, SKU, MPN, EAN and UPC as attributes of
      those names (never a part number: shops fill them carelessly).

    A page with no product form is an error, so the listing is retried after
    a backoff rather than marked read with nothing.
    """
    tree = HTMLParser(page_html)
    if tree.css_first("#product") is None:
        raise ValueError("not an OpenCart product page (no #product form)")
    out: dict = {}

    # The tab's own pane: Journal puts other "description" blocks on the page
    # (one shop's "Ask a Question About This Product").
    pane = tree.css_first(
        ".product_tabs .tab-pane.product-extra-description .block-content"
    ) or tree.css_first("#tab-description")
    description_html = pane.html if pane is not None else None
    if text := html_to_text(description_html):
        out["description"] = text
    specs = specs_from_html(description_html)
    for table in _specification_tables(tree):
        for key, value in specs_from_html(table.html).items():
            specs.setdefault(key, value)
    if specs:
        out["specs"] = specs

    if documents := documents_from_html(description_html, base_url):
        out["documents"] = documents[:_MAX_DOCUMENTS]
    if videos := videos_from_html(description_html):
        out["videos"] = videos

    images: list[str] = []
    first: str | None = None
    for slide in tree.css(".product-image .main-image .swiper-slide"):
        img = slide.css_first("img")
        src = (
            (img.attributes.get("data-largeimg") or img.attributes.get("src") or "") if img else ""
        )
        url = urljoin(base_url + "/", src) if src and not src.startswith("data:") else ""
        if not url:
            continue
        if slide.attributes.get("data-index") == "0":
            first = url  # the card's photo; a looping gallery repeats it
            continue
        if url not in images:
            images.append(url)
    images = [url for url in images if url != first]
    if images:
        out["images"] = images[:_MAX_GALLERY]

    stats = _page_stats(tree)
    if brand := stats.get("brand"):
        out["brand"] = brand
    for key in _PAGE_STATS:
        if value := stats.get(key):
            out[key] = value
    return out


def _specification_tables(tree: HTMLParser) -> list[Node]:
    """OpenCart's Specification tab: its attribute-group tables."""
    panes = list(tree.css("#tab-specification"))
    titles = {
        (link.attributes.get("href") or "").lstrip("#"): link.text(strip=True).lower()
        for link in tree.css(".product_tabs .nav-tabs a")
    }
    for pane in tree.css(".product_tabs .tab-pane"):
        if titles.get(pane.attributes.get("id") or "") in ("specification", "specifications"):
            panes.append(pane)
    return [table for pane in panes for table in pane.css("table")]


def _page_stats(tree: HTMLParser) -> dict[str, str]:
    """The product page's stats ("Brand:", "Model:", "MPN:"), keyed by label, lowercase."""
    out: dict[str, str] = {}
    box = tree.css_first(".product-info .product-stats") or tree.css_first(".product-stats")
    for item in box.css("li") if box is not None else []:
        label = item.css_first("b")
        if label is None:
            continue
        key = label.text(strip=True).rstrip(":").strip().lower()
        value = item.text(separator=" ", strip=True)[len(label.text(strip=True)) :].strip()
        if key and value and key not in out:
            out[key] = value
    return out


def category_tree(sitemap_html: str) -> list[CategoryNode]:
    """Every category the shop's sitemap page (`route=information/sitemap`) lists, in its order.

    For authoring a crosswalk's `partitions`: sweep the leaves (`leaf`), since
    a parent's page repeats its children's products.
    """
    tree = HTMLParser(sitemap_html)
    root = tree.css_first("#information-sitemap") or tree.css_first("#content")
    top = root.css_first("ul") if root is not None else None
    out: list[CategoryNode] = []

    def walk(ul: Node, parent: str | None) -> None:
        for li in ul.iter():
            if li.tag != "li":
                continue
            link = li.css_first("a")
            if link is None or not link.attributes.get("href"):
                continue
            key = _partition_key(link.attributes["href"])
            subs = [child for child in li.iter() if child.tag == "ul"]
            out.append(CategoryNode(key, link.text(strip=True), parent, leaf=not subs))
            for sub in subs:
                walk(sub, key)

    if top is not None:
        walk(top, None)
    return out


def sitemap_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/index.php?route=information/sitemap"


async def _print_categories(base_url: str) -> None:
    """Print a shop's categories as a crosswalk's `partitions`, leaves first.

    `python -m worker.sources.opencart https://shop.example` — one request (and
    robots.txt), through the crawler's own client, as the identity SITE_URL and
    the environment give.
    """
    from worker.identity import MAKHZANBOT, identity_for, using_identity

    with using_identity(identity_for(MAKHZANBOT)):
        async with make_client() as client:
            html = await get_text(client, sitemap_url(base_url))
    nodes = category_tree(html)
    names = {node.key: node.name for node in nodes}
    print("partitions = [")
    for node in nodes:
        if node.leaf:
            parent = f"  ({names.get(node.parent, node.parent)})" if node.parent else ""
            print(f'  "{node.key}",  # {node.name}{parent}')
    print("]")
    print(f"# parents, not swept: {', '.join(n.name for n in nodes if not n.leaf) or 'none'}")


if __name__ == "__main__":
    import asyncio
    import sys

    asyncio.run(_print_categories(sys.argv[1]))
