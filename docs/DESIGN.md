# Design: layout, style and rules

Settled 2026-11-06 and the reference `apps/web` is built against. It replaces the
September 2026 design (oxblood "Ledger/Souk" language, bilingual), which is in git
history. The data, research and alternatives behind every decision here are in the
private configuration repository (`docs/design/2026-11-layout-mocks/`), because the
mocks use real supplier names.

Visual references (private canvases):

- Layout directions A–D and the trade alternatives: https://claude.ai/artifact/L7EjzecZEk6sGRi2iTGYe7
- Styling, rounds 1–2 and the final light/dark palette: https://claude.ai/artifact/Q7ZSundQ9GhK81kzcY7f8C
- Page structure, and the page designs as they are drawn: https://claude.ai/artifact/LJR2GyNiMAYd2MnYsTZcWT

Where this document and a mock disagree, this document wins; fix the mock.

## What the data says, and what follows

Measured on 60.9k active listings (November 2026).

| Fact | Consequence |
|---|---|
| 98.6% of products have one shop; 1.4% have 2–7 (since AI matching went live on 2026-11-19, about 5.6% have 2 or more) | A parts search engine that hands off to a shop, and only sometimes a comparison. The product page is designed for one offer; comparison appears only with 2+ shops. Being sold by several shops is rare, so it is a badge and a filter. |
| 41% of listings are out of stock | Out of stock is **hidden by default**, and the count of hidden items is always shown. |
| A large share of listings are weeks or months old (two shops cannot be reached) | Freshness is shown everywhere and gets louder with age (rule F2). Results hide products not checked in over 45 days by default, with the count shown, like out of stock (C2b). |
| Arabic titles 0.1%, Arabic descriptions 3% | **English only.** Arabic search queries keep working; the Arabic interface is gone. |
| Images on 99% of listings, 21% with several; descriptions on 41%, median ~900 chars | Photos can lead, inside a white frame. Descriptions come after makhzan's own facts and the way to the shop, clamped to 25 lines behind Read more. |
| No structured specs until November 2026; brand on 2%; part numbers on 15% | Since the enrichment, about 1,000 listings carry specs from their shop and about 5,400 datasheet links: shown when present, never as an empty table. No brand filter (brand is known on about a tenth of listings). Part numbers matter to ranking, not as a field. |
| Titles: median 38 characters, p90 67, p99 103 | Two-line titles everywhere; grid cards allow three. |
| Prices EGP 5 (p10) to 39,000 (p99); unit of sale recorded only where a shop states a minimum order (Phase 2) | "From EGP X" for ranges; a price reads "each" only beside a stated minimum (C3), never otherwise. |
| 17 departments, very uneven (three hold 88% of products) | Departments are listed by size and each says what's inside; never equal tiles of names. |
| Shops' contact details: listed by hand from where each shop's details are published (its site, its Facebook, its Google Maps listing; `sources.toml`) or read by the crawler from its JSON-LD; few shops have them yet, and none has a logo | The shop page shows what is known with where and when it was read, and names what is still missing; a product page offers WhatsApp or a call only for a shop that publishes one. |
| Offers per product exceed shops per product | One shop can list several variants of one product. |

## How aggregators do it (research, November 2026)

- Consumer comparison sites (idealo, Geizhals) open a product page of offers; parts
  search engines (Octopart, Findchips) link offers straight to distributors. makhzan
  always opens the product page: that is where the freshness warning lives.
- Geizhals splits a product family into variant cards, each with its own offers.
  makhzan keeps all variants in one list for now (rule P3) and designs rows so variant
  headers can wrap them later.
- Geizhals opens results with "Top categories" for the query. makhzan does too.
- McMaster-Carr names categories by what they do and shows each as a photo of one
  iconic object. makhzan's department tiles follow it; inside a department its own
  line icons, an object per group and a symbol per category, do the same job.
- "Last checked" is the timestamp that matters; show it relative, and tell people to
  confirm on the shop's site.

## Pages

```
/                               Home: search and examples, departments, product rows (this week's changes, sold by several shops, category shelves), the shops, how it works
├── /search?q=…                 Results (list or grid), top categories, filters
│   └── /products/{id}-{slug}   Product: one shop, or several (offers list)
│       └── shop's own page ↗   the only exit
├── /departments                All 18 departments as a directory: each with its categories as links
│   └── /departments/{department}         The department's tree beside its products
│       └── /departments/{department}/{category}   the same page, narrowed (a group or a category)
├── /shops                      Every shop: products, in stock, last checked (cards on desktop)
│   └── /shops/{shop}           Freshness, what they carry, its products as scoped results
├── /how-we-crawl               The crawling policy, written for suppliers, and what the crawler did (#activity)
├── /how-we-use-ai              The one job AI does (product matching): what the models see, what overrules them, limits
├── /for-suppliers              Remove, add or correct a shop (requests, by email)
├── /about                      What makhzan is, how it works, who pays, who runs it; live product and shop counts
├── /faq                        Questions in groups, as <details> with linkable ids (/faq#price-differs); FAQPage JSON-LD
├── /contact                    Which way reaches us for what: report, For suppliers, crawler@ for data, hello@ for the rest
├── /privacy                    What makhzan keeps about visitors, why and for how long (PDPL, Law 151 of 2020)
└── /terms                      Terms of use, with "Last updated"

Everywhere: header (logo, search, Departments, Shops), footer (the logo with "Made by
Merope" under it; three labelled groups, built from the article registry: makhzan, For
shops, Legal; then the theme toggle), 404 and error
pages.
```

**One search box per screen.** The header's field is the only one, except on the home
page, which leads with its own large field and leaves the header without one. Shop and
department pages once had a second field of their own under the header's; two boxes ask
the visitor to choose between them.

**A new search keeps where you are** (`lib/search-scope.ts`, `lib/filters.ts`). What the
page is narrowed to — a shop, a department, a category, or a category at a shop — is the
search's scope. The placeholder says where the search will look ("Search in Bearings",
"Search in Integrated Circuits at Shop A"; "Part number or name" when nothing narrows it).
The scope and the standing filters — In stock, Checked recently, 2+ shops, the sort — are
the filters panel's controls in their current state (below), every one of them part of the
header's form, so a new search typed in the field keeps them unless the visitor changes them
in the panel: picking a wider place in its category tree ("All departments", or the
department above a category) or unticking the shop is how a search goes wider.
The price range and the page belonged to the last results: the page is never carried, and
with JavaScript a price the visitor did not just set in the panel is left behind when they
type new words and press Enter (without JavaScript it is kept). A search from the Resistors
page once searched all of Electronics, and one from a filtered /search kept only the query.
The scope was a chip beside the field with a ✕ until December 2026; the panel replaced it.

**It stays where you are, too** (the owner's decision, December 2026; `searchTarget` in
`lib/filters.ts`). With JavaScript, Enter in the field, Show results and closing the panel
go to the page the visitor is on when that page can show the result: a department, group or
category page takes `q` and the filters on its own path (`/departments/tools/calipers?q=…`),
and a place picked in the panel inside a department goes to that place's page; a shop's page
takes `q` and a category (`/shops/{shop}?q=…&category=…`) while the shop stays ticked.
Anything else (no place, a shop unticked, a shop with a department picked) goes to /search.
No new indexed URLs: a department page's canonical is its bare path, whatever the query
string. Without JavaScript the form submits to its action, /search, which is fine; the
picker's `place` is turned into `domain` or `category` there by a redirect, so the URL
contract is unchanged.

The field is the layout's `@search` slot, rendered on the server by the page's own route
under `app/(site)/@search` from its params and the names the page already fetches, so the
placeholder and the badge are in the HTML. `@search/[...rest]` gives every other page the
plain field, without the filter button, so moving from a shop's page to /about inside the
site drops the shop's scope.

