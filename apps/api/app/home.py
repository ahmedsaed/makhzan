"""The homepage's product rows: what changed this week, and three category shelves.

Every row is a list of search hits (the same dict a `/search` hit is, built by
`makhzan_schemas.search.build_product_document` and cut to
`DISPLAYED_ATTRIBUTES`), so the site renders them with its ordinary card. Each
row applies the site's defaults itself (in stock, checked within
`STALE_AFTER_DAYS`, new, listed, an offer from a shop that is shown) and the per-shop
cap, so no shop fills a row on its own.

**The change rows** read `price_observations`, makhzan's own record of every
price and stock change, over the `WINDOW` (7 days) up to makhzan's latest
reading. The window ends at that reading rather than at the clock so that a
paused crawl, or a restored backup, does not empty the rows; with the daily
crawl running the two are the same day.

- **Lower prices** (`price_drop`): the product's lowest in-stock price now is
  at least `DROP_SHARE` (5%) and at least `DROP_EGP` (EGP 1) below its lowest
  in-stock price just before, and the offer setting it now was itself read
  cheaper within the window. A cheaper offer that merely joined, or came back
  into stock, is not a price drop.
- **Back in stock** (`back_in_stock`): an offer read in stock within the window
  after at least `BACK_AFTER_OUT` (3 days) out of stock (archived counts as
  out), still in stock, and no other offer of the product was in stock when it
  came back. Three days because a listing is read at most once a day: an "out"
  that the next day's read contradicts is far more often a reading artefact
  than a restock (on 24-25 November 2026 one shop's first crawl read 2,055
  listings out of stock and the next day's in stock, every one within 30 hours).
- **Newly listed** (`new`): the product's first appearance in makhzan, which
  is the earliest `first_seen_at` of every listing ever filed on it or on a
  product merged into it, archived and hidden ones included, falls in the
  window, and the listing that made it new is not
  - from a shop's first crawl (within `FIRST_CRAWL_GRACE`, 14 days, of the
    shop's first listing): a new shop's whole catalogue is new to makhzan, not
    new in the shop. The 8 December 2026 bulk (384 of 385 sampled "new" products,
    nine shops) was this: seven computer-hardware shops and the listing of four
    more were added on 7 December, their catalogues replayed into the database,
    and their first observations written by the next morning's crawl;
  - a re-creation: the same shop listed the same page (`source_url`) or the
    same title before (a shop that re-keys a product makes a new listing, and
    so a new product, though nothing new is for sale);
  - nor is the product a split-off or a revival (`product_events`), whose
    offers were already listed.

**The shelves** are categories chosen by rule, never by hand: a leaf category
qualifies when its in-stock, recently checked products have in-stock offers
from at least `SHELF_MIN_SHOPS` shops and fill at least `SHELF_MIN_FILL` cards
after the per-shop cap. Departments take turns by ISO week, and within each
department its qualifying categories do too (`choose_shelves`), so the choice
is deterministic for a week and nobody picks it.

All of it is cached in process for `CACHE_SECONDS`: the inputs change once a
day, with the crawl.
"""

from __future__ import annotations

import time
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from makhzan_schemas.freshness import fresh_since
from makhzan_schemas.models import Category, Listing, Product, Supplier
from makhzan_schemas.search import (
    DISPLAYED_ATTRIBUTES,
    ancestry,
    build_product_document,
    category_ref,
)
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

WINDOW = timedelta(days=7)
DROP_SHARE = Decimal("0.05")
DROP_EGP = Decimal("1")
BACK_AFTER_OUT = timedelta(days=3)
FIRST_CRAWL_GRACE = timedelta(days=14)
#: No shop has more than this many products in one row.
PER_SHOP = 2
SHELF_MIN_SHOPS = 3
SHELF_MIN_FILL = 6
CACHE_SECONDS = 3600

KINDS = ("price_drop", "back_in_stock", "new")

# --------------------------------------------------------------------------- #
# SQL
# --------------------------------------------------------------------------- #

#: A listing the site may show as an offer (`Listing.is_public()`).
_PUBLIC = (
    "{l}.status = 'ACTIVE' AND {l}.source NOT IN (SELECT source_id FROM sources WHERE NOT listed)"
)

