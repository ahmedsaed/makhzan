# A listing's condition: used stock is its own product

**Status:** proposed · **Decided:** 2026-12-14 · **See also:** `packages/schemas/makhzan_schemas/condition.py`,
`makhzan_schemas/grouping.py`, CLAUDE.md ("A listing's condition"), decision 0004

## The problem

Some shops sell used, refurbished or open-box stock beside new. Until now a listing had no
condition. A used graphics card titled like a new one could join the new card's product, and
its lower price then read as the lowest price of a new card: wrong on every surface (the
result row, the product page, the API, an assistant quoting makhzan). The existing
`skip_categories` setting keeps a shop's used categories out entirely. That works only where a
shop files used stock under its own category, and it hides the stock rather than listing it.

## The decision

1. **Every listing has a condition** from a fixed vocabulary: `new`, `used`, `refurbished`,
   `open_box` (`makhzan_schemas.condition.Condition`). The default is `new`. The migration
   gives every existing listing and product `new`.
2. **The shop's configuration decides it, not a guess across shops.** A crosswalk's
   `[condition]` table can say the whole shop is used (`default`), name used categories
   (`categories`), name product attribute values (`attributes`, e.g. a WooCommerce
   "Condition: Pre-Owned"), and add title rules (`title_rules`). They are tried in that order:
   the product's own attribute, then its category, then the shop's title rules, then a short
   list of built-in title words ("used", "pre-owned", "refurbished", "open box", "مستعمل",
   ...), then the default. A shop turns the built-in words off with `title_words = false`. A
   listing offered in several conditions takes the least new one, because its lowest price is
   likely the used one.
3. **Listings of different conditions are never one product.** Grouping treats a difference
   in condition like the same shop's two listings: identifier keys carry the condition
   (`mpn:X@used`), title clusters never join across it, a person's must-merge ruling across it
   is reported as blocked ("condition: ..."), and an AI pair across it is refused and never
   generated as a candidate. A product's condition is its listings'.
4. **Search shows new products by default** on the website and over MCP, with a "N more used"
   link (website) and a `condition` argument and reported filter (MCP). `condition=all`
   shows every condition, and `condition=used` (or another) shows only that one. The REST
   endpoint defaults to `new` too. Similar products keep to the product's condition, and the
   home page shows only new products.
5. **Anything not new carries a badge** ("Used", "Refurbished", "Open box") under the title
   in result rows and cards, on the product page and on each offer row. The API and MCP
   return `condition` on every hit, product and offer.

## Why its own product, not an offer marked used

The other way was to keep one product per item and mark offers as used, with prices computed
from new offers only. That needs every price, count, sort, facet and summary to filter by
condition: `min_price`, `supplier_count`, the price filter, sort by price, the search
document, the "N shops" badge and price history. Each one missed means a used price shown as
a new product's. Separate products need one rule in grouping, and everything computed per
product is right by construction. The cost is that a new product's page does not show that
the same item is also sold used. An "also available used" link is a follow-up.

## Why new only by default

A visitor comparing prices expects new stock unless they ask otherwise. Showing used results
mixed in, even with a badge, would put a used price at the top of every sort by price. The
count of what the default hides is shown, as for the in-stock and checked-recently defaults,
so used stock is one click away.

## The built-in title words

They apply to every shop, so the first deploy marks a few hundred existing listings as not
new: on the 2026-11-25 catalogue, 543 of 65,324 active listings (512 at one shop whose
second-hand fans say "(USED LIKE NEW)", the rest spread over five shops; 9 refurbished, 1
open box). No false positives were found after the vetoes for "used for", "used to", "used
in" and similar. A shop where the words misfire turns them off with `title_words = false`.

## Arabic

The vocabulary keeps an Arabic label for each condition (`LABELS`), for when the site gets
Arabic text. The interface shows the English label only, under DESIGN.md C4 ("no Arabic
interface text"). The owner may decide otherwise.

## What it does not do

- It does not read descriptions: words like "tested" or "like new" there are unreliable.
- Adapters that see no product attributes during a sweep (WooCommerce from HTML, Odoo,
  OpenCart, Wix) decide by category and title only.
- A shop whose categories decide the condition and whose pass names no category (a
  whole-shop pass) keeps the stored condition, as it keeps the stored category.