**Filters live in one place** (the owner's decision, December 2026;
`components/filters-panel.tsx`). Every page that lists products is the same product index
with filters on one URL contract (`lib/results-query.ts`): a category page is `domain` and
`category`, a shop page `shop`. So every filter is in one panel, the same on every one of
those pages, opened by a **filter button at the end of the header's search field** (and on a
phone by the pill, below): a funnel in a 44px square inside the field's border, behind a
hairline, with a `chip-on` badge counting the filters in force, named "Filters, 2 in use".
There is no filter button on the home page, on pages that list nothing, or on the search
landing page.

**The badge counts filters, not the page** (`filtersInForce`, one rule for every page type).
It counts the place (department, group or category: one, however deep) unless it is the
page's own place, the shop unless it is the page's own shop, 2+ shops, a price range (one,
whatever its ends), and In stock or Checked recently set against the page's own default. So
the Bearings page with nothing else set says "Filters"; the Seals & Bearings page with
Bearings picked, or /search?category=…, says "Filters, 1 in use"; a shop's page says
"Filters" until something is set on it.

The panel, in this order: **Searching in**, on a shop's page and a search scoped to a shop
only, the shop as a checkbox with its kind in `ink-2` (unticking it searches every shop).
**Availability**: In stock and Checked recently ("last 45 days"), both ticked by default
except Checked recently on a stale shop's page (C2b). **Shops**: Sold by 2+ shops. **Price,
EGP**: Min and Max. **Category**: one tree picker (`components/place-tree.tsx`), drawn like
the department pages' browse tree: "All departments", then every department with its line
icon, its groups with their object icons, and their categories with their symbols, each with
its count, departments and groups folding by their own 44px chevron button (36px from `md`),
every level's chevron in one column. A chevron, not a funnel: the funnel is the filters
button, and this only shows the categories under a row.
Every row is a radio of one group named "Category" (`place`), so a whole department or a
group is as pickable as a category; the pick is a 2px `chip-on` outline and bold, never a
fill, and the arrow keys move between the rows in view. It opens on the page's own place,
its branch unfolded, the rest folded. Rows with no results are left out, except the place in
force. Without JavaScript nothing is folded (the server draws every branch open and the
folds close on hydration), so every row can be reached. One **Show results** (`action`, full
width) applies all of it, with the words in the field; a pick waits for it, or for the
panel to close (below). The sort is not in the panel: it stays in the results' toolbar.

**Counts are the results' facet counts, everywhere.** Each row's number is how many of the
current results it would hold with every other filter kept and the place removed: the API's
`category_refs` facet (a product's category and every group above it, so a group is counted
once per product) from the same search run without `domain` and `category`. The desktop
sidebar uses the same numbers, and the heading count under the name is the page's own
place's facet count, the same number its row shows and the toolbar's total, so a page never
says "1,580 products" above "2 in stock". Meilisearch returns at most 100 values per facet by
default and the taxonomy has more, which cut categories from the list; the index now allows
500 (`FACET_MAX_VALUES`).

On a phone (below `md`) the panel is a bottom sheet: `surface`, a hairline on top, rounded
top corners, a handle, the heading "Filters" and a 44px Close, rows as 44px `tint` buttons
with 8px corners, a 250ms rise and backdrop (`ink` at 40%), at most 85% of the screen with
its middle scrolling and Show results always in view, and the page behind it does not
scroll. A swipe down on its top bar moves it with the finger; let go past 80px or a quarter
of the sheet (at most half), or with a flick faster than 0.5px/ms, and it glides out in
180ms (`cubic-bezier(.25,.6,.4,1)`) and closes, otherwise it springs back in 380ms
(`cubic-bezier(.3,1.35,.5,1)`). A group folds by `grid-template-rows`, `0fr` to `1fr`, in
250ms, its rows `inert` while folded. From `md` it hangs 6px under the field, as wide as the
field (at least 26rem), in a bordered `surface` panel with 36px rows and no backdrop, in two
columns (the filters on the left, the category tree on the right); where anchor positioning
is missing it is centred on the screen instead.

It is a native popover (`popover="auto"`), not a modal: nothing on the page is made inert,
Tab moves from the filter button into it, Escape, Close or a click outside close it, and
focus returns to the button. **Closing applies** (the owner's decision, December 2026;
`components/filters-popover.tsx`): with JavaScript, however it closes (Close, ✕, Escape, a
tap outside, a swipe), if any control in it differs from when it opened the form is
submitted as Show results would submit it; if nothing changed (or a change was undone) it
only closes, so a stray tap outside costs nothing. Show results and Enter submit once, never
again on their own close. A price the browser refuses (below 0) opens the panel again on the
field instead of being lost. Without JavaScript closing only closes; Show results applies. Two HTML features join the button in the header and the panel
the page draws (it has the names, the counts and its own defaults), so all of it works with
JavaScript off: the button opens the panel by `popovertarget`, and every control in it
belongs to the header's form by `form="site-search"`. A default-on checkbox submits both
ways: ticked, its value comes before an always-present hidden "everything" value of the same
name, and the URL contract reads the first (`in_stock=true&in_stock=all` is in stock only,
`in_stock=all` everything). With JavaScript the header writes the shortest URL that means
the same (`normalizeSearch`) and navigates inside the app, to the page it stays on (above).
Without it, /search redirects the form's own address to that same shortest one
(`tidySearchAddress`), so the address bar and every link on the page carry
`?q=relay&in_stock=all`, not `?q=relay&in_stock=true&in_stock=all&min_price=&max_price=`;
an address that differs only in the order of its parameters is left alone. Show results with no words and
nothing narrowing lists every product (`?all=1`), not the landing page. The chip bar under
the heading, the "Category, price" rail and its phone sheet, the Price chip and the
active-filter ✕ chips are gone.

- **No language in URLs.** `/en/…` and `/ar/…` redirect permanently to the same path
  without the prefix.
- **Categories are addressed through their department**, because category slugs are
  unique per department only: `/departments/tools/calipers`.
- **"Trades" became "departments"** (November 2026): "trade" names a profession, not a
  kind of product, and "departments" is what people expect of a hardware store. The
  backend still calls the same thing a `domain`.
- **No listing pages.** `/listings/{id}` redirects to its product.
- **Product URLs read:** `/products/{id}-{words-of-the-title}`. The id is a UUID at the
  front, so the page always finds it; a bare id, an old title's words or a typo
  redirect permanently (308) to the current form. Ids are permanent
  (`docs/decisions/0004-stable-product-ids.md`): an id merged into another product
  redirects to the survivor's readable URL in the same single hop, and a product every
  shop has withdrawn keeps its URL as a "no longer listed" page (200, noindex): its
  title, last price and when, and similar products. Which redirects exist and when
  each retires: `docs/decisions/0005-url-retirement.md`.
- Old routes redirect permanently (308, query string kept), each in one hop:
  `/{lang}/browse/{department}[/{category}]` → `/departments/{department}[/{category}]`,
  `/{lang}/trades[/{department}[/{category}]]` → `/departments[/…]` (the same path),
  `/{lang}/suppliers/{slug}` → `/shops/{slug}`, and every other `/{lang}/x` → `/x`.
  `/en/browse/x` goes straight to `/departments/x`, never by way of `/trades/x`.

## Layout, page by page (direction D)

**Home.** A headline, one large search field, a line of totals (products, shops,
"rechecked about weekly"; figures for products, shops, departments and categories on desktop)
and a row of example searches, each checked to return results. Then the departments: on
phones as rows (an object photo, the department, its count, its top categories in words),
the top 8 then "All 18 departments"; from `md` as cards, four across on desktop, whose
biggest categories are links, with the remaining departments named underneath. Then rows
of products: "Lower prices this week", "Back in stock", "Newly listed", "Sold by several
shops" (products with 2+ shops and their price ranges), and three category shelves; then
the shops (products, in stock, last checked), "How makhzan works" in three steps (beside the
search on desktop, lower down on phones) and a note for shop owners. Every block spans
the page container on desktop; each section is left out when its fetch fails.