#: What every row shows, as search shows by default: listed, in stock, fresh,
#: new (makhzan_schemas.condition), and offered by a shop that is shown.
_SHOWN = f"""
    p.merged_into IS NULL AND p.delisted_at IS NULL AND p.in_stock AND p.condition = 'new'
    AND p.last_verified_at > :fresh_since
    AND EXISTS (SELECT 1 FROM listings pl WHERE pl.product_id = p.id AND {_PUBLIC.format(l="pl")})
"""

_PRICE_DROP = f"""
WITH latest AS (
    SELECT DISTINCT ON (o.listing_id) o.*
    FROM price_observations o
    WHERE o.observed_at > :since AND o.observed_at <= :until
    ORDER BY o.listing_id, o.observed_at DESC
)
SELECT p.id AS product_id, l.supplier_id, c.observed_at AS at
FROM products p
JOIN listings l ON l.id = p.min_price_listing_id AND {_PUBLIC.format(l="l")}
JOIN latest c ON c.listing_id = l.id
-- the offer's own previous reading: it was dearer
JOIN LATERAL (
    SELECT x.price FROM price_observations x
    WHERE x.listing_id = c.listing_id AND x.observed_at < c.observed_at
    ORDER BY x.observed_at DESC LIMIT 1
) prev ON true
-- the product's lowest in-stock price just before that reading
JOIN LATERAL (
    SELECT min(y.price) AS price
    FROM listings m
    JOIN LATERAL (
        SELECT z.price, z.in_stock, z.available FROM price_observations z
        WHERE z.listing_id = m.id AND z.observed_at < c.observed_at
        ORDER BY z.observed_at DESC LIMIT 1
    ) y ON true
    WHERE m.product_id = p.id AND {_PUBLIC.format(l="m")}
      AND y.in_stock AND y.available AND y.price IS NOT NULL
) before ON true
WHERE {_SHOWN}
  AND p.min_price IS NOT NULL
  -- still the offer's latest reading, and still what it costs
  AND NOT EXISTS (
      SELECT 1 FROM price_observations nx
      WHERE nx.listing_id = c.listing_id AND nx.observed_at > c.observed_at
  )
  AND c.in_stock AND c.available AND c.price IS NOT NULL
  AND prev.price > c.price
  AND before.price - p.min_price >= greatest(:drop_egp, before.price * :drop_share)
ORDER BY c.observed_at DESC, p.id
"""

_BACK_IN_STOCK = f"""
WITH steps AS (
    SELECT o.listing_id, o.observed_at, o.in_stock,
           lag(o.in_stock) OVER (PARTITION BY o.listing_id ORDER BY o.observed_at) AS was_in
    FROM price_observations o
    WHERE o.observed_at <= :until
      AND o.listing_id IN (
          SELECT listing_id FROM price_observations
          WHERE observed_at > :since AND observed_at <= :until
      )
),
back AS (
    -- each offer's latest return to stock in the window
    SELECT DISTINCT ON (s.listing_id) s.listing_id, s.observed_at
    FROM steps s
    WHERE s.observed_at > :since AND s.in_stock AND s.was_in = false
    ORDER BY s.listing_id, s.observed_at DESC
)
SELECT p.id AS product_id, l.supplier_id, b.observed_at AS at
FROM back b
JOIN listings l ON l.id = b.listing_id AND {_PUBLIC.format(l="l")}
JOIN products p ON p.id = l.product_id
-- when the out-of-stock stretch it came back from began
JOIN LATERAL (
    SELECT min(z.observed_at) AS since FROM price_observations z
    WHERE z.listing_id = b.listing_id AND z.observed_at < b.observed_at
      AND z.observed_at > coalesce((
          SELECT max(i.observed_at) FROM price_observations i
          WHERE i.listing_id = b.listing_id AND i.observed_at < b.observed_at AND i.in_stock
      ), '-infinity')
) out ON true
WHERE {_SHOWN}
  AND b.observed_at - out.since >= :back_after
  -- still in stock: nothing read since says otherwise
  AND NOT EXISTS (
      SELECT 1 FROM price_observations nx
      WHERE nx.listing_id = b.listing_id AND nx.observed_at > b.observed_at AND NOT nx.in_stock
  )
  -- the product itself was out: no other offer was in stock when this one came back
  AND NOT EXISTS (
      SELECT 1 FROM listings m
      JOIN LATERAL (
          SELECT y.in_stock FROM price_observations y
          WHERE y.listing_id = m.id AND y.observed_at < b.observed_at
          ORDER BY y.observed_at DESC LIMIT 1
      ) y ON true
      WHERE m.product_id = p.id AND m.id <> l.id AND {_PUBLIC.format(l="m")} AND y.in_stock
  )
ORDER BY b.observed_at DESC, p.id
"""

