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
   ...) where the shop opts in with `title_words = true`, then the default. A
   listing offered in several conditions takes the least new one, because its lowest price is
   likely the used one.
3. **Listings of different conditions are never one product.** Grouping treats a difference
   in condition like the same shop's two listings: identifier keys carry the condition
   (`mpn:X@used`), title clusters never join across it, a person's must-merge ruling across it
   is reported as blocked ("condition: ..."), and an AI pair across it is refused and never
   generated as a candidate. A product's condition is its listings'.
4. **Search shows every condition by default**, on the website, over REST and over MCP
   (changed 2026-12-16, below). The filters panel lists every condition with its count, and
   `condition=new` (or `used`, `refurbished`, `open_box`) shows only that one. Similar
   products keep to the product's condition, and the home page shows only new products.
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

## Why every condition by default

The first version showed new products only, with a "N more used" link, so that a used price
would not lead a sort by price. The owner changed it on 2026-12-16: some visitors look for
used stock, and the panel's single "New only" box never said that used was there to pick.
Nothing is hidden now: used stock carries its badge in the results, and one choice in the
panel leaves only new. The accepted cost is that a used item can lead a sort by price.

## The built-in title words: only where a shop opts in

A listing is marked used, refurbished or open box only when its shop exposes it (owner,
2026-12-15). Structured data the shop publishes, a product attribute, a category or a
shop-wide default, is always read. Titles are read only at a shop seen to state the
condition in its titles, which opts in with `title_words = true`; everywhere else they
are not read, and a shop without a `[condition]` table has every listing new.

Measured before the decision, on the 2026-11-25 catalogue: applied to every shop the words
would have marked 543 of 65,324 active listings as not new (512 at one shop whose
second-hand fans say "(USED LIKE NEW)", the rest spread over five shops; 9 refurbished, 1
open box), with no false positives found after the vetoes for "used for", "used to", "used
in" and similar. Precise, but a shop that writes "used" once in a title has not told us
how it marks condition; opting in shop by shop keeps the fact the shop's. So the first
deploy changes no existing listing: every one stays new until its shop's crosswalk says
otherwise.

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