**Home's product rows** (`apps/api/app/home.py`, `GET /home/changes` and `/home/shelves`;
owner, December 2026). Every card is the ordinary result card, unchanged: no "was EGP X",
no "back since", no extra line, so C3 holds (the price shown is the current one). A row's
header is its heading and, where a page lists the rest, "See all →"; no lead, no count.
Six cards on desktop, four on phones. Every row shows what search shows by default: in
stock, checked within 45 days (C2b), listed, from a shop that is shown. At most two
products from any one shop per row, and no product twice on the page (a row skips what
the rows above it show). A row left with fewer than four cards is not shown.
- **Lower prices this week**: the product's lowest in-stock price fell in the 7 days up
  to makhzan's latest reading by at least 5% *and* at least EGP 1, against the lowest
  in-stock price makhzan read just before, and the offer that sets it now was itself
  read cheaper. A cheaper shop joining, or coming back into stock, is not a drop.
- **Back in stock**: an offer read in stock in those 7 days after at least 3 days out
  (archived counts as out), still in stock, and no other offer of the product was in
  stock when it came back. A shorter outage is mostly a misread: a listing is read at
  most daily, and one shop's first crawl read 2,055 listings out and in again within
  30 hours.
- **Newly listed**: the product's first appearance, the earliest `first_seen_at` over
  every listing ever filed on it or on a product merged into it (archived and hidden
  ones too), falls in the 7 days; not from a shop's first crawl (its first 14 days),
  not a listing the same shop had before under the same page or title (a re-keyed
  product), not a split-off or a revival. `Listing.first_seen_at` alone is not enough:
  on 8 December 2026 a new shop's whole catalogue looked new.
- **Sold by several shops**: as above, with its lead and count.
- **Category shelves**: three leaf categories, chosen by rule, never by hand: those whose
  in-stock, recently checked products have in-stock offers from 3+ shops and fill 6+
  cards after the per-shop cap; each from a different department. Departments take
  turns by ISO week (alphabetical, week n starts at department n mod D), and so do a
  department's categories, so the choice is fixed for a week and every qualifying
  category comes round. Cards: photo first, then most shops, then most recently
  changed. "See all →" opens the category page.