_NEW = f"""
WITH candidate AS (
    -- the listings first seen in the window (ix_listing_first_seen), each under
    -- its product's family: the product it was merged into, if any
    SELECT coalesce(cp.merged_into, cp.id) AS product_id, cl.id AS listing_id,
           cl.first_seen_at, cl.source, cl.supplier_id, cl.source_url, cl.title_en
    FROM listings cl JOIN products cp ON cp.id = cl.product_id
    WHERE cl.first_seen_at > :since AND cl.first_seen_at <= :until
),
first AS (
    -- a family's first listing ever, if it is one of the candidates: no listing
    -- filed on the product, or on one merged into it, came before it
    SELECT DISTINCT ON (c.product_id) c.*
    FROM candidate c
    WHERE NOT EXISTS (
        SELECT 1 FROM listings e JOIN products q ON q.id = e.product_id
        WHERE q.id = c.product_id AND q.merged_into IS NULL
          AND (e.first_seen_at, e.id) < (c.first_seen_at, c.listing_id)
    )
      AND NOT EXISTS (
        SELECT 1 FROM products q JOIN listings e ON e.product_id = q.id
        WHERE q.merged_into = c.product_id
          AND (e.first_seen_at, e.id) < (c.first_seen_at, c.listing_id)
    )
    ORDER BY c.product_id, c.first_seen_at, c.listing_id
)
SELECT p.id AS product_id, f.supplier_id, f.first_seen_at AS at
FROM first f
JOIN products p ON p.id = f.product_id
WHERE {_SHOWN}
  AND f.source NOT IN (SELECT source_id FROM sources WHERE NOT listed)
  -- not the shop's first crawl (ix_listing_source_first_seen)
  AND f.first_seen_at >= (
      SELECT min(s.first_seen_at) FROM listings s WHERE s.source = f.source
  ) + :grace
  -- not a split-off or a revival: their offers were listed already
  AND NOT EXISTS (
      SELECT 1 FROM product_events e
      WHERE (e.kind = 'SPLIT' AND e.other_id = p.id) OR (e.kind = 'REVIVED' AND e.product_id = p.id)
  )
  -- not a re-creation: the shop listed this page, or this title, before
  -- (ix_listing_supplier_url, ix_listing_supplier_title)
  AND NOT EXISTS (
      SELECT 1 FROM listings o
      WHERE o.supplier_id = f.supplier_id AND o.source_url = f.source_url
        AND o.id <> f.listing_id AND o.first_seen_at < f.first_seen_at
  )
  AND NOT EXISTS (
      SELECT 1 FROM listings o
      WHERE o.supplier_id = f.supplier_id AND lower(o.title_en) = lower(f.title_en)
        AND o.id <> f.listing_id AND o.first_seen_at < f.first_seen_at
  )
ORDER BY f.first_seen_at DESC, p.id
"""

_QUERIES = {"price_drop": _PRICE_DROP, "back_in_stock": _BACK_IN_STOCK, "new": _NEW}

#: Each shown product with its category and the shop its card's price is from.
_SHELF_PRODUCTS = f"""
SELECT p.id AS product_id, p.category_id,
       coalesce(p.min_price_supplier_id, (
           SELECT l.supplier_id FROM listings l
           WHERE l.product_id = p.id AND {_PUBLIC.format(l="l")}
           ORDER BY l.id LIMIT 1
       )) AS supplier_id
FROM products p
WHERE {_SHOWN} AND p.category_id IS NOT NULL
"""

