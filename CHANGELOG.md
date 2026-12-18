# Changelog

Notable changes, newest first. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

**This file cuts the releases.** The newest dated section is the version on `main`. When CI passes
on a commit whose version has no release yet, the _Release_ workflow tags that commit, publishes the
section as the release notes, and gives the commit's images the version as a tag. To release: move
what is under `[Unreleased]` into a new `## [x.y.z] — YYYY-MM-DD` section and merge it. Releasing
does not deploy; see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#releases).

Each section opens with one bold sentence, the headline: it is what the release is read as, here, on
GitHub and on [merope.dev's changelog](https://merope.dev/changelog). `scripts/release.py check`
(run by CI) refuses a section without one.

This file starts at `1.0.0`. Everything before it is in the git history and
[docs/ROADMAP.md](docs/ROADMAP.md).

## [Unreleased]

### Added

- **Shops on the Locafy storefront can be crawled** (a Laravel + Livewire shop platform),
  browsed by category, with product pages for descriptions and photos. The first such shop is
  crawled hidden while its catalogue is studied, so nothing of it is on the site yet.
- **Magento 2 shops can be crawled** through their storefront GraphQL API, by category, with
  brand, specifications and description read from each product page. Every GraphQL request is
  paced and checked against the shop's robots.txt like any page, and counts on /how-we-crawl.
- **Security Cameras**, a Security category (owner, 2026-12-18): CCTV, IP, dome and bullet
  cameras, until now uncategorised or filed as webcams or tripods. The shops' crosswalks fill it.
- **Keyboard Parts & Accessories**, a Computer Hardware category (owner, 2026-12-16):
  keycaps, switches, stabilizers, pullers and wrist rests, until now uncategorised or filed
  as keyboards. The shops' crosswalks fill it.
- **PC builds a shop files under nothing are Desktops.** A WooCommerce source takes
  `type_categories`, the category a product type is read as filed under when the shop names
  none, and any source takes `skip_titles`, titles never stored (a PC configurator's pages).
- **AI matching serves computer hardware** (owner, 2026-12-15). `policy.DOMAINS` is now
  electronics and computer hardware, with /how-we-use-ai's departments changed with it.
  The department's own checks, candidates and pass marks (p3) apply; the first daily run
  records its baseline and its existing listings are queued with `./makhzan ai backlog`
  and scored on the desktop. The three shops added the same day stay out
  (`ai_matching = false`) until their first crawl is analysed.
- **Used stock is listed as used, and never priced as new.** A listing is now new,
  used, refurbished or open box, as its shop marks it: a used category, a product
  attribute such as "Condition: Pre-Owned", or, at a shop that states it there,
  words in the title. Listings of
  different conditions are never one product, so a used card's price is never a
  new card's lowest. Anything not new carries a "Used" (or
  "Refurbished", "Open box") badge on result rows, product pages and offer rows.
  The API and the MCP server return each product's condition and take a
  `condition` filter. Every existing listing stays new until its shop's
  configuration says otherwise. [Decision 0007](docs/decisions/0007-listing-condition.md).
- **A WooCommerce shop that closes its API can still be listed, from its catalogue pages.**
  A new `woocommerce_html` adapter reads the shop's own product listing pages, the
  pages its robots.txt welcomes, when the shop no longer allows its REST API. Its
  listings keep their product ids, prices, stock and categories, and what the API
  gave beyond the card (description, specs, brand, photos) is kept and refreshed
  from product pages a few a day. A shop that hides sold-out products shows them as
  out of stock for one more sweep, then no longer: the listing comes back when the
  shop restocks it.
- **makhzan is in Claude's and ChatGPT's directories.** Add it from its
  listing in either app and ask about a part; no address to paste. [For AI assistants](https://makhzan.merope.dev/for-ai-assistants)
  has the steps.

### Changed

- **A shop with many branches lists two, then "Show N more branches"**, instead of every
  branch at once.
- **Product pages no longer repeat the shop's name** above its description ("From Shop's
  listing"): the shop's tab, or the offer above, already says whose it is.
- **Search shows used, refurbished and open-box products beside new ones, and the filters
  panel lets you leave any of them out** (owner, 2026-12-16). "Condition" has a checkbox per
  condition, all ticked, with how many products each adds; until now it was a "New only"
  box, ticked by default. The API's and the MCP server's `condition` default to `all` to
  match, and the API takes several, comma-separated.
- **Every shop in a product's offers has a tab under "What the shops say"** (owner,
  2026-12-16). A shop that gave no description or specs says so in one line; until now it
  was left out, which looked like a mistake. The page still opens on a tab with something
  in it, unless the visitor picked that shop.
- **About, FAQ, Contact, For suppliers, Privacy and Terms now read like How we crawl**
  (owner, 2026-12-16): a contents list beside the text, "Last updated", and links to the
  related pages. Every static page is drawn by the one article system, and a test keeps it
  so. In the footer, "Made by Merope" sits under the logo.
- **The admin's AI page is laid out per department, and shows what is being scored now and
  what comes next** (owner, 2026-12-16). Each department served has its own section: its
  pipelines and stage chains, its decisions with what the last live regroup found of its
  "same" ones and why the rest were blocked, its audit with the current judge's figures (not
  only the retired judge's), and every stage of its queue, an empty one too, by priority and
  reason, with leased jobs and who holds them, dead jobs, the oldest queued, the jobs done in
  the last hour and an estimate of when it empties at that pace. A "Now and next" tile says,
  per model, what is leased and what is leased next. The "Review AI merges" list is gone (it
  showed too little and changed at every refresh); revoke a decision with
  `./makhzan ai revoke`. `./makhzan ai status` prints what it did; its `--json` and the
  broker's status gain `queue_bands`, `done_1h`, `leases` and `rescore_due.by_pipeline`. The
  page loads no slower: measured on a production copy with 260,000 jobs queued.

- **A graphics card's OC version no longer matches the plain card** (owner, 2026-12-16).
  The first audit of live computer-hardware merges found OC cards joined to titles that do
  not say OC (one pair 85,000 against 68,000 EGP); makers sell both under their own SKUs.
  OC on one side only is now a difference for graphics cards ("OC", "Overclocked", or an
  ASUS "O16G" code); standing merges it refuses come apart at the next regroup. On the
  labelled pairs it splits 3 of 76 graphics-card pairs labelled the same, where a shop left
  OC out; 10 of 124 live graphics-card merges had OC on one side only.
- **The admin's Overview and Crawl pages reuse the product-details summary for five
  minutes.** On production, while a rebuild ran, its coverage and product-page queue
  counts took seconds a view (they read every active listing's attributes). Pausing or
  resuming a shop reads it again at once; `make status` always reads it fresh. The
  product-page queue count behind it also reads each listing's attributes once, without
  the stored page text, about four times faster on production (identical counts).
- **The admin's AI view loads in a fraction of the time.** Measured against a production
  backup with a queue of about 320k jobs: 2.9 s a view before, 1.8 s when its counts are
  read and 0.18 s otherwise. "Re-scores due" (`makhzan_schemas.ai.status`, also
  `./makhzan ai status`) read every open job to tell which due pairs had one; it now looks
  those pairs' jobs up by pair, and loads content hashes and field maps only where D30 may
  keep a decision. The counts and the status text are unchanged (tested against the
  previous code). The dashboard reuses them for up to a minute, and forgets them when a
  decision is revoked there. Two small indexes (migration `daf2573fc854`, built
  concurrently): `ai_scores(scored_at)` for the 24-hour and 7-day score counts, and the
  listings an AI decision linked, for the AI merges. The search index's stats are asked
  in a thread, so a slow Meilisearch no longer holds every page.
- **The admin's overview loads in about a quarter of a second, not seconds.** Its AI tile
  read the whole AI status, re-score and audit counts included, to show the mode, the queue,
  the workers and the open flags; it now reads just those (the same numbers). Measured on a
  production backup: 2.2 s to 0.25 s a load. The health checks and the worker-queue length
  are asked while the queries run, two at once, the nav counts are read once a page, and
  the Redis and search-index checks no longer block other requests while they wait. The
  stylesheet and script are cached by the browser between pages (their URLs change with
  each deploy). Nothing shown changes and nothing is cached server-side.
- **Computer hardware has its own AI pass marks (policy p3).** Its second
  judge passes at 0.92 instead of 0.95; the first stays at 0.578. Electronics
  is unchanged: its decisions replay identically under the old and new policy.
  Nothing is re-scored; existing decisions keep the policy they were made
  under until they are next written. The import's `--policy` default is now
  `p3`.
- **Computer hardware knows more colour names.** Makers' names such as Rose,
  Lilac, Lavender, Mint, Navy, Teal and Graphite now count as colours (Graphite
  as black), and "Arctic" names a white edition unless it is the maker ARCTIC or
  "Arctic Grey", so a rose webcam is no longer matched with a graphite one.
  A colour before "linear", "tactile" or "mechanical switches" is a switch, not
  the product's colour. Electronics is unchanged.
- **Finding AI candidates is about twenty times faster, with the same results.**
  A pass over every computer-hardware listing takes under a minute instead of
  about 18, and electronics' 17 seconds instead of 69: each listing's title is
  now compared only with its own department and category, what the checks read
  from a listing is read once, and the nearest are drawn without sorting every
  one. On a copy of the production catalogue the candidates, refusals and kept
  pairs are byte-identical to before.
- **The AI judges no longer score a pair's second reading order when the first
  already refuses it.** In a deciding stage, an order scored below the stage's
  pass mark, or below the judge's confident-no floor where that is lower, settles
  the pair as "not the same"; the worker stops there and the broker counts the job
  done. One order never says "same", and the audit still scores both orders.
  Replaying every stored electronics decision gives the same outcomes, deciding
  stages and confident "no"s, with about a quarter fewer requests. The worker
  image changes: the worker containers must be recreated from it.
- **AI matching has its own prompt and vetoes per department, ready for computer
  hardware.** Each department now names its own prompt, the checks that refuse a
  pair before any model sees it, and its own pipelines, and a decision acts only
  inside its own department. Electronics is unchanged: the same prompt, versions
  and checks, and on a copy of the production catalogue the same candidates, vetoes
  and products, so nothing is scored again. Computer hardware's checks (colour,
  CPU packaging, capacity, memory kits and speeds, wattage, model suffixes,
  bundles, plugs, laptop SKUs, listings selling several options) are built and
  measured, with its judges reading electronics' prompt under their own version;
  on labelled pairs they kept every wrong merge out. A second round chooses a
  listing's nearest titles among the pairs no check refuses, treats a laptop's or
  desktop's unnamed colour as unknown (the owner's decision), refuses a different
  CPU or graphics chip and colour editions named by a word, and reads model
  suffixes and laptop SKUs more carefully: on 198 fresh labelled pairs it merged
  63 right and none wrong, against 60 right and 1 wrong before. It is not yet
  served: that waits for the owner's approval and its backlog's scoring. [AI matching per department](docs/ai/departments.md).