- The change rows have no "See all": no page lists them. The rows are cached an hour
  (the API in process, the web's fetch cache ten minutes); they change with the daily
  crawl.

**Results (search, department, category, shop search).**
- No filters on the page itself: they are all in the panel behind the header's filter
  button (above, "Filters live in one place").
- "Top categories for “query”" above the results.
- A toolbar: the count, "N more out of stock" and "N more out of date" (one click on
  either shows them), sort (best match, price low first, most shops, recently checked)
  and the list/grid toggle. A sort orders within how many of the query's words a
  result matches: everything matching all of them first, in the chosen order, then the
  rest, in the chosen order (`RANKING_RULES` in `makhzan_schemas.search`). Each count is exactly what its own click adds: a product
  both out of stock and out of date is in neither, and turns up under the other link
  once one filter is off. A page whose every match is hidden says which filter hid
  them and offers them; when only both together did, it offers "Show all N".
- List rows: photo, two-line title, price, shop name or an "N shops" badge, freshness.
  Grid cards: the same facts. The toggle is remembered per visitor.
- A page holds 30 results. The grid is 2 across on phones, 3 from `sm` and 5 from `xl`
  (never 4), each a divisor of 30, so a full page ends on a complete row at every width
  (rule S8). It was 24 with a 4-across step until November 2026, which left the 5-across
  desktop grid's last row one card short.

**Product.**
- Breadcrumb (department › group › category), photo (contained, white frame), title, part
  number when known.
- **Report a problem** (the approved mockup of November 2026, variant F): one outlined
  button, a flag and "Report a problem", at the far right of the title's row; on a phone a
  44px flag-only square named "Report a problem", so the title keeps its width. It is the
  page's only way to report anything (the AI note's "tell us" opens the same dialog): no
  button on the offer rows, and no "Something
  wrong? Tell us" email under the contacts (the shop page keeps its own). It opens a Base
  UI dialog (a sheet from the bottom on a phone): step 1, what is wrong (offers aren't the
  same product, only with 2+ offers; the same as another product; wrong price or stock;
  wrong category; wrong details; a shop's contact details; something else); step 2, what
  that reason needs, every offer listed to tick or pick (folded ones included), an
  optional note (1,000 characters) and an optional email, a note on what is kept linking
  /privacy; then sending, thanks with the reference, "wasn't sent" and "too many
  reports", each keeping what was written and offering it by email.
  `components/report-problem.tsx`, `lib/report.ts`; the API's `POST /reports`.
- **makhzan's facts first.** The title, description and specs are copied from the
  shops (on 98.6% of pages from one shop), so what makhzan adds leads, under the title:
  unique value first, for a buyer and for a search engine. Each line only when its data
  is there, never empty: "Sold by 1 shop · checked 3 days ago" (several shops: "Sold by
  3 shops · in stock at 2 · EGP 260 – 295"), and "8 similar products, from EGP 40",
  linking down to them.
- Photos: a swipeable strip (scroll snap, works without JavaScript; no scrollbar in any
  browser, still scrolled by touch, trackpad and keys) with previous and
  next arrows (44px, disabled at the ends, absent with one photo). Each photo is a link
  to the image; with JavaScript it opens a full-screen viewer instead: a native modal
  dialog on the `scrim` colour, the photo in its white frame as large as the screen
  allows (the full-size original where there is one, fetched only when shown),
  swipe, arrows, Left/Right and Esc, an "n / N" counter, and focus back on the photo
  when it closes.
- One shop: price, stock, freshness note when stale, a "Sold by" card linking to the
  shop page and, under it when the shop publishes one, "Contact {shop} directly":
  outlined buttons for "Call 02 2345 6789", WhatsApp and Email, laid out as on the shop
  page, then its opening hours as the shop page reads them; then what the shop
  wrote. A fixed bottom bar on phones: price, "checked …"
  and **View at {shop}**.
- **Shop terms (Phase 2, the approved mockup of November 2026).** What a shop states
  about its listing is shown on any product that has it, never as an empty slot:
  - *Options.* Under the one-shop box, "8 options · at {shop} · read 9 Nov": a table of
    option, price and stock, six rows then "Show N more options" (a `<details>`), and a
    note ("6 of 8 in stock … confirm on the shop's site"). An option the shop gives no
    price of its own reads "see shop". The headline is the price of one widened by the
    listing's price and its in-stock priced options ("EGP 1,700 – 1,750"). Options read
    over 45 days ago set and widen no price: their read date shows in `age-muted` ("as
    read 14 Sept"), their stock is never bold, and the note says they are too old to
    set a price. On an offer row the price is the span of all its options, with the
    table folded as "2 options · 1 in stock". On a phone the price and stock columns
    narrow so the option's name has the room; the rows behind "Show N more" keep a
    head for screen readers.
  - *Minimum order.* The price stays the price of one, as the shop gives it, followed by
    "each", and under it "min. 10 (EGP 1.50), then in tens" (or "in multiples of 5").
  - *Quantity prices.* "Price by quantity, as {shop} lists it": a table, "1–9 EGP 47
    each, 10–49 EGP 44 each, 50 or more EGP 42 each". No "save x%" (C3).
  - *Fits* and *Ships from abroad*: neutral pills (`line-strong` outline, `surface`, never
    the `badge` colours, which mean "N shops"). "Fits K2 Plus" names up to two models;
    more fold ("Fits 19 models ▾", a `<details>` list). "Ships from abroad" carries a
    tooltip: delivery may take longer, ask the shop.
  - *Price on request* (the shop gives no price and says it is on request) stands in
    the price slot in the price face ("Price on request", never EGP 0 and never
    "free"); an offer with no price and no such word from its shop reads "No price
    listed" instead, stock reads "Available at {shop}", and a note points
    to the contact buttons under it ("… gives this price on request: call or message
    them below"; "ask them on their site" for a shop with no contact).
  - *Stock counts* only where the shop itself shows one: "36 in stock at {shop}" in the
    box, "74 in stock" on that shop's row, never summed or shown at product level.
  - *Manufacturer part numbers.* makhzan's own part number stays under the title; a
    shop stating the same adds "· also stated by Delta Components". One stated number
    that differs: "Mfr. part number FRC0603F6803TS · from Cairo Makers's listing". Two or
    more different ones: "Shops state 2 manufacturer part numbers: NE555P, NE555 · each
    offer shows its own", and each row shows its shop's ("Mfr. part NE555P").
  - *Videos* the shop links: in that shop's panel of "What the shops say", after the
    datasheets, as links ("eSUN ASA+ print test on YouTube ↗"), never embedded.
- Similar products are always last, on every product page: a swipeable row with arrows
  on a phone, a grid from `sm`.
- **What the shops say** (a heading on its own line): description, specifications
  (name/value rows) and datasheets (PDF links), one shop at a time, never merged (shops
  contradict each other), its source named by the shop's tab, or with one shop by the
  only offer above (rule C4; the "From Shop A's listing" line was dropped as a repeat,
  owner, 2026-12-18). With several shops, an underline tab strip of their names under
  the heading, richest first: one row that never wraps and scrolls sideways on a phone
  (faded at the edge with more beyond), 44px tall on phones, a hairline under the
  strip, the selected tab in `ink` with a 2px `action` underline and the rest in
  `ink-2`. The tabs are a radio group (one tab stop, arrow keys between shops) and work
  without JavaScript. With one shop there is no strip. Every
  shop in the offers has a tab (owner, 2026-12-16): one that gave nothing comes after
  the rest and its panel reads "No details from Shop A yet."; one with specs but no
  description reads "No description from Shop A yet." in the description's place. When
  no shop gave anything there is no section. With several offers the open tab is the
  picked shop's (the shop view, below), except that a plain load opens the richest tab
  rather than one with nothing in it; choosing a tab picks its shop.
- The description is clamped to 25 lines (CSS `line-clamp`), faded at the cut, with
  **Read more** and **Show less** in a `<details>`, so it works without JavaScript.
  Whether a text is long is decided on the server, by estimated lines (paragraphs
  wrapped at about 48 characters on a phone, 105 in the wide column), so the page is
  drawn once in its final shape: nothing is measured or moves after load. A short
  description shows in full with no button.
- Several shops: a summary ("5 offers in stock at 3 shops", the price range), then
  **Offers**: one list for all variants, lowest price first, each row led by the shop's
  own title, then shop and freshness, then price and **View**, then the terms that
  shop states, on its row only: a stock count, "min. 10 (EGP 1.50)", its quantity
  prices ("EGP 415 from 10, EGP 405 from 50"), "Ships from abroad", its stated part
  number, its "Fits" (never merged into one list for the product: a merged list would
  claim one shop's fit for another shop's part) and its options. Under the list,
  **Contact the shops**: each shop that publishes a way to reach it, once, as a small
  block (its name; "Call 19123 · WhatsApp · Email"; its opening hours), never on the rows (a shop with three offers would
  say it three times, and a row leaving it out because a neighbour said it would break
  P3). Out-of-stock offers fold
  under "Show N out of stock offers", out-of-date ones (any stock) under "Show N out of
  date offers". The summary counts the recently checked offers, and the bottom bar
  points to the picked shop's offer: on a plain load the representative's (the shop view). When every offer is out of date nothing folds for
  age: the page lists them all, and the summary carries the "Price may be out of
  date" note.
- **The shop view** (several offers; the approved mockup of November 2026, version 2;
  `lib/shop-view.ts`, `app/(site)/products/[id]/shop-view.tsx`). One shop's offer is
  *picked*; on a plain load the product's **representative** listing, the one its title
  comes from (the regroup's choice, `grouping.representative`: in stock, then has an
  English title, then has a photo, then cheapest; its category, brand and domain are the
  product's too; the API's `representative_offer_id`), so the h1 and `<title>` name the
  same listing (owner decisions, November 2026). For a product not rebuilt since, or
  whose recorded listing was archived, the API applies the same ranking to the current
  offers, and only among those sharing the top score does the one carrying the
  product's title win. The web never ranks it itself; an API that does not name one
  falls back to the cheapest. Picking
  another, by its "What the shops say" tab or by **View listing** on its row, swaps the
  h1 to that shop's own listing title (no chip, no subtitle), moves the gallery to that
  shop's first photo (the phone's thumbnail too; a shop with none keeps the photo
  shown), rings its row (an inset 2px `link` ring on the `ground` fill, "Showing this
  listing" in place of View listing), opens its tab (which says so when the
  shop gave no details), and points the primary button and the bottom bar at it:
  "EGP 410 at Volt Corner", or "View at {shop}" when it has no price of one or is out
  of stock; one with no link out leaves them on the cheapest. A folded row opens its
  fold. The facts line, part number, summary, history and contacts stay the product's.
  Nothing scrolls on a pick; a screen reader hears "Showing {shop}'s listing". A shop
  with several offers leads with its cheapest in stock, and only the picked row is
  ringed. On a plain load the gallery stays on the product's own first photo (its
  largest paint). That photo is chosen by the same ranking among the listings that have
  one (`grouping._pictured`): in stock, then English title, then cheapest, so it is the
  representative's own when that has one, and an in-stock shop's before an out-of-stock
  one's (owner decision, November 2026).
  - *Linkable*: `?shop=<shop slug>` (the slug of `/shops/{slug}`) server-renders that
    shop's view (h1, ring, tab, button, bar, thumbnail, an open fold; the gallery moves
    once the page runs); an unknown or absent slug gives the representative. A pick
    rewrites `?shop=` with `replaceState`, adding no history, and an offer with no shop
    removes it. The shown shop always follows the URL: after Back onto a rewritten
    `?shop=`, the page reads it from the router and shows what a load of that URL would,
    that shop's **lead** offer opened on its photo (not a non-lead offer of the shop the
    visitor had picked; the URL names only the shop), and with no `?shop=` the plain
    load's pick on the product's photo. Canonical URL, `<title>`, meta
    description, Open Graph and Twitter cards, JSON-LD and breadcrumbs stay the
    product's: the shop view is a UI feature only. A slug redirect keeps `?shop=`.
  - *Without JavaScript* the server's view is complete, the tabs still switch the text
    (but not the title or button), and View listing is a link to `?shop=`, so it loads
    that shop's view.
- **Condition.** A product or offer that is not new (used, refurbished, open box,
  docs/decisions/0007-listing-condition.md) carries a neutral pill naming it ("Used",
  `components/condition-badge.tsx`: `line-strong` outline on `surface`, `ink-2`, never the
  `badge` colours) under the title in result rows and cards, under the product page's
  title, and beside the shop on each offer row. Nothing marks a new one. Search shows
  every condition by default (owner, 2026-12-16); the filters panel's "Condition" section
  has a checkbox each for New, Used, Refurbished and Open box, all ticked and all always
  shown, each with how many products it adds; unticking one leaves it out, and none
  ticked reads as all. English only (C4); the Arabic labels wait in
  `makhzan_schemas.condition.LABELS`.
- **Matched by AI.** An offer AI matching put into the product (the API's per-offer
  `matched_by: "ai"`, `ai_matched_count` on the product) carries a neutral pill (the
  "Fits" pill's `line-strong` outline on `surface`, `ink-2`, an inline sparkles icon and
  "AI", never the `badge` colours) beside its shop on its row: a button named "Matched by
  AI: check the shop's page before buying" whose popover (hover, focus, tap, Enter; Esc
  closes; in a portal so the list cannot clip it) says "Matched by AI. makhzan's AI
  judged this the same product as the others; the rules alone didn't. Check the shop's
  page before buying." Its shop's tab carries the same pill, hidden from screen readers,
  the tab named "Volt Corner, matched by AI", the text as its tooltip. Under the title,
  after the facts: "2 of 5 offers were matched automatically by AI. If one isn't the same
  product, tell us.", where "tell us" opens Report a problem at step two on "These
  offers aren't the same product", the AI-matched offers listed first, none ticked. No
  AI-matched offer, no pill and no note. **Partial:** AI matching is not built, so the
  API's `makhzan_schemas.matching.matched_by` says "rules" for every listing, and the
  pill and note appear only once the AI decisions table feeds it.