#: How many shops have an in-stock offer on each category's shown products.
_SHELF_SHOPS = f"""
SELECT p.category_id, count(DISTINCT l.supplier_id) AS shops
FROM products p
JOIN listings l ON l.product_id = p.id AND {_PUBLIC.format(l="l")} AND l.stock_signal = 'IN_STOCK'
WHERE {_SHOWN} AND p.category_id IS NOT NULL
GROUP BY p.category_id
"""

#: One shelf's products, in a fixed order: with a photo first, then the most
#: shops, then the most recently changed.
_SHELF = f"""
SELECT p.id AS product_id,
       coalesce(p.min_price_supplier_id, (
           SELECT l.supplier_id FROM listings l
           WHERE l.product_id = p.id AND {_PUBLIC.format(l="l")}
           ORDER BY l.id LIMIT 1
       )) AS supplier_id
FROM products p
WHERE {_SHOWN} AND p.category_id = :category_id
ORDER BY (p.image IS NULL), p.supplier_count DESC, p.content_changed_at DESC, p.id
LIMIT 500
"""


# --------------------------------------------------------------------------- #
# Rules in Python
# --------------------------------------------------------------------------- #


def cap_per_shop(
    rows: list[tuple[uuid.UUID, uuid.UUID | None]], per_shop: int, limit: int
) -> list[uuid.UUID]:
    """Product ids in order, at most `per_shop` from any one shop, up to `limit`,
    each once. A row is (product id, the shop it is counted against)."""
    taken: Counter = Counter()
    seen: set[uuid.UUID] = set()
    out: list[uuid.UUID] = []
    for product_id, shop in rows:
        if len(out) >= limit:
            break
        if product_id in seen or (shop is not None and taken[shop] >= per_shop):
            continue
        seen.add(product_id)
        if shop is not None:
            taken[shop] += 1
        out.append(product_id)
    return out


def shelf_fill(shops: list[uuid.UUID | None], per_shop: int = PER_SHOP) -> int:
    """How many cards a shelf of products from these shops can fill after the cap."""
    counts = Counter(shops)
    return sum(n if shop is None else min(n, per_shop) for shop, n in counts.items())


def week_number(day: date) -> int:
    """Weeks since the ISO week of 1970-01-01, so consecutive ISO weeks differ by
    one across a year's end too."""
    monday = day - timedelta(days=day.isoweekday() - 1)
    return (monday - date(1969, 12, 29)).days // 7


@dataclass(frozen=True)
class ShelfCandidate:
    ref: str
    domain: str


def choose_shelves(candidates: list[ShelfCandidate], day: date, count: int = 3) -> list[str]:
    """`count` qualifying categories, each from a different department, for the
    ISO week of `day`.

    Departments in alphabetical order take turns: week n starts at department
    n mod D and takes the next `count`. Within a department its categories
    (by ref) take turns the same way, so each one comes round in time. Fewer
    departments than `count` means fewer shelves, never two from one."""
    by_domain: dict[str, list[str]] = {}
    for c in sorted(candidates, key=lambda c: c.ref):
        by_domain.setdefault(c.domain, []).append(c.ref)
    domains = sorted(by_domain)
    if not domains:
        return []
    n = week_number(day)
    picked = []
    for i in range(min(count, len(domains))):
        refs = by_domain[domains[(n + i) % len(domains)]]
        picked.append(refs[n % len(refs)])
    return picked


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #


async def window(session: AsyncSession) -> tuple[datetime, datetime]:
    """(since, until): the `WINDOW` up to makhzan's latest reading."""
    latest = await session.scalar(text("SELECT max(observed_at) FROM price_observations"))
    now = datetime.now(UTC)
    until = min(latest, now) if latest else now
    return until - WINDOW, until


def _fresh_since() -> datetime:
    return datetime.fromtimestamp(fresh_since(), UTC)


async def change_rows(
    session: AsyncSession, kind: str, since: datetime, until: datetime
) -> list[tuple[uuid.UUID, uuid.UUID | None]]:
    """(product id, shop) for each product with a change of `kind`, newest first."""
    params = {"since": since, "until": until, "fresh_since": _fresh_since()}
    if kind == "price_drop":
        params |= {"drop_share": DROP_SHARE, "drop_egp": DROP_EGP}
    elif kind == "back_in_stock":
        params |= {"back_after": BACK_AFTER_OUT}
    else:
        params |= {"grace": FIRST_CRAWL_GRACE}
    result = await session.execute(text(_QUERIES[kind]), params)
    return [(row.product_id, row.supplier_id) for row in result]