- **Computer hardware can be switched on for AI matching in one change.** Everything
  that assumed one department now follows the served departments: the backlog import
  takes `--pipeline` (`match`, electronics, stays the default), the first daily run
  after a department is added records its baseline instead of offering its whole
  catalogue, the audit no longer offers a department's checked pairs again, and
  status and the admin page show decisions and audits per department. The
  /how-we-use-ai page has its computer-hardware text written, shown only while the
  department is served: a test holds the page's departments to the pipeline's, so
  the page cannot claim it early. Nothing is served yet. [The enable-day runbook](docs/ai/departments.md#7-enable-day-runbook-computer-hardware).
- **Products a shop files under the wrong heading land in the right category.**
  When a shop's category holds more than one kind of product, such as development
  boards and radio modules listed under its "Sensors", the products that are not
  that category's main kind are now filed by their title, within that one shop
  category only. About 1,200 products in 21 shop categories move to where the
  same products from other shops already are, on each shop's next crawl.
- **A tidier category tree.** Categories that held only a handful of products are
  merged into the neighbour they belong with: hoists and trolleys are one category,
  industrial sensors another, gate, globe and check valves a third, and so on, 74
  in all, across fifteen departments. Groups left with a single category are folded
  into another, so Garden and Lifting & Rigging are now one list each. The
  catalogue now has 225 categories in 61 groups, from 299 in 75. Electronics, Tools
  and Computer Hardware are unchanged. An old category's address takes you to the
  one that holds its products now.
- **Search reads values however a shop writes them.** "100uF" now finds
  capacitors listed as "100µF", "0.1uF" finds "100nF", "10k ohm" finds "10KΩ",
  "1/4w" finds "0.25W", "2.2ah" finds "2200mAh", and "4s lipo" finds the
  packs titled "Lithium Polymer 14.8V". Searches for part numbers are
  unchanged. See [How search ranks results](docs/search.md#6-spec-normalisation).
- **Links to shops name us by our address.** They now carry
  `ref=makhzan.merope.dev` and `utm_source=makhzan.merope.dev`, so a shop that
  has never heard of makhzan can tell who sent the visitor, plus
  `utm_campaign=makhzan`, which keeps our name in a shop's analytics when
  ChatGPT replaces the source with its own. Links the MCP server gives to
  makhzan's own pages are tagged too, so we can count the visits assistants
  send.
- **Search puts what you are looking for first.** When most of the products
  matching every word of a search fall in one category, that category's best
  matches now lead the results: "lipo battery" lists batteries before a "Lipo
  Battery Charging Cable". Nothing is hidden: every other match is still there,
  in the same order, and the counts are unchanged. It applies to "Best match"
  only, not to part numbers, a search already narrowed to a category or
  department, or another sort; the website and the MCP server's
  `search_products` both get it.

### Fixed

- **A shop that refuses the crawler is asked twice a night, not once per category** (owner,
  2026-12-18). When a shop answers two requests in a row with 403 Forbidden, the night's run
  stops there and sends it nothing more, picking up where it left off the next night. One
  refused page alone is still just that page's error. A new shop behind a filter that turned
  the crawler away used to be sent one request per category, every one refused.
- **A shop whose pages fail now and then is read through** (owner, 2026-12-18). A page that
  answers a server error is asked once more before it counts, and up to three such pages a
  night are set aside while the crawler goes on, so a few flaky pages no longer stop the
  whole shop for the day.
- **One broken page no longer costs a shop three nights** (owner, 2026-12-16). When a shop
  answers a page with a server error, the crawler tries one page of another category. If it
  loads, only the broken page is passed over and only that page waits out the shop's
  `Retry-After`; if it fails too, the shop is left alone as before.
- **WooCommerce descriptions no longer show page-builder code.** A shop whose WPBakery
  builder is not loaded for the Store API returns its shortcodes unrendered
  ("[vc_row][vc_column]…"), and they were kept as the shop's words; a "raw HTML" element
  came as one long base64 string. The tags are now dropped, a raw HTML element is decoded
  (it can hold the whole description, its spec table and datasheet links), and a toggle's
  title is kept. Stored descriptions are corrected by each shop's next sweep.
- **One page a shop refuses no longer stops that shop being checked.** When a
  shop answered the same catalogue page with an error night after night, and
  asked us to wait a day each time, we asked for that page first every night
  and read nothing else of the shop. Now a page that fails three checks in a row
  is passed over and the rest of the shop is read once its wait is over. A
  check that passed a page over takes nothing off the site for being unseen. A
  shop's request to wait is now remembered when the crawler restarts, so we
  never come back before the time it asked for.
  See [A page that keeps failing](docs/crawler-scheduling.md#a-page-that-keeps-failing).

- **Shops are no longer dropped from a nightly crawl by our own pauses.** The
  product rebuild and the AI candidate job, which run several times during the
  nightly crawl, used to freeze every crawl in progress for two to three
  minutes at a time. A request caught in a freeze timed out though the shop had
  answered nothing late. One timed-out request can fail a shop's whole run, and
  for shops whose run must read every collection in one go, that meant no
  update at all on most nights. Both jobs now run in a process of their own,
  so the crawls keep going while they work. The worker also logs any pause
  longer than 5 seconds.

## [1.1.0] — 2026-12-09

**One filter panel on every list, a price sort that really sorts, and a Drones & RC category.**

### Added

- A **Drones & RC** category, under Motors & Actuators in Electronics, for the
  parts you build a drone or an RC model from: propellers, ESCs (speed
  controllers), flight controllers and power distribution boards, frames, RC
  transmitters and receivers. Before, these were spread across Modules, Motors
  and Mechanical Parts, or had no category at all. Brushless motors stay in
  Motors and LiPo batteries in Batteries & Chargers. Listings move into it as
  each shop is next checked.
- One more electronics shop in Cairo, its catalogue arriving over its first
  week of checks.

### Changed

- **Search finds products by their category's name, in English and in Arabic.**
  An Arabic search for a kind of tool, such as "شنيور" (drill), "صاروخ"
  (angle grinder) or "طفاية حريق" (fire extinguisher), used to find nothing
  where the shops list those products in English; it now finds them. A product
  named for the words you typed still comes first.

- All the filters are in one place: the filter button at the end of the search
  field, its badge counting the filters in use. It opens one panel (a sheet from
  the bottom on a phone): the shop you are searching in, In stock and Checked
  recently, Sold by 2+ shops, the price, and the category. Pick "All departments"
  or a wider place, or untick the shop, to search wider. Nothing changes until you
  press Show results or close the panel, which searches the words in the field
  with the filters together; closing it without changing anything just closes it.
  The filter chips above the results and the "Category, price" side panel are
  gone; the sort and list/grid stay above the results. This works with JavaScript
  off.
- Picking a category works the same on every page that lists products: search,
  departments, categories and shops all have the same category tree in the
  filters panel, with every department, group and category, so you can narrow to
  a whole department or a group too. Its counts are how many of your current
  results each one holds.
- On a phone, a "Bearings · Filters" button at the bottom of every list opens the
  filters, on search and shop pages too. It replaces the Browse button and its
  sheet.
- Searching or filtering on a department, category or shop page stays on that
  page instead of moving you to the search page.
- The category list beside a department page keeps your filters and search when
  you follow its links, and counts what they leave.

### Fixed

- With JavaScript off, a search from the filters panel lands on a short, clean
  address (`?q=relay&in_stock=all`) instead of one carrying every control's raw
  value (`in_stock=true&in_stock=all&min_price=&max_price=`).
- Sorting search results by price, number of shops or last checked now really
  orders them. "Price low first" used to show prices like 230, 23, 25, 53.79, 10,
  15; now results that match every word you typed come first, cheapest first, then
  those matching fewer words, also cheapest first. The same applies to the MCP
  `search_products` tool's sorts. "Best match" order is unchanged.
- A new search keeps where you are. Searching from a category page used to search
  its whole department, and searching from filtered results kept only the query.
  Now the category, department or shop you narrowed to is kept, and the search
  field says so ("Search in Bearings"). In stock, Checked recently, 2+ shops and
  the sort are kept too; a price range you did not just set is not.
- Department and shop pages have one search box, not two.
- The category list in the filters no longer stops at 100 categories.
- The search page's heading names the category you narrowed to.
- The count under a department or category name now matches the products listed
  below it.

## [1.0.0] — 2026-12-08

**makhzan's first release: one place to search what Egypt's hardware and electronics shops sell.**

### Added

- Search across the public catalogues of shops in Egypt, by name or part number,
  with each result showing who has it, at what price, and whether it is in stock.
- Departments well past electronics: tools, electrical, piping, timber, welding,
  safety gear and more.
- One page per product when several shops sell the same part, matched by part
  number and, where listings name it differently, by local models.
- Price history on every product, and results not checked recently marked as such.
- Shop pages with contact details, and links to shops tagged so they can see the
  visits makhzan sends them.
- An MCP server, so Claude, ChatGPT and other assistants can search makhzan.
  Read-only, no account. See [/for-ai-assistants](https://makhzan.merope.dev/for-ai-assistants).
- Open source under Apache-2.0.