- **Comparing several offers** (`apps/web/lib/offers.ts`, one module for the summary,
  the facts line, the rows' order, the primary button and the bottom bar):
  - Offers are compared by the **price of one**, as every shop publishes it: an offer's
    cheapest option the shop says is **in stock**, when it has any, else its listing
    price. Options without a price or a stated stock never count, nor options read over
    45 days ago; the stock tiers stay (low stock is in stock; unknown and made to order
    are "not known to be gone"); an offer never known to be checked is not fresh. At an
    equal price of one the offer sold singly leads, then the more recently checked. The
    API's `min_price` (`makhzan_schemas/pricing.py`) uses the same rule, so a search card
    and the page agree. The range, "lowest price first", the cheapest button and
    the bar all use it. Wherever an option's price leads (one that is not the listing
    price itself), the option is named ("Lowest is
    the “Without headers” option at Cairo Makers."; under the button and in the bar,
    "“Without headers” option").
  - An offer's minimum is the larger of its stated minimum and its multiple. Wherever a
    price of one comes from an offer with a minimum, "each" and the minimum
    with its total stand beside it: on the row, under the summary ("Lowest needs a
    minimum order: 10 (EGP 1.50) at Cairo Makers"), on the button ("EGP 0.15 each at
    Cairo Makers", with "min. 10 (EGP 1.50)" under it) and in the bar. The range and the
    facts line read "each" as soon as any offer in the range has a minimum.
  - An offer **on request** never enters the range, the facts line, the button or the
    bar; it sorts after every priced offer, with "Price on request" in its price slot,
    and the summary adds "· 1 more on request". With nothing priced the headline is
    "Price on request", the summary "2 offers in stock at 2 shops, prices on request",
    the facts line ends "prices on request", and the button and bar open the most
    recently checked in-stock offer ("View at Giza Robotics").
  - Quantity prices stay on their row. When one beats every price of one, the summary
    adds a single line ("Buying 100 or more? Giza Robotics lists EGP 35 each from
    100."); it never changes the range, the order or the button.
  - An out-of-date offer (C2b) folds and counts nowhere, even when it is the lowest.
  - "Ships from abroad" stays on its row; the button and the bar repeat it when theirs
    is that offer.
- **Price history** (`apps/web/lib/history.ts`, from `GET /products/{id}/history?days=90`),
  on any product with enough of it, in the wide column above "What the shops say" (after
  the offers when no shop wrote anything):
  - A facts line under the title: "Lowest in 90 days EGP 1,650 · in stock 10 of the last
    12 weeks · Price history", linking down to the card.
  - The card: "Price history · last 90 days", then **Now** and **Lowest in 90 days** (with
    "at {shop}, 2 Oct" when several shops), a step chart, the 12-week stock strip, a line
    on how to read it, and "Show as a table" (a `<details>` with every step: from, price,
    stock, and shop). The chart is server-rendered SVG stretched to its box with
    non-scaling strokes, its labels and markers HTML placed by percentage, its colours the
    tokens (`link` line, `ink-3` dashed, `line` gaps and grid); a tooltip (from, price,
    shop) is the only part that needs JavaScript, and the table says the same.
  - One shop: its own price, dashed while out of stock. Several: the lowest **in-stock**
    price among the shops at each moment, naming whose it was; at an equal price the shop
    already shown keeps the line, else the first by name, never the API's order. "In
    stock N of the last 12 weeks" counts weeks with at least one shop in stock ("(at one
    shop or more)").
  - Every stretch without a line is a shaded gap that says why, in the gap, the table
    and "Now": "none in stock" (one shop: "out of stock"), "price on request" (in stock,
    no price), "not listed" (the shop had stopped listing it: an archived stretch is a
    gap, never a dashed line at its old price) or "not checked since 14 Sept" (past an
    out-of-date offer's last check).
  - "Lowest" counts in-stock prices only. Offers on request are never drawn. An offer
    counts only up to its last check when it is out of date (C2b): its old price is not
    carried to today. A lowest from before that check still counts (the owner's decision,
    November 2026), but wherever it names a shop now out of date it says so: "at Mansoura
    Electronics (now out of date), 15 Aug" on the card, "Lowest in 90 days EGP 48 (now
    out of date)" on the facts line. With a minimum order in play the prices are prices
    of one, "each".
  - History follows each shop's **listing** price, not its options' (option prices are
    not recorded yet), and the card says so. A stopgap: an offer priced by an option on
    the page is drawn at its listing price until option prices are recorded.
  - Dates read in Cairo time. The chart's label for screen readers carries Now and the
    lowest.
  - **Recording span**: no card and no facts line until 30 days are recorded (nothing is
    drawn empty). An offer counts toward when recording began only if it ever has a
    value in the window (a point before its last check): an out-of-date offer's lone
    baseline (history began with one row per listing, dated at its last check) never
    stretches the chart back to a time when no shop had a point, while a stale shop's
    real earlier history still counts, so a new shop joining never hides it. With no
    such offer there is no card. A "not checked since" gap only ever follows that
    shop's last check, and a truncated history starts at its first point, unshaded; "Lowest since 24 Aug" and "since 24 Aug" until 90 days; the stock strip
    and its count only once 12 weeks are recorded.
  - Nothing priced (every shop gives its price on request): no chart and no "lowest", only
    "Stock history · last 12 weeks" with the strip, once 12 weeks are recorded, and a
    facts line "in stock N of the last 12 weeks · Stock history".

**Department, group and category (layout B, the owner's choice of 18 November 2026).**
One template, narrowed. From `md` the department's tree is a sidebar on the left (15rem,
17.5rem from `lg`), sticky and scrolling by itself when long
(`components/browse-tree.tsx`): "Browse {department}", then "All of {department}" with
its count, then the groups by size, each with its object icon and count, expandable in
place by a chevron to its categories with their symbols and counts (the chevron is named
"Subcategories of {group}" and says open or closed by `aria-expanded` alone). The place you are is
outlined in `chip-on` and bold, never filled (`aria-current="page"`); its group starts
expanded, the others collapsed. A group holding one category links straight to it (only
when their counts agree: no product is filed on a group today, but one that was would make
the category only part of it). Empty branches are left out. The counts are the results'
facet counts ("Counts are the results' facet counts", above), so with In stock on a group
of out-of-stock parts says 0; it stays listed, since the sidebar is the department's
structure and is crawled. Every link keeps the filters in force and the words searched
(the place, shop and page are dropped), so moving through the tree never loses them; a
link carrying any is `rel="nofollow"`, the bare one stays the canonical path. The main column has the way
back ("All departments") or the breadcrumb, the name and its count, then the products
straight away under the results' toolbar, so no page here is a dead-end list of links. In a department whose icons are not
drawn yet the categories are plain and the groups keep the department's line icon.

On a phone (below `md`) there is no sidebar and no category row. A floating pill at the
bottom centre, clear of the home bar, names the place and opens the filters panel by
`popovertarget` (`components/filters-pill.tsx`), with the same badge as the funnel:
"Resistors · Filters", "Seals & Bearings · Filters", "Shop A · Filters", "“relay” ·
Filters", "All products · Filters". The pill is on every page that lists products (search,
department, group, category, shop), and the panel's category tree is how a phone moves
through the departments, as the sidebar is from `md`. The pill slides away while the page
scrolls down and comes back on any scroll up or on keyboard focus; under
`prefers-reduced-motion` it just shows and hides. The results end with room for it, and the
footer with more, so it never covers the last card or the footer's links. It is outlined,
with no shadow, and works with JavaScript off. The Browse pill and its `<dialog>` sheet
(and their no-JS `#browse-tree` link) were replaced by it in December 2026: two sheets, one
navigating and one filtering, picked categories two ways.

All departments (`/departments`) is a directory, full width, largest department
first. A department with 10% or more of all products (three today) is a full-width block listing every
group with up to six of its categories, as links with counts, in columns. The rest
share a grid of cards (2, 3, then 4 across), each listing its biggest categories:
4, 6 or 10 links depending on size, so a bigger department gets more links. Cards
for departments with 1,000 or more products span two cells on wide screens. "Other …"
buckets are listed last. On a phone it is the home page's list of rows, with each
department's links folded under a chevron.

**All shops and a shop.** Each shop with products, in stock and last checked: rows in
one card on phones; from `md` a grid of cards (2 across, 4 from `xl`), each adding a bar
of what the shop carries and its two counts as figures. A shop page: a header band with
name, stat tiles (products, in stock, last checked), a plain-language note when its data
is stale, "Visit {site}" and what it carries (a bar by department).
On desktop the band uses the full width: the name on the left, tiles and "Visit"
on the right, the note across, then the bar and the crawl line on the left beside
Contact on the right. Below it the page is search scoped to the
shop, on the same URL (`/shops/{shop}?category=…`): toolbar, list/grid,
paging, and the filters panel, the shop ticked under "Searching in" (Show results stays on
the shop's page, with `q` and a category; unticking the shop searches every shop on
/search). A query on the shop's page reads "Products matching “q”" over the list. A shop whose own data is stale shows its products anyway (C2b): the visitor
asked for that shop and the note already says the data is old, while hiding them would
empty the page, or leave only what a fresher shop also sells. Ticking "Checked recently"
in the panel still hides them (`?stale=hide`). A search within the shop follows the same rule.
Rows leave out the shop's name, which would only repeat the heading (the one
exception to C1's "shop name"); a product other shops sell keeps its "N shops" badge.
"Biggest categories" is a phone list only: on desktop the band's department bar narrows,
and the filters panel lists every category.
**Contact** is a compact block, not a band of its own: from `lg` in the right-hand
column under "Visit" (beside what the shop carries and the crawl line), on a phone
straight under "Visit", before the search. One row of outlined buttons: "Call 02 2345
6789" (the first number), WhatsApp, Email; any other numbers follow the call as plain
links ("or 02 2345 6780"), worth a glance but not a button's weight. On a phone the call
takes the width and the rest go in pairs under it, so no row ends in one stray button.
Then one line each, behind a small icon: the address, without the area and governorate
the header already shows (or that the address names itself), ending "Open in maps"
("Main shop: …" when there are branches); each branch, "Giza branch: 3 Other Street,
Dokki, Giza · 02 3333 4444 · Open in maps", two places shown (the main shop's
address counted) and the rest folded behind "Show N more branches" (a native `<details>`; owner, 2026-12-18); the opening hours. Numbers read the
Egyptian way ("010 0123 4567", "02 2345 6789") and link in E.164. **Opening hours** read
in plain English (`lib/hours.ts`): schema.org strings ("Sa,Su,Mo,Tu,We,Th 10:00-20:30",
"Fr 14:00-20:00") become "Sat–Thu 10:00–20:30 · Fri 14:00–20:00": the week from
Saturday, consecutive days as a range, days with the same hours merged, "Daily" for all
seven, "Open 24 hours", and the days no line names said to be closed. Hours a person
wrote, and anything else that does not parse, show exactly as written; when one line of
a shop's hours does not parse, none is rewritten. Phrases joined by " · " wrap whole
(`components/dotted.tsx`): a dot never ends or opens a line. Last, quietly, one short
line: "From Nile Parts' website and Google Maps, checked 9–10 Nov · Something wrong?
Tell us", the places once each, the days as a span, the year only when it is not this
one. The line opens (a native `<details>`) into where each detail came from: "Phone,
WhatsApp and email from Nile Parts' website, checked 10 Nov 2026", "Opening hours from
Nile Parts' website, read automatically 9 Nov 2026", "Address and map link from Google
Maps, checked 10 Nov 2026". A page on the shop's own domain (either a subdomain of the
other) is "{shop}'s website"; Google Maps, Facebook and Instagram are named as such and
never called the shop's (a Google Maps listing is often unclaimed); anything else by its
host. "checked" is a person reading the page, "read automatically" the crawler reading
the shop's structured data; the short line says "checked" for both. "Tell us" is an
email to makhzan naming the shop. A shop nobody has found anything for has no section. At the foot of the
page one line names only what is still missing ("Phone and opening hours aren't listed
yet.") before "Own this shop? Add your details.", which stands alone when nothing is.
At the foot of the band, one line on what the crawler did there: "makhzan read this site
3 hours ago · 412 requests in the last 7 days · at least 15 s apart · How we crawl", the
link going to `/how-we-crawl#activity`; for a paused shop only "makhzan is not reading this
site at the moment." The line is left out, and the page still renders, when the activity
cannot be fetched. Then "Own this shop? Add your details."

**Articles: every static page is one** (the owner's rule, 2026-12-16). /about,
/how-we-use-ai, /for-ai-assistants, /faq, /contact, /for-suppliers, /how-we-crawl,
/privacy and /terms are drawn by one system (`components/article`), and none has a layout
of its own. A contents list built from the article's sections (a sticky chip row on phones
that scrolls inside itself, a sticky rail from `lg` with the section in view marked; plain
links without JavaScript) beside one 48 rem reading column: the h1, "Last updated", a lead,
the sections (h2, then blocks), and "More from makhzan", a card for each other page of its
footer group.

Where it lives: the registry `lib/content/articles.ts` (the footer, sitemap 0 and "More
from makhzan" are built from it, in its order), the copy as data in `lib/content/<name>.ts`,
and the routes in the group `app/(site)/(articles)/`, whose layout makes them render per
request. The blocks (`lib/content/article.ts`): paragraphs, lists, quotes, h3s with their
own anchors, snippets to copy (their buttons appear only with JavaScript), numbered steps,
a callout, a table (each row a block on a phone), an action button (a page of ours or an
email), links set apart, questions (`<details>`, each with an anchor), and a `slot` for
anything live. **A page that needs something new gets a new block, never its own markup.**
`tests/articles.test.tsx` fails a static page outside the group, missing from the registry,
or not drawn by `ArticleLayout`.

*Adding one:* (1) an entry in `apps/web/lib/content/articles.ts` (URL from
`lib/routes.ts`, title, description, footer group; `heading`, `label` and `sitemap` when
the defaults do not fit); (2) its copy in `lib/content/<name>.ts` as an `Article`:
`updated`, `lead` and `sections` of blocks, each fact stated once; anything live is a
`slot` the page fills; (3) `app/(site)/(articles)/<path>/page.tsx`: `metadata =
articleMetadata(article)` and render `<ArticleLayout article={article} />` (plus `slots`
and `fill` if it has any); (4) add it to `ALL` in `tests/articles.test.tsx`, which checks
its route, anchors and contents, and give its claims a copy test. Bump `updated` whenever
its copy changes.

**How we crawl** is an article (rewritten as prose, December 2026): what we read; how to
recognise us (the example request with its User-Agent, From and Web Bot Auth signature
headers, then h3s "In your logs" with the User-Agent to copy, "Checking the signature"
with the key directory to copy, and "Our addresses" when a list is published); robots.txt
(how it is read and when it cannot be, Crawl-delay as a floor, then `#block`, the two
lines that stop us, to copy); our pace (one request at a time, a week's pass as daily
slices, push-back as a short list, then "At the end of a pass" with the confirm, re-check
and product-page requests); what we keep (a plain list, then paragraphs on photos, AI,
our robots.txt and, as `#prices`, the price warning in plain text); Crawler activity; if
you run a shop; contact. The example request, the address list and Crawler activity are
slots. **Each fact is stated once**; the page has no FAQ, since every answer is one scroll
away. Cloudflare is not named until the verified-bots registration is settled. Then **Crawler activity** (`#activity`): the measured
proof of it, from `GET /crawler/activity`, cached for ten minutes. Four tiles of totals
(shops read this week of all shops, requests this week, the next daily run as a relative
time with "Early morning, Egypt time (03:00 UTC)" under it, and "robots.txt: Honoured"),
then one row per shop: its name with the identity its latest run sent ("makhzanbot ·
signed", or "browser User-Agent"), last read with "last full pass: N days" under it,
requests over 7 days with a sparkline of requests per UTC day (a day whose count was not
recorded breaks the line, never drawn as zero), the shortest and the typical (median) gap
between requests, and a status. Under the table, every shop's gaps of the week together as
a histogram in fixed buckets (under 15 s, 15, 16, 17, 18–19, 20–29, 30–59, 60 s or more). A table from `md`; on phones a card per shop
with the same facts, never a sideways scroll. Times are relative ("3 hours ago") with the
absolute UTC time as a tooltip. Gaps are floored to the second, so a published figure never
flatters, and a gap not measured reads "—". A count that some run did not record reads
"at least 412". Status uses neutral words only: "Active" or "Paused", and a pause is never
given a reason. The section never shows errors, status codes, refusals or block counts,
resume points, crosswalk drift, the review queue, internal ids or anything about our
servers. A shop removed at its request is retired with its runs, so it is simply absent.
When the API cannot answer, the policy still renders and the section says the figures can't
be shown right now.

**About, FAQ, Contact, For suppliers, Privacy, Terms** are articles too (until 2026-12-16
each was laid out apart). About shows the catalogue's size
live ("Today: N products from N shops in N departments", from `/stats` and
`/categories`, cached five minutes); when the API cannot answer, or answers zero, it
says "It lists products from shops across Egypt" instead, never an error or a zero.
The FAQ's questions are `<details>` in four sections, each with an id to link
to, and open without JavaScript. Contact has a section per need, and routes rather than
collects: report a problem
(the flag button drawn inline as an illustration, not a working button), For suppliers,
crawler@ for personal data, hello@merope.dev for anything else. For suppliers has a
section per request, leaving first, each with a button that opens a prefilled email. Only
About fetches anything. /privacy and /how-we-crawl each link to /contact.

**Desktop.** Search results run the full width under the toolbar, their filters in the
panel under the header's field, and department pages get the tree beside them;
list rows become columns (photo · title and category · shops and freshness · price).
Product pages go two columns: a narrow one (about 26rem) with the photo and, under it,
the way to the shop (price box, or the summary and the offers as two-line cards); and a
wide one with the title and what the shops wrote, which is the long part. A product no
shop wrote anything about keeps its offers in the wide column instead. Every page is
checked at 1280, 1440 and 1920px as well as on a phone: no content in a narrow strip
beside empty space.

## Style

Archivo for headings and prices, Inter for text, IBM Plex Mono for part numbers.
Burnt orange for actions. Hairline borders, 10–12px corners, no shadows.

| Token | Light | Dark |
|---|---|---|
| `ground` | `#F6F6F3` | `#121316` |
| `surface` | `#FFFFFF` | `#1B1D21` |
| `ink` | `#15171C` | `#ECECEA` |
| `ink-2` (secondary text) | `#4A4F5A` | `#B5B8BF` |
| `ink-3` (tertiary text) | `#6B7080` | `#9095A0` |
| `line` | `#E3E3DE` | `#2C2F35` |
| `line-strong` (controls) | `#D5D5CF` | `#3A3E45` |
| `action` (buttons) | `#C2410C`, white text | `#C2410C`, white text |
| `link` | `#C2410C` | `#FB923C` |
| `badge` / `badge-ink` ("3 shops") | `#FDECE3` / `#9A3412` | `#3A2416` / `#FDBA8C` |
| `chip-on` / `chip-on-ink` | `#15171C` / `#FFFFFF` | `#ECECEA` / `#121316` |
| `tint` (the phone sheet's buttons) | `#EFEFEA` | `#25282E` |
| `warn` / `warn-line` / `warn-ink` | `#FEF9C3` / `#E5D36A` / `#574500` | `#2A2710` / `#57501C` / `#F3E08A` |
| `age-muted` (15–45 days) | `#6E5A00` | `#D9C46C` |
| `photo-frame` | `#FFFFFF` | `#FFFFFF` |
| `scrim` (behind the photo viewer) | `#0B0C0E` | `#0B0C0E` |
| `photo-tag` / `photo-tag-ink` (the shop badge on a photo, fill at 80%) | `#15171C` / `#FFFFFF` | `#15171C` / `#FFFFFF` |
| `pattern` (background icons) | `#E2E1D9` | `#24262B` |

| | |
|---|---|
| Headings | Archivo 700 (800 for the home headline) |
| Prices | Archivo 700 with tabular figures |
| Text | Inter 400/500/600 |
| Part numbers | IBM Plex Mono 500 |
| Corners | 10px controls, 12px cards and frames, pills fully round |
| Borders | 1px `line`; 1.5px for outlined buttons; no shadows |
| Touch targets | 44px minimum on phones |

Light and dark follow the device setting; the footer toggle overrides it.

**Background pattern.** The top of every page carries a scatter of line icons of
the things makhzan lists (resistor, chip, LED, wire, wrench, caliper, bearing,
O-ring, gear, valve, pipe elbow, plank, plug, breaker, bolt, spring, solder and
more), at seeded random positions, sizes and rotations, in the `pattern` token. It
fades to nothing by about 1.3 screen heights and scrolls away with the page; it is
never fixed and never animated. The tiles are masks drawn by
`apps/web/scripts/pattern-tile.mjs` (a fixed seed, so they are the same on every
build): a 1180×740 tile from `sm` up, a sparser 430×620 one on phones. It is
decoration: `aria-hidden`, no pointer events, behind all content, and hidden under
`prefers-reduced-transparency`. Header, cards, controls and photo frames are opaque
and cover it, and `ink` and `ink-2` keep 4.5:1 against the stroke colour itself
(S2).

### Category icons

makhzan draws its own icons for a department's groups and categories
(`apps/web/components/category-icons.tsx`; option 3 of the icon pilot, approved
18 November 2026). The style guide, which a test holds every icon to (S7):

- **A 24 × 24 grid with a 2-unit margin.** Drawn inside the 20 × 20 live area, curves
  and arcs included (the test samples them, not just their end points). Only a
  category's leads may run on to the edge, as a wire would, and the owner's ruling
  (November 2026) is that a lead is any straight run that leaves the object: a
  schematic symbol's wire, but also a hose, cable, pipe stub, port or spray. A group
  is an object and keeps to the live area; a curve never reaches the margin.
- **One stroke: 1.5 units, round caps and joins.** 1.25px at 20px, 2px at 32px. No
  hairlines, no mixed weights. A dot is a zero-length segment, as heavy as a line.
- **No fills; `currentColor`.** Outline only, in the colour of the text around it:
  `ink-3` on a tile's white frame, `ink-2` in the browse tree, in both themes.
  The brand orange stays the logo's.
- **Groups are objects, categories are symbols.** A group is a simple silhouette of a
  thing you would hold (a board, a motor, a printer). A category is its schematic
  symbol where electronics has one everyone reads (resistor, capacitor, diode); where
  the symbol is obscure, a package or part stands in (a DIP chip, a 5 mm LED, an
  ultrasonic sensor). The two families look different at a glance.
- **Strokes at least 2 units apart,** so two lines stay two at 18px (review, not tested).

Icons are keyed by category ref, `domain:slug`, never a bare slug (slugs repeat across
departments); a group is a top-level category, so it is keyed by its ref too. Each
department's set lives in `components/category-icon-sets/<department>.tsx`. Every
department with a profile is drawn in full: each group and category in its taxonomy has
an icon, and a group's tile falls back to the department's tile icon only for a ref with
no drawing. Electronics includes Cameras & Imaging, Educational & Robot Kits and Drones &
RC (a quadcopter from above); Photography's categories have no schematic symbols, so they
are the things themselves (a softbox, a tripod, a lens). A department's set is a
batch: a new category in a department fails the test until its icon is added, and so does
an icon for a ref no taxonomy has (none may be drawn ahead). No two icons in the registry may be the same
drawing unless the test's allow-list says they mean the same thing (today five "Other ..."
refs: the four Tools "Other" categories and Machinery's "Other Pumps & Pump Controllers").
A category retired by a merge loses its icon with it (December 2026).

**Department tiles** (`components/department-icon.tsx`, drawings in
`category-icon-sets/departments.tsx`) are drawn in the same style, one object per
department, for tiles and list rows; every department has one, and the tests hold them to
the same live-area and attribute rules as the category icons.
`tests/icon-gallery.test.tsx` writes the contact sheet for review when `GALLERY_OUT` is set.

### Brand

**The logo** ("organizer grid") is a 2×2 parts organizer: three outlined compartments
and one filled burnt-orange compartment, top right. Many shops, one picked. On a 48×48
grid: four 18×18 squares at (4,4), (26,4), (4,26), (26,26), 4px corners, the outlines
3.5px in `ink` (`#15171C` light, `#ECECEA` dark), the top-right one filled with the
`brand` token (`#C2410C` in both themes, named apart from `action` so the mark never
moves with a button). The wordmark is "makhzan" in Archivo 800, letter-spacing −0.02em,
beside the mark; the mark is 1.2em tall, Archivo's cap height plus x-height.
`components/logo.tsx` draws it in the header and footer, the outline in `currentColor`.
The headline is "Find parts and materials across Egypt's suppliers."

**Icons.** `app/icon.svg` is the mark alone, its outline switching ink with
`prefers-color-scheme`. The rasters are drawn by `apps/web/scripts/brand-icons.mjs`: a
32px PNG and a 16/32/48 `favicon.ico` as a rounded tile on `ground`, so the dark outline
reads on a dark tab bar; the 180px apple icon and the 192/512px manifest icons as full
squares (the platform rounds them), plus a 512px maskable one inside the safe zone.
`app/manifest.ts` names the app; there is no service worker.

**Link previews** are 1200×630 cards from `next/og` (`lib/og.tsx`): the `ground`, the
logo top left, an Archivo 800 headline, Archivo 700 for the key figure, Inter for the
rest, the site's domain at the foot and a 6px `brand` bar along the bottom. The site's
card has the headline and the live totals ("N products · N shops · rechecked weekly");
a product's has its title, price range, "at N shops" or the shop's name, and its photo
on the right in a white frame (none if the shop's photo fails, never no card); departments,
categories and shops have their name and counts. Fonts are committed under
`apps/web/assets/fonts` (OFL). Colours come from `lib/brand.ts`, which a test holds
equal to the tokens.

## Rules

Each is meant to be checked by a test.

**Content**
- **C1** Every result, list or grid, shows: title, price (or range), shop name or "N shops", freshness. List and grid carry the same facts.
- **C2** Out of stock is hidden by default; when anything is hidden the page says how many and offers to show them.
- **C2b** Stale (last checked more than 45 days ago: F2's warn tier, `STALE_AFTER_DAYS` in `apps/web/lib/freshness.ts` and `makhzan_schemas/freshness.py`) is hidden by default too, in results (`?stale=all` shows it) and folded on a product page. When anything is hidden the page says how many and offers to show them. A product is fresh when any of its offers is. A direct link always works: a product whose offers are all stale still renders, with the warning, and a stale shop's own page shows its products.
- **C3** No per-unit price is implied beyond what a shop states. Prices are compared by the price of one, as every shop publishes it. Wherever a price of one comes from an offer with a minimum order, the minimum with its total stands beside it ("EGP 0.15 each · min. 10 (EGP 1.50)": box, row, summary, button, bottom bar), and a range reads "each" as soon as any offer in it has a minimum; quantity prices say "each" in their own table. Ranges read "EGP 260 – 400". Prices are the current price only: no struck-through "before" prices, no discount badges, no "save x%" on quantity prices (some shops' before prices are standing markups). A product or offer without a price reads "Price on request", never EGP 0 or "free".
- **C4** Specs and datasheets appear only when the shop provides them, with their source; never an empty or placeholder table. A shop with none, beside others that have some, says so in one line. No brand filter, no Arabic interface text.

**Freshness**
- **F1** Every price shows when it was last checked, relative ("checked 12 days ago").
- **F2** Up to 14 days: quiet (`ink-2`). 15–45 days: muted (`age-muted`). Over 45: a warning, "Price may be out of date", in the `warn` colours, never in `action`.
- **F3** A shop whose data is stale says so on its own page, in plain language.

**Product**
- **P1** Every result opens the product page; nothing in a result links straight to a shop.
- **P2** The comparison list appears only with 2+ offers.
- **P3** All of a product's offers share one list, each row led by its own title (variants differ). Rows must not depend on their neighbours, so variant groups can wrap them later.
- **P4** The only link out of makhzan is to a shop's own page, and it carries `ref=makhzan.merope.dev&utm_source=makhzan.merope.dev&utm_medium=referral&utm_campaign=makhzan` (`lib/shop-url.ts`; the MCP server's results use `utm_medium=ai-assistant`; ChatGPT replaces `utm_source`, so `ref` and `utm_campaign` carry our name too), so the shop's own analytics names us as a source. The one exception is a way to reach a shop, as its details are published (its site, its Facebook, its Google Maps listing): `tel:`, `mailto:`, `https://wa.me/<its number>` and a Google or Apple Maps link, plus the "Something wrong? Tell us" email to makhzan (shop pages) and the report form's "email it to us" fallback. These carry no `ref` (it would break them) and are marked `data-contact`. Files and videos a shop links from its listing are links out too, shown only in that shop's panel: datasheets go through the shop link (with `ref`, as before), videos open their host (YouTube, Vimeo …) with no `ref`, which would mean nothing there, and are marked `data-video`.

**Style and accessibility**
- **S1** Colours come only from the tokens above; no literal colours in components.
- **S2** Text meets 4.5:1 against its background in both themes (3:1 at 24px and up).
- **S3** Prices use tabular figures; part numbers use the monospace face.
- **S4** Touch targets are at least 44px on phones; no horizontal scroll at 320px (checked at 320, 375 and 390px on department pages). A row that scrolls sideways inside itself (a product's shop tabs) is not page scroll; it keeps its items' 44px inside its own box. The phone's filters pill is 44px, and so are the header's filter button and every row, fold and button of the filters sheet.
- **S5** Photos are contained in a white frame in both themes; never cropped.
- **S6** Every shop photo carries, in its bottom-left corner, a badge naming the shop it comes from: an element drawn over the `<img>`, never a change to the image (the photo stays the shop's own file, decision 0003). It is `aria-hidden`, with the shop in the alt text ("<title> — photo from <shop>"). Never on the no-photo placeholder. Frames under 96px (the 72px list-row thumbnail) carry none, and say whose photo it is in alt and title; 96–119px frames carry a compact one.
- **S7** Every category icon is drawn to the style guide (Category icons): viewBox `0 0 24 24`, stroke width 1.5, round caps and joins, no fill but `none` or `currentColor`, plain shapes with no styling of their own, on the grid. Icons are keyed by `domain:slug`. Every group and category in a department's taxonomy has an icon, and no icon exists for a ref no taxonomy has. Shapes, curves and arcs stay inside the live area (a category's straight leads may reach the edge), and the 17 department tiles are held to the same.
- **S8** A full page of results ends on a complete row: the page size (`PAGE_SIZE`, 30) is divisible by the grid's column count at every breakpoint (2, 3, 5), read from the classes the grid renders (`tests/result-grid.test.tsx`), and the browser's layout agrees on search and on a category page (`tests/e2e/search.spec.ts`).