async def hits(session: AsyncSession, ids: list[uuid.UUID]) -> list[dict]:
    """Search hits for these products, in this order: what `/search` returns for
    each, built the way the index builds its documents (worker.indexer)."""
    if not ids:
        return []
    rows = (
        await session.execute(
            select(Product, Category)
            .outerjoin(Category, Category.id == Product.category_id)
            .where(Product.id.in_(ids))
        )
    ).all()
    tree = {
        cat.id: (category_ref(cat.domain, cat.slug), cat.parent_id)
        for cat in (await session.execute(select(Category))).scalars()
    }
    slugs: dict[uuid.UUID, set[str]] = {}
    for product_id, slug in await session.execute(
        select(Listing.product_id, Supplier.slug)
        .join(Supplier, Supplier.id == Listing.supplier_id)
        .where(Listing.is_public(), Listing.product_id.in_(ids))
    ):
        slugs.setdefault(product_id, set()).add(slug)
    shops = {
        shop.id: {"slug": shop.slug, "name": shop.name}
        for shop in (await session.execute(select(Supplier))).scalars()
    }
    docs = {}
    for product, cat in rows:
        doc = build_product_document(
            product,
            cat.slug if cat else None,
            cat.name_en if cat else None,
            cat.domain if cat else None,
            list(slugs.get(product.id, ())),
            ancestry(cat.id, tree) if cat else [],
            shops.get(product.image_supplier_id),
            shops.get(product.min_price_supplier_id),
        )
        docs[product.id] = {key: doc[key] for key in DISPLAYED_ATTRIBUTES}
    return [docs[i] for i in ids if i in docs]


async def changes(session: AsyncSession, kind: str, limit: int) -> dict:
    since, until = await window(session)
    rows = await change_rows(session, kind, since, until)
    ids = cap_per_shop(rows, PER_SHOP, limit)
    return {
        "kind": kind,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "hits": await hits(session, ids),
    }


async def shelf_candidates(session: AsyncSession) -> list[ShelfCandidate]:
    """Every category that qualifies for a shelf this week."""
    params = {"fresh_since": _fresh_since()}
    shops = {
        row.category_id: row.shops for row in await session.execute(text(_SHELF_SHOPS), params)
    }
    members: dict[uuid.UUID, list] = {}
    for row in await session.execute(text(_SHELF_PRODUCTS), params):
        members.setdefault(row.category_id, []).append(row.supplier_id)
    qualifying = [
        cid
        for cid, owners in members.items()
        if shops.get(cid, 0) >= SHELF_MIN_SHOPS and shelf_fill(owners) >= SHELF_MIN_FILL
    ]
    if not qualifying:
        return []
    cats = (await session.execute(select(Category).where(Category.id.in_(qualifying)))).scalars()
    return [ShelfCandidate(category_ref(c.domain, c.slug), c.domain) for c in cats]


async def shelves(session: AsyncSession, day: date, count: int, limit: int) -> dict:
    picked = choose_shelves(await shelf_candidates(session), day, count)
    out = []
    for ref in picked:
        domain, slug = ref.split(":", 1)
        cat = await session.scalar(
            select(Category).where(Category.domain == domain, Category.slug == slug)
        )
        rows = await session.execute(
            text(_SHELF), {"category_id": cat.id, "fresh_since": _fresh_since()}
        )
        ids = cap_per_shop([(r.product_id, r.supplier_id) for r in rows], PER_SHOP, limit)
        out.append(
            {"ref": ref, "name": cat.name_en, "domain": domain, "hits": await hits(session, ids)}
        )
    year, week, _ = day.isocalendar()
    return {"week": f"{year}-W{week:02d}", "shelves": out}


# --------------------------------------------------------------------------- #
# Cache
# --------------------------------------------------------------------------- #

_cache: dict[tuple, tuple[float, dict]] = {}


def cached(key: tuple) -> dict | None:
    hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    return None


def remember(key: tuple, value: dict) -> dict:
    _cache[key] = (time.monotonic() + CACHE_SECONDS, value)
    return value


def clear_cache() -> None:
    _cache.clear()
