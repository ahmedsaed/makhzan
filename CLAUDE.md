# CLAUDE.md

Working notes for this repo. Read this before changing ingestion, taxonomy, or
grouping — several things here are non-obvious and have already caused wrong
diagnoses.

## What makhzan is

An English-language **directory / discovery** aggregator for Egyptian hardware
suppliers (supplier titles may be Arabic; the interface is not). It finds products across supplier catalogs and hands the buyer off to
the supplier. There is no cart, payment, or delivery, and adding one is out of
scope — see `docs/PLAN.md`.

## Layout

```
apps/web         Next.js consumer frontend (pnpm, shadcn/Base UI, English only, dark mode)
apps/api         FastAPI read-only API over Postgres + Meilisearch; app/mcp is the public
                  MCP server for agents, its own service (docs/mcp.md)
apps/ingestion    Arq worker: source adapters -> normalize -> upsert -> review queue;
                  admin/ is the internal dashboard (Tailscale only, docs/admin.md)
apps/fetcher     Crawl fetcher: sends a site's relayed requests (docs/crawler-fetch-broker.md)
packages/schemas  SQLAlchemy models, Alembic migrations, taxonomy, grouping, search contract
ml/               AI matching: the worker (makhzan_ml/worker), its images and tests;
                  deploy/home-server/ is the home server's stack; experiments/ is research only
scripts/          Operational scripts (deploy, backup, probes, release.py for CHANGELOG.md)
config/           sources.example.toml only; the real configuration is ../makhzan-config (private)
```

`apps/api` and `apps/ingestion` share the schema through `packages/schemas`, which
is a path dependency installed in develop mode. Each Python project has its own
Poetry virtualenv — there is no single root env.

## Commands

`make help` lists everything. The common ones:

```bash
make setup                      # .env + services + deps + migrations, from a clean clone
make test                       # every Python test suite (ingestion + api + ml/tests)
make lint                       # exactly what CI checks
make api / make web / make worker
make sources                    # seed the sources table from sources.toml
make ingest SOURCE=<source-id> LIMIT=10
make reindex                    # rebuild products + search index
make status                     # crawler progress, recent runs, catalog health
make freshness                  # requests, staleness, changes found, false archivals (read-only)
make categories-seen            # products a shop lists under several categories (read-only)
./makhzan status                # the same report, plus containers/health/crawl flag, from production
./makhzan crawl off|on          # the crawl-wide pause (database flag, no recreate)
./makhzan shop pause|resume ID  # one shop's pause, over sources.toml's `enabled`
make admin                      # the admin dashboard on :8200 (docs/admin.md)
make ai ARGS="status"           # AI matching: workers, mode, backlog, decisions (./makhzan ai ...)
./makhzan ai import DIR         # load a backlog scored elsewhere: scores, then decisions
make broker                     # the AI broker on :8100
make mcp                        # the MCP server on :8001/mcp (docs/mcp.md)
```

**Agents get the MCP server, not the REST API.** `/api` is the web app's backend:
no OpenAPI or docs are served outside `make api` (`API_DOCS=1`), and nothing
advertises it. The MCP tools (`app/mcp/server.py`) read through the API's own
search reader and router coroutines, never the models, so every hidden-shop and
archived-listing filter applies to them unchanged; a new filter belongs in the
router, where both get it. Their defaults mirror the website's (in stock, recently
checked; `apps/web/lib/results-query.ts`): change one, change both.

Completing a cycle resets the cursors, which would otherwise erase the evidence
it happened, so the run's `stats.cycle` records when it started, finished, how
long it took and over how many partitions. That is what makes past sweeps
comparable — the cycle in flight tells you nothing on its own.

`stats.pacing` (`makhzan_schemas/crawl.py`) is what each run actually sent — requests, retries and robots.txt included, and the gaps between them per host, measured at `worker/http.py`'s `take_turn`, the per-host gate that holds every request to the source's pace — and is published to shops on `/how-we-crawl#activity`, so never add errors or status codes to that endpoint. That holds only because nothing reaches a shop any other way: the client does not follow redirects itself (`make_client`), `_request` follows each hop through `take_turn`, robots-checked and logged, and every per-host table keys on `host_of()`, which folds case and default ports so robots.txt and the pages share one gate. It and `stats.requests` go on the run's row with every per-page commit (the pipeline's `checkpoint`), not only when the run ends, so a run a deploy cuts off still publishes what it sent. The one exception is the probe (`worker.probe`, from `./makhzan probe` or the admin dashboard's Probe): its requests pass the same `take_turn` gate but belong to no run, so `stats.pacing` and /how-we-crawl do not count them; the dashboard's job keeps their pacing on its `admin_actions` row, and the command-line probe records them nowhere.

`make status` is the first thing to run when a sweep looks stuck or a catalog
looks wrong: it reports per-source partition progress and resume points, each
source's crawler identity and whether its last run was signed, recent runs with
their errors, uncategorized/unpriced counts per supplier, the review
queue, and whether the search index has drifted from the database.
Before investigating a line that looks wrong, read `docs/status-known-normals.md`
in the private configuration: what status shows that is normal, and when it is not.

**The status report is one module, `worker/status.py`**, so the admin
dashboard renders exactly what the terminal prints: each section is a
`collect_<section>()` returning data and a printer of the same name.
`scripts/status.py` only runs it. Add a section as both, never as SQL in the
dashboard.

**The admin dashboard** (`apps/ingestion/admin`, `docs/admin.md`) is its own
compose service from the ingestion image, bound to `ADMIN_BIND` on the
server's Tailscale address like the broker, one password (`./makhzan admin
password`). Every action calls the CLI's own function (`worker.reports`,
`worker.overrides`, `worker.ai`, `worker.pause`) and is audited in
`admin_actions`; jobs that take time or talk to shops (a `limit=` run, the
probe, a regroup dry run) are queued to the worker (`worker/admin_jobs.py`),
never run in the page's process. It deploys and restarts nothing.

**Pausing lives in the database** (`worker/pause.py`): the crawl-wide
`worker_state["crawl_pause"]` over `CRAWL_ENABLED`, and `sources.paused_at`
over sources.toml's `enabled` (the sync never writes it). `refresh_all` and
`crawl_source` skip a paused shop, and a full run checks before every page and
stops there, cursors kept; `limit=` runs and the probe still work.

## How ingestion works

A source is split into **partitions** — independently pageable slices. WooCommerce
partitions by stock status; the marketplace and the Odoo shop partition by category (which is
also how their listings get categorized); a Shopify feed is one partition. A Wix
Stores shop partitions by its configured gallery pages, read from the JSON each
page embeds (`?page=N` is cumulative — page 2 repeats page 1 — and
`comparePrice` is the *sale* price), merchandising galleries such as "New
Arrival" carrying no category, then a products-sitemap pass that creates nothing
but reports, in `stats.source_report`, any product no gallery showed.
An OpenCart shop on the Journal 3 theme (`worker/sources/opencart.py`) partitions
by **leaf** category (a parent's page repeats its children's products), keyed
by SEO path or id path (`107_75`), plus Journal's "All Products" page
(`route=product/catalog`) as the whole-shop pass; the page after the last has
no grid, and `python -m worker.sources.opencart <base_url>` lists the leaves
from the shop's sitemap page for a crosswalk's `partitions`. Its details
stage reads the product page by id (`card_hash` token: Journal shows no
last-modified stamp); the page's Model/MPN/EAN lines are kept as plain
attributes, never an identifier, as one shop copies them between products.
No shop uses it yet.
A shop on the Locafy storefront (Laravel + Livewire; `worker/sources/locafy.py`,
`locafy`) is browsed by category only: `/products` pages only through Livewire,
which robots.txt closes, so there is no whole-shop pass. A parent's page repeats
its children's, so partitions are the leaves plus the parents the shop files
products under directly, keyed by slug path (`components/capacitors`; the URL
takes the last slug, and `category_parent` reads the tree off the key);
`python -m worker.sources.locafy <base_url>` prints the tree from the mega
menu's JSON. A page past the last answers 200 with no cards. Archive candidates
are held by the products sitemap and confirmed on their product page (price and
stock from its JSON-LD; the listing keeps its stored change token, so the
details stage does not take it for changed). The details stage reads the product page by URL
(`card_hash` token: the sitemap's `lastmod` is refreshed nightly for nearly
every product, so it says nothing); the page's SKU, repeated as JSON-LD `mpn`,
is the shop's own code and its `brand` the shop's name, so neither is read as
an identifier. **A new category is not crawled until a person adds it to the
crosswalk's `partitions`**, and crosswalk drift cannot see one (it reads only
what a sweep visited). So a `census` partition, swept last, reads the products
sitemap and the home page's menu (two requests a cycle, creating nothing:
sitemap presence is never a sighting) and puts in `stats.source_report`, as
`warnings` for `make status`, every menu category no partition sweeps and, in
the run whose sweep completes the cycle, every sitemap product no sweep saw
(the base hook `cycle_swept`, told before confirmation). Until a person acts on
it, a product that moved into an unswept category is an archive candidate every
cycle: the sitemap holds it, its page is read (`confirm_pages`, 20 a run) and it
is kept, priced and in stock, with its old category. More of them than the
confirmation can read before its hold runs out (three runs held for room, about
60 pages) are archived unconfirmed, though in stock; they come back, same
listing and product, once the category is swept. That gap is accepted, not
fixed: the census is how it shows up.
A WooCommerce shop whose robots.txt closes `/wp-json/` is read from its HTML
catalogue instead (`worker/sources/woocommerce_html.py`, `woocommerce_html`):
one partition, the shop archive (`shop_path`, `/shop/` by default) paged as
`/shop/page/N/`, 404 past the last page. Each card's classes carry the Store
API's product id (`post-<id>`, so a switched source keeps its listings and
products), its stock (`instock`/`outofstock`/`onbackorder`) and every category
as `product_cat-<slug>`; the page's own category list (the Product Categories
widget, or a `product_cat[]` filter form) names the slugs, and a slug it does
not name keeps the stored category (`knows_category`). No description, specs,
brand or gallery on a card: those are the details stage's (product page by URL,
no change token, so new listings first, then by age). A shop that hides
out-of-stock products from its catalogue never shows them on a card, so its
archive candidates last read in stock get their product page read
(`confirm_pages` a run, kept as out of stock or archived on a 404), and those
already out of stock archive without a request; they come back, same listing
and product, when restocked. Before switching a source from `woocommerce`, run
`python -m worker.details_seed <source> --apply` once: it moves what each
listing shows (description, specs, brand, gallery) under `attributes.details`,
dated by `last_verified_at`, or the first sweep would erase it.
A Magento 2 shop (`worker/sources/magento.py`, `magento`; the Magento shop) is
read through its storefront GraphQL API: one `POST /graphql` per page of
`products(filter: {category_id})`, partitioned by the configured category ids
(the crosswalk's `partitions`, keyed by id, as OpenCart's id paths are), each
ended by GraphQL's own `total_pages`; `store_code` is sent as the `Store`
header and, with `store_code_in_url`, is in product URLs (`/en/<key>.html`).
**The POSTs are pages to the shop:** they go through `_request` like a GET,
so each waits its turn at `take_turn`, is checked against robots.txt on its
full URL, follows redirects hop by hop and is logged in `stats.pacing`.
GraphQL gives no brand or specs, so the details stage reads the product page
(JSON-LD brand, the "More Information" table, the description). Its change
token is a card hash: Magento's `updated_at` would be one, but the Magento
shop's nightly import stamps every product at once. GraphQL, like the
shop's own listings, leaves out-of-stock products out, so archive candidates
are confirmed by product page as `woocommerce_html`'s are (kept out of stock
from the page's JSON-LD; archived on a 404, or on a redirect robots.txt will
not let us follow, which is where the Magento shop sends an unknown URL).
A parent category repeats its children: configure the parent only where it
holds products no child does, with `prefer` ranking the children (no shop
tree is read).
Adapters implement `partitions()` and `fetch_page(partition, page) -> Page`.

**Suppliers are data, not code.** The worker builds its adapters from the
`sources` table (`registry.build_adapter`): a row names an adapter type — or an
import path, for one kept in another package — and its config is passed through
as constructor arguments, so an unknown key is an error rather than a setting
silently ignored. The table is seeded from `sources.toml` by `make sources`,
and in production by the `migrate` service on every deploy.

**`listed = false` crawls a shop without showing it** (`Source.listed`, a
column like `enabled`, rewritten by every sync). The source is swept as any
other: runs, cursors, archiving, rechecks, the details stage and
`categories_seen` all run, so its data can be studied before it goes public.
Nothing of it reaches the public: the regroup reads only `Listing.is_public()`
(active *and* from a listed source), so its listings make, join and change no
product and are never indexed; the AI producers skip them and the broker
cancels a job naming one; every API read of offers, a listing, a shop or a
count filters on `Listing.is_public()` / `listed_source()` /
`Supplier.is_shown()` (a shop is hidden when every source naming it is
unlisted), and a product's photo from a hidden shop is not shown either. Those API filters are needed, not belt and braces: a hidden
listing keeps the `product_id` it had, exactly as an archived one does. So
**listed → hidden** at the next regroup is "as if archived": its listings
leave their products, a product nobody else offers is emptied
(`delisted_at`, an EMPTIED event, "no longer listed", never deleted), a
shared one just loses the offer; **hidden → listed** groups them normally and,
through that kept pointer, revives the same product ids. Both take effect at
the next rebuild and reindex, not at the sync. /how-we-crawl still names a
hidden shop: we do crawl it. `make status` (SWEEP PROGRESS, CATALOG) and the
dashboard's Crawl and Catalog pages mark it hidden.

**`ai_matching = false` keeps a shop out of AI matching, hiding nothing**
(`Source.ai_matching`, rewritten by every sync like `listed`; owner,
2026-12-06, for shops with Arabic-only titles until cross-language grouping is
tested). Its listings are shown, searched and grouped by the rules and rulings
as usual, but AI matching treats them as it treats a hidden shop's, through
one predicate, `models.ai_source` (listed *and* not opted out): the producers
(candidates, backlog, re-scores, audit) skip them, the broker cancels a job
naming one ("a listing's source is out of AI matching"), the regroup's AI phase
reads no decision involving one, neither a "same" nor a judge-floor "no"
(its `effect` reads `inactive`), and `./makhzan ai import` stores such a
pair's scores but writes no decision. Flipped back, its listings are new to
`ai_listing_state` and offered then. `make status` SWEEP PROGRESS and the
dashboard's Crawl page say "no AI matching". AI matching serves electronics
and computer hardware (`policy.DOMAINS`, since 2026-12-15), so for a shop with
listings in neither this changes nothing until departments widen: it is a guard. No judge reads its
listings, but one the rules grouped with an eligible listing moves with that
cluster when an AI "same" between eligible listings joins it to another
(owner, 2026-12-07: acceptable; every veto is still checked against it). An
image older than this column refuses the key as adapter config, so publish the
code before the configuration that uses it.

**A shop's contact details have two writers, merged per field.** What a person
read where the shop's details are published (its site, its Facebook, its Google
Maps listing, which the shop may not have claimed) goes in its
`[source.supplier]` table (phone, whatsapp, email, address, maps_url,
opening_hours, branches), with `[[source.supplier.contact_sources]]` saying
where and when each field was read: every field named by exactly one source, so
the page can say "address from Google Maps" rather than call it the shop's.
`SupplierInfo` validates them and normalizes numbers to E.164. `worker.sources.sync`
writes every one of those columns on each deploy, so the file is their only
writer and removing a value clears it. The crawler's reading of the shop's
JSON-LD lives apart, in `Supplier.contact`. `makhzan_schemas.contact.resolve_contact`
merges them — listed wins, the crawler fills gaps, the address (with area,
governorate and map link) as one — and is the only thing that should read
either for display.

**The real configuration is not in this repository.** `sources.toml`, the
crosswalks, their tests and a bespoke adapter (named in `sources.toml` by
import path) live in the private `makhzan-config` repository, checked out
beside this one. `make` finds it at `../makhzan-config` and points `MAKHZAN_SOURCES`, `MAKHZAN_CROSSWALKS` and
`PYTHONPATH` at it; production mounts it into `migrate` and `ingestion`. Without
it a clone runs on `config/sources.example.toml`. A crosswalk fix is a commit
there, not here. A source id is stored on every listing, run and cursor —
renaming one orphans all three.

These notes name suppliers by role, not by name: **the marketplace** (a
bespoke, multi-vertical catalogue, the largest source), **the Odoo shop**, **the
Shopify shop**, **the Wix shop**, **the Magento shop**, and WooCommerce **shops 1–5**. The key is in the private
configuration's README.

**Browsing by category can orphan stock.** A shop's category pages need not cover
its catalogue: 8 of the Odoo shop's 2,875 products are filed under nothing, so partitioning
on categories alone would stop seeing them and a completed cycle would archive
them — real stock, deleted, silently. That shop therefore also sweeps `/shop`, and
`OdooAdapter` sweeps **leaf** categories only, because a parent page repeats
everything its children list and the two need not map to the same leaf. (A shop
whose parents hold products directly sweeps them too, and the multi-category
rule below files a product seen under both by the child.)

Before switching any source to category partitioning, crawl every category once
and diff the product ids against a whole-catalogue sweep. That is the only way
the gap shows up, and its cost is one crawl.

**A sweep that carries no category must not erase one.** The whole-shop pass has
no category to offer, so `SourceAdapter.knows_category(raw)` returns False for it
and the pipeline leaves the stored category alone. Returning True — the default,
and what every category partition returns — means "I was in a position to know,
and there is none", which *does* clear it, so a supplier dropping a category is
still visible. Without this the /shop pass would blank the category on all 2,867
products the category pass had just set.

**On an authoritative source, only a mapped category knows.** A product can sit
in two categories, one the crosswalk maps and one it does not, and then whichever
partition was swept later decided: the unmapped one cleared what the mapped one
had just set (the Odoo shop's servos, SG90 and MG996R among them, lost their
category this way). So when `authoritative_categories` is set and the listing's
own category misses the crosswalk, the pipeline treats the sweep as not knowing:
it leaves a stored category alone, and a listing with none stays uncategorized
(never inferred). A mapped partition still sets the category, and the whole-shop
pass still never clears one. The cost: a product the supplier *moves* from a
mapped category to an unmapped one keeps the old category until a mapped one
says otherwise. Tag-cloud sources (`authoritative_categories` False) are
unchanged — a miss there falls through to inference, and "I was in a position to
know, and there is none" still clears.

**A product filed under several categories gets one, from the set it was seen
under** (`worker/categories_seen.py`, owner, 2026-11-23). On the Odoo and Wix
shops (`records_categories_seen`) it used to take whichever partition was swept
last, so some flipped every cycle and each flip re-queued AI scores (the category
is in the prompt). Full-run sweeps of a category partition record
`attributes.categories_seen` per `cycle_started_at` (this cycle and the last;
unmapped and ignored names too; carried over by `_upsert_listing` like the
details), and every sweep that knows the category, `limit=` runs included, files
the listing by `categories_seen.choose` over the **union** of both kept cycles,
deterministically, no AI, never by sweep order:

1. Unmapped and ignored names drop out.
2. Of a name and its ancestor, the more specific stays: by the shop's own tree
   (`SourceAdapter.category_parent`; `OdooAdapter` reads it off slugs that embed
   the path, as the second Odoo shop's do, and the Odoo shop's SEO slugs give
   none), then by our taxonomy's parent links (inert today: a crosswalk may name
   leaves only). A parent-held product takes the parent's mapping; a child's
   beats it.
3. **Not done:** prefer the category other shops' listings of the same product
   use. It needs grouping, which runs at rebuild, and grouping reads the
   category (a listing's domain scopes its identifier keys, and the AI prompt
   shows it), so a post-regroup pass would feed back into the next regroup.
   Where it belongs is the owner's call.
4. The crosswalk's `prefer` (the registry hands it to these adapters as
   `preferred_categories`), then the ref alphabetically.

The union is what keeps a partition not yet swept this cycle from moving the
category mid-cycle; a category the shop really removed drops out when it is in
neither kept cycle, one to two cycles after the removal. The other guarantees
hold: the whole-shop pass never clears, a set with nothing mapped is the
authoritative miss (the stored category stays, never inferred), and every source
without `records_categories_seen` still takes the last mapped partition (pinned
by a test). `./makhzan categories-seen [--source ID] [--conflicts-only]` reports
the last completed cycle, with the rule's pick beside the stored category.

Progress is **durable per page**: after each page the pipeline commits and advances
a `SourceCursor`. A run that dies on page 40 of 43 keeps 39 pages, and the next
run resumes at 40. This is not a nicety — without it, a host that rate-limits
mid-catalog makes the tail permanently unreachable, because every run restarts at
page 1 and dies in the same place.

A **cycle** is one full sweep of every partition and may span several runs.
Archiving waits for a complete cycle and keys off `cycle_started_at`, not the
individual run. **Never archive based on a single run** — a partial run would
retire everything it simply never reached.

Archiving reads `last_seen_at` (the source said the listing exists, by any
route), not `last_verified_at` (its price and details were read). They differ
for a shop that lists out-of-stock products by id alone: that keeps the listing
alive without re-pricing it, and the site shows `last_verified_at` as "checked".

**A re-check a person asked for is read first** (`worker/recheck.py`): an
accepted wrong price or stock report sets `listings.recheck_requested_at`; the
next full run reads the listing by id first where the adapter can
(`rechecks_by_id`, WooCommerce's `include`, `stats.requests.recheck`), else at
its partition's turn. Only a read that writes price and stock clears it
(`_upsert_listing`); the details stage never does, since `fetch_details` writes
neither (owner). Paused shops and `limit=` runs ask nothing.

**Archive candidates are asked about first** (`pipeline.Confirmer`, T4/T12 in
`docs/crawler-scheduling.md`). A multi-day offset sweep skips listings (48 of
173 that shop 1 archived in one cycle came back under the same id), so at cycle
end the candidates go to `adapter.confirm_listed`: WooCommerce re-reads them by
id (`include`, 100 a request), and the Odoo shop checks its sitemap, then reads the
product page of each one the sitemap still lists (20 a run). Returned is kept,
asked-and-absent, or returned but not upserted, is archived. A failed or
unfinished check archives nothing more and holds the cycle open (cursors
exhausted, untouched) for the next run: at most 2 failed runs, 3 runs held for
room, or one cycle (counted from the sweep's end, or from the shop's or the
crawl's last resume if later: `sources.resumed_at`, `crawl_pause.resumed_at`),
then the rest archives as before. A pause holds the cycle without counting as
any of these. Hold time is not `cycle_seconds`, nor is time a pause held the
cycle after its sweep finished; a pause during the sweep still counts in it. Sitemap presence is never a sighting. Requests count as
`stats.requests.confirm`, against the run's page ceiling.

**A short page can end a partition** (`worker/sources/short_page.py`, T1):
`end_on_short_page` on the Odoo, WooCommerce and Shopify adapters, default
`"shadow"`, which changes nothing and records in `stats.source_report.short_page`
whether the stop would have been right. `make status` tallies it; go `"live"`
only after a full shadow cycle with zero disagreements.

`limit=` makes a run ephemeral: cursors untouched, nothing archived. Use it for
testing so you don't disturb a real sweep's resume point.

### Product-page details

Descriptions, specs, documents and gallery photos that only a product page has
are read by a **details stage** (`worker/details.py`) after a run's sweep: at
most `details.per_run` pages a run, through the same paced client, counted as
`stats.requests.details`. Off unless `details = { enabled = true }` in the
source's config; only adapters with `fetch_details` accept the key. A listing is
due, in this order, when its change token moved since its page was read, when
it was never read (most important first: multi-supplier, in stock; then
newest), or when it was read over `max_age_days` ago (oldest first). For a
card-hash source that age adapts per listing (`details_interval_days`, ×1.4
unchanged, ×0.8 changed, between min(30, max_age_days) and max_age_days). A failed page backs off 1, 2, 4… days; a host backing off, a
429 or a network failure stops the stage and blames no listing. A `limit=` run
reads none.

The change token comes free from the list page (`change_token(raw)`), and its
kind matters: Odoo's `?unique=` is the shop's own last-write stamp
(`token_kind = "modified"`) and moves on any edit; Wix's, OpenCart's and the
marketplace's are hashes of the card (`"card_hash"`) and **cannot see an edit
to the description alone** — only `max_age_days` catches that.

**The list-page upsert rebuilds a listing from the card, so it must carry the
details over.** What a page gave lives in `attributes.details` (plus
`details_token`, `details_fetched_at` and the failure keys); `_upsert_listing`
copies those keys from the stored row and re-applies them (`apply_details`).
Drop that and every sweep silently erases what cost a request per product.

### Pacing

The cron stays daily, but each run sweeps only a slice: `max_pages_per_run` for
sources with few partitions, `max_partitions_per_run` for sources split into many
small ones (the marketplace has 608 categories of ~2 pages, so capping pages would
spread nothing). A cycle therefore takes about a week, which is how often a
product gets re-checked.

**Each source is its own job.** The cron (`refresh_all`) only queues one
`crawl_source` job per enabled source, with the job id `crawl:<source>:<day>`, so
a source is never queued twice a day; each has its own timeout
(`REFRESH_TIMEOUT_SECONDS`), so a host stuck in a long `Retry-After` or a 429
loop is cut off alone instead of holding every other source and the rebuild. A
per-source lock in the worker (`_exclusive`) keeps a run enqueued by hand from
overlapping the daily one: cursors and the pace gate assume one run per source.
Every source job, however it ends — timeout included — queues
`rebuild_and_reindex` for the end of the current 10-minute window, deduplicated
by the window's job id, so sources finishing together share one rebuild and a
straggler gets its own. All of this assumes **one worker process**: the pace
gate is process-wide, and `close_interrupted_runs` on startup treats every
RUNNING row as orphaned.

The Odoo shop needs both: 170 small category partitions *and* one 96-page whole-shop pass.
**Order matters when one partition is much bigger than the rest.** A run takes
`max_partitions_per_run` of whatever is still outstanding, in list order, so a
big partition left at the end is not started until the small ones are nearly
done and then needs several runs of its own — 15 daily runs instead of 7, for
exactly the same 497 pages. Sweep the big one first.

A partition finished this cycle is not swept again until the next one starts,
whatever the caps (`_partitions_for_this_run`, and `_sweep_partition` refuses an
exhausted cursor). It used to be skipped only under `max_partitions_per_run`:
without it, a finished partition's cursor sat at page 1 and every later run of
the cycle re-read it, so shop 1 read its 49 out-of-stock pages 90 times a cycle.

Prefer this over a weekly cron. Same freshness, but the load is a steady trickle
instead of one heavy day, and a daily run means a breakage surfaces in a day
rather than a week. Archiving is unaffected — it is cycle-gated, so it fires once
per completed sweep.

**A cycle can be given a length instead of a slice.** `target_cycle_days` on a
source (any adapter; the registry sets it) makes each run's page budget a plan:
what the cycle still owes, from the last completed cycle's `stats.cycle.cycle_pages`,
spread over the daily runs the target leaves (`pipeline._page_budget`). A shop
that grows then gets more pages a run, rather than a cycle that stretches with
its catalogue. `max_pages_per_run` stays the hard ceiling, read in this mode as
the cap on the **whole run** across partitions, and a floor of half a day's even
share keeps a cycle that is ahead moving. Each run records `stats.budget`;
`make status` shows the target, the projected cycle length, and when the
ceiling rather than the target is setting the pace. Without a completed cycle
to plan from (the first after enabling it), the ceiling alone applies.

**A run can be capped in requests** (`max_requests_per_run`, any adapter; the
registry sets it), for a shop whose allowance is agreed per day in requests
(JustPiece: 100, owner, 2026-12-07). Everything counts: list pages, robots.txt,
retries, redirect hops, confirmations and product pages, all as logged at
`take_turn`, which raises `RequestCapReached` (a `HostBackingOff`) rather than
send the one past it. The sweep stops early by the details stage's share
(`details.per_run` × the adapter's `details_requests_each`), recording
`stats.stopped`, no error, cursors kept; the details stage reads what still
fits (`stats.details.capped`). The cap is guaranteed; the details share is
not: the sweep checks before each page, and a last page's retries or a
robots.txt refresh can eat into it. Reaching the cap while confirming holds
the cycle for room (like unasked candidates), never a failed check; the
re-check-first step gets the sweep's share. Not with cycle data (the registry
refuses it): a part is fetched whole, outside the share. The cap is a
ceiling, not a plan: which pages are worth the budget is not decided yet
(owner: later).

## Domains

Every vertical-specific decision — category tree, identifier extraction, what
"same product" means, search ranking — lives in a `DomainProfile`
(`packages/schemas/makhzan_schemas/domains/`). Electronics is the first profile,
not the logic; call sites select one via `get_profile(domain)`. Which features
apply to each department, from crawling to the site, is docs/departments.md.

**Domain is resolved per listing, from its category.** `Supplier.domain` is only a
fallback for listings that stayed uncategorized. Do not key enrichment off the
supplier: a marketplace can span many verticals at once, and that assumption puts
gaskets and microcontrollers in the same taxonomy.

Category slugs are unique **per domain**, not globally — two verticals may both
define "tools" and mean different things. `hand-tools` and `measurement` already
exist in two domains each. Categories are therefore identified by
**`ref` = `domain:slug`** everywhere it matters: the `/categories` payload, the
category filter, browse links and React keys. A bare slug is ambiguous.

**Retiring a category takes four changes, shipped together** (the tidy-up of
2026-12-13: 225 leaves in 61 groups, from 299 in 75). `seed_categories` only
upserts what the profiles list and never deletes a row, so a data migration
moves the listings and products to the survivor and deletes the old rows
(`4c2d7a542167_tidy_categories.py`); the old page gets a 308 to the survivor
in `apps/web/lib/redirects.ts` (`RETIRED_CATEGORIES`, decision 0005, which also
reads an old `?category=` ref as the survivor's); its icon goes; and every
private crosswalk key naming it is rewritten. The crosswalks go **first**:
`build_adapter` refuses a crosswalk that names a category the code lacks, so
new code with old crosswalks fails the deploy's sync, while old code with the
new crosswalks only files into the survivors early. A survivor keeps its slug,
even renamed: each slug changed would retire one more URL. The search index
carries the old refs until the next `rebuild_and_reindex`.

**Domains are not folded together.** A vertical gets its own domain unless it is
genuinely the same trade — electrical installation gear (breakers, contactors,
PLCs) is not electronics components, and automotive tools are not hand tools.
Collapsing them produces a tidy-looking taxonomy that no buyer recognises.

**Search stays cross-domain.** Domain is a facet, not a partition: someone
searching "multimeter" should see electronics and tools results together, and
ranking decides the order. Only explicit category browse is scoped to one domain.

**Search never depends on grouping: every active listing's titles, brands and
part numbers are searchable on its product's document; the product appears
once** (owner's rule). The product's own `title_en`/`brand`/`part_number` are
copied from one representative listing, which moves with stock and price, so
the document also carries `member_titles_en`, `member_titles_ar`,
`member_brands` and `member_part_numbers` (each listing's `part_number`,
`attributes.mfr_part_number` and `attributes.adapter_part_number`), deduplicated
and sorted (`makhzan_schemas.search.member_fields`). `searchableAttributes` is
product part number, product titles, members' titles, the category's names
(`category_name`, and `category_name_ar`, searched but not displayed, so an
Arabic query finds English-titled products by what they are), brand, members'
brands, members' part numbers; both part-number fields are `IDENTIFIER_ATTRIBUTES`,
searched only for identifier-shaped queries. Still one document per product,
not one per listing with `distinctAttribute`: facet counts would count
listings, and price, stock and supplier count are product-level. All of it is
index-time work in `reindex_all` (one batched query); a search stays one
Meilisearch request, and `attributesToRetrieve` (`DISPLAYED_ATTRIBUTES`) keeps
the member arrays out of the hits. Specs and descriptions are not searched:
measured with `make search-quality` (the judged queries in
`apps/api/search_quality/queries.toml`), they cost more top-3 results than they
won and doubled the index. Measure a ranking change the same way.

**Category intent: a boost, never a filter** (`apps/api/app/search.py`;
explained step by step in docs/search.md). A
word query under "Best match" sends a second query in the same multi-search
request: the strong matches (every word matched, `matchingStrategy: "all"`),
for their category facets only. When one category or group holds more than
two thirds of at least 8 strong matches (`infer_intent`; the most specific one
that does), up to 10 of its strong matches among the first 40 results move
ahead of the products Meilisearch ranks equal to them on `words` and `typo`:
intent acts as a rule between `typo` and `proximity`, so "lipo battery"'s
batteries pass the charging cable whose title holds both words side by side,
but an exact "608ZZ" never falls behind a "609ZZ" matched with a typo. A
product matched exactly through its category's name alone does not move
(`_movable`): "drone" matches all of Drones & RC that way, and a propeller would
pass "Brushless Motor for Drone"; matched with typos it does, as an Arabic query
matches its category's Arabic name ("منشار" for "مناشير") and passes stray
Arabic titles matched as loosely. Total and facets are the normal search's,
the order changes only within the first 40 (a page past them is one plain
search), and the API reports `category_intent`. It holds back for part numbers (`looks_like_identifier`), an
empty query, a category or department filter, and any explicit sort: a sort is
an order the visitor chose. The tunables are measured, not guessed (docs/DEV.md
§5): at a half, "propeller" (its in-stock matches 64% Motors, motors with
propellers among them) put a motor in its top three; under 8 matches, 5 flight
simulator joysticks out of 7 read "flight controller" as Gamepads. The intent is only as good
as the categories: a thin category (Drones & RC while shops are re-crawled)
cannot dominate, and "bosch drill" reads as Drill Bits, which most products
matching both words are. Meilisearch 1.9 rejects the client's `multi_search`
(it sends `"federation": null`), so `_multi_search` posts the request itself.

**Upgrading Meilisearch past v1.9 breaks Arabic search unless the typo setting
is chosen** (docs/decisions/0006-hybrid-search-parked.md). v1.9 counts a word's
length in bytes for typo tolerance (2 per Arabic letter); later versions count
characters, and "زرادية" goes from 1,226 hits to 0. Pick
`minWordSizeForTypos` deliberately and measure with `make search-quality`.
Hybrid search was measured and parked in the same record.

Adding a vertical means authoring a profile (taxonomy, rules, identifier
strategy). That domain knowledge is the real cost; the code seam is already there.

**Inference only ever guesses within the supplier's default domain.** It runs
only when the crosswalk missed, so there is no crosswalk domain to go by: the
pipeline infers under `Supplier.domain`. Keyword rules in a profile that no
supplier defaults to are therefore never consulted. Such a
department — photography today, stocked by electronics shops — is reached by
crosswalk only, and its profile carries no rules.

### Authoritative categories vs keyword inference

Two ways a listing gets a category, and picking the wrong one corrupts data.

*Inference* (`profile.resolve_category_slug`) matches keywords against titles. It
exists because Shopify/WooCommerce category strings are unreliable. It is
probabilistic and fails invisibly.

*Crosswalk* is a lookup table from a source's own category to ours, held as data
(`crosswalks/<name>.toml` in the private configuration, each name mapped to a `domain:slug` ref). Use it
whenever the source is browsed **by** category — then the category is known
exactly and inferring it would replace fact with a guess. Set `authoritative_categories = True` on the adapter and implement
`category_for`.

A crosswalk is **always consulted first**, whatever the source: a mapping is a
fact and inference is a guess. `authoritative_categories` controls only what
happens on a *miss*.

Set it when the source's categories cover its catalogue (the marketplace is browsed by
category, so a miss is genuinely unmapped) — then a miss stays uncategorized.
**Never fall back to inference there**: the electronics rules match `"socket"`,
so socket wrenches would land in *Connectors & Sockets*.

Leave it False when the categories are a **tag cloud** rather than a taxonomy.
Shop 3 tags a listing with an unordered mix of type (`Ceramic Capacitors`),
package facet (`0805`, which holds both resistors and capacitors) and brand
(`Uni-T`), so a miss often means "tagged by something other than its type" and
the title is the better evidence. Map only the type-bearing names and let the
rest fall through.

WooCommerce returns those names **alphabetically, not most-specific-last** —
`["Capacitors", "Ceramic Capacitors", "Components"]` ends on the vaguest. Resolve
across every tag; never read a fixed position. The same ordering is why a generic
bucket must never be mapped: `category_for` takes the first tag that matches, and
"Accessories" sorts ahead of the "Sensors" beside it.

When two *mapped* tags disagree, a crosswalk's top-level `prefer = [...]` ranks the
ones that should win, ahead of the alphabet: shop 2's "Displays (LCD & 7-Seg &
LED)" sorts before its "LEDs", and filed 33 plain 3 mm LEDs as displays until
`prefer = ["LEDs"]`. A preference is global to that shop, so before adding one,
list every listing that carries both tags and read what moves. An image older than
`prefer` rejects the key outright, so publish the code before the crosswalk that uses it.

**A tag name is a hint; check what is actually under it.** Shop 1's "3D Printer
Filament" holds 94 listings of which 21 are filament — the rest are bearings,
nozzles and a stepper driver. The Shopify shop's `product_type: "ic"` covers real ICs but also
BZX79 zeners and L7809 regulators. Mapping either would have filed the majority
wrongly *and confidently*, which is worse than inference, because inference at
least reads the title. Both were caught by measuring the crosswalk against
inference over the real catalogue before committing it — do that, it is the only
way this shows up.

Shopify sources crosswalk on `product_type` instead. It is a single value per
product, so there is no ordering question — but it is free text, and a shop will
spell it "Sensor", "sensor" and "SENSOR". `ShopifyAdapter` folds case; write the
table lowercase. Two opt-in keys widen what it reads, both tag clouds, never
authoritative: `collections = true` (one request per collection) and
`tags = true` (free, in the feed; a list or a comma-separated string). The
crosswalk is offered product_type, then collections by title, then tags
alphabetically, `prefer` ranking across all of them; `source_categories`
reports every one, so drift sees tags too; the "Services" skip does not
(`service_categories_of`: a tag is not where a shop files a product).

Keyword guessing belongs offline, when authoring the crosswalk, where a human can
read and correct the result.

### Crosswalk drift

A crosswalk is a snapshot of a supplier's taxonomy, and suppliers change theirs.
A rename makes the mapping stop matching and those listings quietly lose their
category — indistinguishable from the supplier discontinuing stock.

So every sweep records the category names it actually saw and diffs them against
the crosswalk, reporting `unmapped` (new or renamed, with listing counts) and
`unused` (retired or renamed away). `make status` shows both under CROSSWALK
DRIFT. Act on it: this is how "Resistors", "Raspberry Pi" and "Teensy Board" were
found missing from shop 4's map.

`unused` is only reported when a run swept the whole catalogue itself. A run that
*resumed* mid-partition finishes the cycle without having seen the earlier pages,
so its absences prove nothing — the first version of this check cried wolf on
exactly that.

**Punctuation drift is not a rename.** A shop that re-types "Diodes - General
Purpose" with an en-dash, or "0603x4" with a multiplication sign, keeps the same
category and the same products — but an exact-string key stops matching, and the
drift report calls it both `unmapped` and `unused`. Six keys were already dead
this way when the July crosswalks were diffed against the live shops. Lookups
therefore go through `crosswalks.normalize_category_name`, which folds dashes,
smart quotes, `×`, whitespace and case, and `fold_crosswalk` raises if two keys
collide under it. It folds punctuation only — never words, so "Power Resistors"
can never become "Resistors". The drift check compares folded names too: it once
compared exact strings, and reported "LED" and "Raspberry Pi" as unmapped while
every listing under them was being mapped.

**Deliberate skips are written down.** A crosswalk's optional top-level
`ignore = [...]` lists source categories left unmapped on purpose — brand tags,
generic buckets — so they stop reappearing under `unmapped` in `make status`.
They are never mapped; a name both mapped and ignored is refused at load. On a
tag-cloud source they are still *read by inference*, though: a miss passes every
tag to `resolve_category_slug`, which tries the tags before the title, so an
ignored "Brushless Motor" files an ESC under Motors by the word "motor". For the
title to decide, the profile must also list the name in `generic_categories`
(electronics lists "security camera" and "brushless motor"). A crosswalk without
the key ignores nothing, but an image older than it rejects the key outright, so
publish the code before a crosswalk that uses it.

**A listing's condition** (2026-12-14, docs/decisions/0007-listing-condition.md).
Every listing and product is `new`, `used`, `refurbished` or `open_box`
(`makhzan_schemas.condition`). The crosswalk's `[condition]` table says how a
shop marks it: `default` (a whole shop of used stock), `categories` (`{ "Used
PCs" = "used" }`), `attributes` (`{ "Condition" = { "Pre-Owned" = "used" } }`,
read from the raw specs and variation options by `SourceAdapter.product_attributes`),
`title_rules` (`[{ to = "refurbished", match = [...] }]`, the keyword grammar)
and `title_words = true` to read the built-in words ("used", "pre-owned",
"refurbished", "open box", "مستعمل", with vetoes for "used for/to/in"), off by
default. Tried in that order, then the default. **Mark a condition only where
the shop itself exposes it** (owner, 2026-12-15): structured data (an attribute,
a category, a whole-shop default) always; title words only at a shop seen to
state the condition in its titles. No table, every listing new; several values give the least new. **Listings of
different conditions are never one product**: mpn keys carry `@<condition>`,
title clusters, rulings and AI pairs never cross it (`AI_CONDITION`,
`candidates.filter_pairs`), so a used price is never a new product's lowest.
Search defaults to every condition on the site, the REST endpoint and MCP (owner,
2026-12-16; `condition=new` narrows it); similar products keep to the product's own
condition, and the home page shows new only. A pass that names no
category leaves a category-decided condition alone. Prefer `[condition]` to
`skip_categories` for a shop's used stock: it is listed, badged and kept apart
rather than dropped. An image older than the key rejects it, so publish the code
first.

**A mixed category is mapped, not ignored** (owner, 2026-12-09). When a shop's
category holds more than one kind of product, map it to the makhzan category
most of its products belong to; do not move it to `ignore` so that titles
decide. The crosswalk is a fact about the shop, a title rule a guess across
every shop. The minority it misfiles goes to its own leaf by the crosswalk's
`[title_rules]` for that one category (2026-12-14, issue #44): an ordered list of
`{ to = "domain:slug", match = [...] }` in the profiles' keyword grammar, first
match wins, a title none matches keeps the mapping. They read only listings
filed under that category (`SourceAdapter.refine_by_title`, applied to
`category_for`'s answer and to `categories_seen.choose`'s), so they stay a fact
about the shop rather than a guess across every shop; a rule for a name not
mapped is refused at load, and a target the taxonomy lacks fails the sync, as a
mapping's does. What the rules miss waits for per-listing category overrides.
Write the rules from the titles actually under the category and measure them
before committing: read every title they move, and check them on listings held
out while writing (2026-12-14: 96% precise on held-out titles before the misses
were folded in). An image older than the key rejects it outright, so publish
the code before a crosswalk that uses it. `ignore` stays for what is not a
product type at all: brand tags, sales, "new arrivals", whole-catalogue buckets.

**One kind of product, one leaf, at every shop.** Cross-department matching is
off, so a multimeter in `tools` never groups with the same multimeter in
`electronics`. Before mapping a category, check where the other shops' same
products already go and follow them, not the shop's own word or its default
department. The boundaries that were in doubt (chips vs boards vs modules vs
sensors, motion hardware vs printer parts, meters vs trade testers, DIN-rail vs
SMPS supplies, hand tools by product, not by shop, blades vs abrasives, bits
vs holders, rotary vs linear bearings) are written down in
`docs/departments.md` §1.7. Measure a change against the catalogue before
committing it: the same signals that found the misfiling find a new split.

**Re-scoping stays invisible.** If a supplier keeps a name but changes what goes
under it, the mapping still matches and is now silently wrong. No diff can catch
that; only a shift in the category's price or title distribution would.

**The seed dump is not the live catalogue.** Crosswalks authored from a `pg_dump`
are a snapshot of whenever it was taken. Diffing the July seed against the live
shops in September found shop 1 had added 34 categories — a whole sensor
sub-tree, "Cooling Solutions" (401 listings), a plain "Resistors" (385) — none of
which existed to be mapped. Author from the dump if you like, but diff against
the live category list before committing.

## Gotchas that have already bitten

**A 429 is not necessarily rate limiting — and a bot check is not to be dodged.**
Cloudflare scores clients it thinks are bots and answers with `429`, a
zero-length body, and no `Retry-After`. Shop 3 was diagnosed as rate-limited
twice before the real cause was found: our browser `User-Agent` advertised
Chrome/124, about two years old, and Cloudflare scored it as a bot. The fix then
was to bump the Chrome version, and these notes used to say to keep bumping it.
That advice is withdrawn (November 2026, `docs/crawling-practices.md` in the private
configuration): the score was right, the crawler *is* a bot, and passing a bot
check by looking more like a browser is circumvention — the pattern Cloudflare
publicly calls stealth crawling. The site staying reachable in a browser while
our client gets 429 is still the tell; the response now is the honest identity.

**Identity is per source: `browser` (default) or `makhzanbot`** (`worker/identity.py`,
`docs/crawler-identity.md`). makhzanbot sends `makhzanbot/1.0 (+<SITE_URL>/how-we-crawl;
crawler@makhzan.merope.dev)`, no client hints, and — with `MAKHZANBOT_SIGNING_KEY` set —
a Web Bot Auth signature on every request (`makhzan_schemas/botauth.py`; the API
publishes the key at `/.well-known/http-message-signatures-directory`). The
identity is a context variable the pipeline sets for the run, so every client
(`make_client`, robots.txt, the details stage, the private adapter) takes it;
never build a client with headers of its own. A header that selects content rather than says who we
are (Magento's `Store: en`, the store view the shop's own site asks for) may be
sent per request through that client (owner, 2026-12-18); identity, client hints
and anything a browser sends to look like one may not. Shops move to makhzanbot one at a
time after a probe; a shop that refuses makhzanbot gets a registered key and a
letter, never the browser headers back. `CHROME_VERSION` stays as it is for the
browser sources that remain; do not bump it to get past a WAF.

**Where requests leave from is per source too: `egress = "ipv4"` (default) or
`"ipv6"`** (`worker/egress.py`, `docs/crawler-identity.md`). An IPv6 source sends
each request from a random address of the pool (`crawl-pool.yaml` in the private
configuration, named by `MAKHZAN_CRAWL_POOL`), a fixed set that carries nothing but the crawl and is published with its reverse DNS. The pace
gate stays per host, never per address. A failed IPv6 *connection* falls back to
IPv4 and is counted (`stats.egress`, EGRESS in `make status`); a 403 or 429
never changes the address, and the set is never changed to get past a block
(owner, 2026-11-23). Like the identity, the egress is a context variable the
pipeline sets, read by `make_client` and robots.txt. The pool file's `publish: true` puts
the list on /how-we-crawl and `/crawler-addresses.json` (via `worker_state`
and `GET /crawler/addresses`), and is set only once every address's reverse
DNS exists.

**A site sends a source's requests from elsewhere: `egress = "site:eg"`**
(`worker/relay.py`, `makhzan_schemas/crawl_relay.py`,
`docs/crawler-fetch-broker.md`). Production stays the brain (turns at the
pace gate, robots.txt, redirects, parsing); each request is queued in Redis,
leased by the broker (`/crawl/v1` on the AI broker's service) to a fetcher of
that site (`apps/fetcher`, its own image, no database or config), signed by
the broker at lease time, sent once, and returned as an ordinary
`httpx.Response`. `stats.pacing` and the gate take the fetcher's send time
(lease time plus its own measured delay, on the cloud server's clock). No
fetcher within 120 s, or a request refused unsent, raises
`FetcherUnavailable` (a `HostBackingOff`): the run stops, cursors kept; it
**never** falls back to sending directly, and a leased request is never
re-leased. A site is chosen for where a shop's content must be read from, or,
by the owner's ruling per shop, for a shop whose network-wide data-centre
filter refuses us (owner, 2026-12-07, amending 2026-11-23): never to evade a
block aimed at us, never with a change of identity; a relayed shop stays on
makhzanbot, signed (the registry refuses a site egress with any other
identity), and one that blocks makhzanbot goes back to paused.
`./makhzan fetcher add|list|revoke`; FETCHERS in `make status`.

`python -m worker.probe` (wrapped by `./makhzan probe`, `scripts/probe-suppliers.sh` and `make probe`)
answers "is it the headers or is it us?". For each source it requests the real
first page (`SourceAdapter.probe_url`) as browser, as makhzanbot, and as
makhzanbot signed. A relayed source (`egress = "site:..."`) is probed through its
site's fetcher, as its runs are, makhzanbot only. It also asks for robots.txt and obeys it. Requests are 15 s
apart per host, and it prints each status code and HTTP version.

**A probe must use the crawler's own client** (`make_client` with the identity
under test), never curl. curl's TLS fingerprint (JA3/JA4), its HTTP/2 and its
header order and defaults all differ from httpx's, and Cloudflare scores them.
curl with browser headers got 429 from a shop the crawler read fine with the
same headers. The probe used to be a curl script.

Run it on the server *and* on a laptop and compare. The same result in both
places means the headers or the site; different results mean the egress IP, and
no header will fix an address problem.

**Cloudflare caches successful responses per URL.** During an investigation this
makes already-fetched URLs keep returning 200 while never-fetched ones fail, which
looks exactly like a pagination cap. Test with URLs you have never successfully
fetched, or you will measure your own cache.

**`Retry-After` binds the host, not the retry.** A survey once sent six more
requests 12 s apart after a 429 asking for 60. `worker/http.py` now waits at least
what was asked before retrying, records it per host so the next partition waits
too, and gives up for the run (cursor kept) when asked for more than
`RETRY_AFTER_CAP`. Never shorten that wait to make a sweep finish. One exception, the
owner's (2026-12-18): a page answered with a server error and a wait past `RETRY_AFTER_CAP` is
read once more at the host's pace before it counts, and up to three such pages a run are put aside while another page
checks the shop (`pipeline.BrokenPageCheck`, `docs/crawler-scheduling.md`).

**A struggling host is slowed down, not pushed** (`worker/http.py`, `_HEALTH`).
Errors are 429/500/502/503/504 and timeouts.

- Every third error in a row doubles the host's pace, up to 4x. An occasional
  error changes nothing.
- Three 2xx in a row halve the pace again.
- An hour after the host's last error, the slowdown is forgotten, so it does
  not carry into the next day's run.

The slowdown acts inside `take_turn`, so `stats.pacing` measures the wider gaps,
and never records why, because that endpoint is public. The first version
doubled on every error and took off only 10% per success. It pinned a host with
13% errors at 8x and pushed a busy source past the job timeout.

**A run ends itself before the job timeout**
(`pipeline.RUN_TIME_SHARE` × `REFRESH_TIMEOUT_SECONDS`). It starts no page after
that point, keeps its cursors and records `stats.stopped`. This bound covers
everything that can stretch a run — Crawl-delay, Retry-After and the slowdown —
so arq never has to cancel a run mid-page.

**robots.txt is matched by `worker/robots.py`, not `urllib.robotparser`.** On the
Python the worker runs (3.12) the standard parser ignores `*` and `$` and lets the
first matching line win, so `Disallow: /collections/*sort_by*` matched nothing.
Every request is checked against its full URL, query included — which matters most
for paths the crawler discovers at runtime, like a shop's collection handles.
Groups are matched on our token `makhzanbot` in every identity. It used to be
"mozilla", taken from the browser User-Agent, so no shop could name us.

A robots.txt that answers 5xx or 429, or cannot be reached, is handled per RFC
9309 §2.3.1.4, never as "allow all" as it once was:

1. It is retried once, after the host's pace.
2. Then the host's last good copy is used, up to 30 days old. Copies are kept
   in the `robots_copies` table, so a deploy does not forget them.
3. Otherwise the host is refused (`RobotsUnavailable`) for 10 minutes.

A run whose own host refuses it — robots.txt unavailable, or a `HostBackingOff`
— stops at once. It records one error and `stats.stopped`, keeps every cursor,
and does not stamp its cycle data as attempted. Before this, one blip after a
deploy cost a source its day: one error per partition, with a pace's sleep
between each.

**Two 403s in a row from its own host stop a run too** (owner, 2026-12-18;
`http.REFUSALS_TO_STOP`, `RequestLog.note_answer`). A 403 is about us, not a
page: a new shop's Cloudflare edge refused makhzanbot on all 20 of its
category requests in one run. The run's `RequestLog` counts its own host's
answers to `_request` (pages, cycle data, confirmation, product pages; never
robots.txt, never another host's): a 403 adds one, any other answer resets.
The second raises `HostRefused` (a `HostBackingOff`) in place of the error,
so the run stops as above, `stats.stopped` reading "refused (403) by the host
twice in a row: …", and `_request` sends that host nothing more this run.
Both answered pages still count in `_note_failed_page`; the partitions after
them are untouched. A 403 counts for the host the request was sent to, so one
redirected to `www.` and refused there counts. `_refused_by_own_host` has no
such rule: a `Retry-After` hold or robots.txt refusal on a redirect target
(`www.`) is not the own host's, and fails one page per partition as before. Not 429 (its `Retry-After` and the slowdown handle it),
not 401 (never seen; a missing credential, not a refusal of us).

`RobotsUnavailable` is deliberately not a `DisallowedByRobots`. The latter lets a
caller skip one path and carry on; the former must fail the page.

Each run records what robots.txt said per host in `stats.robots`. `make status`
shows it under ROBOTS.TXT and flags any copy more than 7 days old.

A page refused before anything was sent is not counted in `stats.requests.pages`.

**WooCommerce prices are minor units** (÷ 10^`currency_minor_unit`); Shopify's are
major units. Getting this wrong is silent — prices are just 100x off.

**Odoo never serves an empty page.** It repeats its last page forever, so the end
signal is "this page has the same ids as the previous one".

**An Odoo shop can be read in another language, and can have no stock signal.**
`lang_prefix = "/en"` builds every URL under the prefix (listing pages, product
pages, the probe) and reads the prefixed card links; partitions are then that
language's category slugs, since Odoo answers the default-language slug under
`/en/` with a 301 (two requests a page). Where a product has no translation Odoo
shows its default-language name, and normalization files a title by its script,
so the fallback lands in `title_ar` at no cost; a translated listing keeps no
Arabic title (that would be a second sweep). `stock_signal = false` is for a
shop whose cards say nothing about stock: listings are "unknown", which the site
shows as "Availability unknown", never "in stock" for want of a ribbon.

**An identifier is evidence, not proof.** Part numbers are extracted from titles,
so they also match titles that merely *reference* a part — "bracket for SG90",
"robot arm kit with 4x SG90". Listings sharing an identifier are only merged when
their **titles** agree they are the same thing (see `grouping._subcluster`).

**Identifier rules are per department, and a model code can be a family.**
Each `DomainProfile` lists its `identifier_rules` (`makhzan_schemas/identifiers.py`):
electronics reads MPNs, miniature bearings that state their seal (608ZZ) and
hyphenated hobby codes (DT-830); tools and chemicals letter-led catalogue codes
(ASR-6014); seals-bearings designations (6205-2RS with its suffix, O-ring and
oil-seal sizes). A shop's `mfr_part_number` or "Model" spec is a fallback only.
Keys are folded (`DT-830` = `DT830`, `J58 210` = `J58-210`) and scoped to the
department as `mpn:<domain>:<ID>`; electronics keys stay bare (`mpn:<ID>`).
A model code is dropped as an identity when one shop lists it under titles that
differ in any word, values aside (FC-40 male / female, a printer and "the
printer hotend", a drill and "+ 2 bits"; not WD-40 200 ml / 330 ml, which the
value veto separates), or whose values differ without conflicting —
`grouping.assign_identifiers`; the catalogue is the evidence, never a list. Measurements (AWG-16, NEMA-17, M8, IP65, HSS-10) are
refused as `values.SCALE_WORDS`.

**The regroup is the only writer of a stored listing's `part_number`.** It
needs the whole catalogue (the family guard) and the product page's specs, so
`rebuild_products(reidentify=True)` — the worker's rebuild and `worker.regroup`
— re-reads every identifier, and a sweep keeps the stored value (a new listing
starts with the title's reading). A rule change therefore needs no re-crawl, and
on an unchanged catalogue the regroup changes nothing. An adapter's own
`RawItem.part_number` is kept as `attributes.adapter_part_number` and wins,
unless the family guard drops it like any model code. A sweep refreshes that
attribute from the card but never writes the stored `part_number`, adapter's
or not: it once did for an adapter's, which wrote back every SKU the guard had
dropped. A changed SKU reaches `part_number` at the next regroup.

**Sub-clustering reads the products listings already belong to (incumbency).**
Greedy clustering in plain (source, external id) order let one contradicting
newcomer that sorted first seed a cluster and capture the silent members of a
settled product (the marketplace's "1N5817 1A 30V" broke a four-shop 1N5817 in
three). `_subcluster` therefore rebuilds each existing product from its own
members first (fewest conflicts first, every veto still applied, so a wrong
product still splits and keeps its consistent majority), merges products the
vetoes allow, places newcomers by best match, and merges once more. Product ids
come in as `current`, resolved through `merged_into`. A first build, with no
product ids, is the plain order; a rebuild from scratch gives the same groups,
and one rebuild converges — the next changes nothing. A group's key depends only
on its membership (named after the member first in natural order), so it is the
same however the group was reached.

**The marketplace states a manufacturer part number in its URL, not its title.**
A dozen listings titled "Oil Filter Donaldson" differ only by the code in their
slug (`oil-filter-p551808-1696`), and across the catalogue those codes are the
manufacturers' part numbers (Donaldson, Fleetguard, Toptul, Makita, LM7805),
with no shop-internal series. The private adapter keeps the title as written
and stores the code as `attributes.mfr_part_number`, so it is read only as the
stated fallback (`stated_identifiers`): when the title names nothing, family
checked, title agreement and vetoes intact, and only in departments with
`shop_stated_identifiers` on (seals-bearings, where the filters are, is one). It used
to be appended to the title where the department's rules would not read it,
which made the title depend on the department and, once tools had rules, let
codes appended earlier be read as title identifiers. Titles stored then still
end in the code until the next sweep; the private package's
`strip_appended_codes` (dry run by default) removes it now.

**Price is not evidence of identity.** It used to be sufficient on its own, and
that was wrong: an extracted identifier is often a *family* prefix — `ESP32`,
`ESP8266`, `CR2025` — and within a family everything costs about the same, so
price agreed with everything. One "product" ended up holding 22 offers from 99 to
850 EGP: an MP3 player, a battery shield and a SIM800L module inside an ESP32
board. Price now only *vetoes* — identical titles priced 15x apart are a pack and
a single unit — and the veto is measured across the whole cluster's span, because
a band centred on one mid-priced member reached 65–1040 EGP and swallowed the
family.

**Compare a candidate against every member of a cluster, not its first.** After
the identifier and noise words are stripped, "ESP32 Development Board 30 pin"
reduces to `{pin}`. A cluster seeded by a title-poor listing could never be
matched on title by anything, which is what left price as the only way in.

The cost is deliberate: some genuinely identical parts described very differently
now split into separate products. Under-merging shows fewer suppliers on a page;
over-merging publishes a price range that is false. The second is worse.

There is deliberately **no list of "ambiguous" part families**. One used to exist
and was unmaintainable by construction: SG90 and CR10 were never on it, and there
was no reason to expect the next one to be. Corroboration applies to every group.

**Title agreement admits; three things veto, checked against every member.**
(1) *Same shop never merges*: a shop lists two SKUs because they differ, and its
two listings in one product were always variants collapsed together (KSD301 at
40 and 140 °C). (2) *Value tokens* (`makhzan_schemas.values`): titles stating
different values of one unit — 30 vs 38 pin, 180° vs 360°, a 3-pack vs one — are
different products. (3) *Form* (`DomainProfile.form_markers`): a bare chip, a
module and an accessory are not one product, and an accessory conflicts even with
a title silent on form. Form words must say what the listing *is*: "PCB Mount",
"Panel Mount" and "with adapter" describe the part, and matching bare `mount`
kept DB15 and WAGO connectors from merging across shops.

**A group key is not a product's identity.** Product ids are permanent
(`docs/decisions/0004-stable-product-ids.md`): `plan_identity` matches each group
to the products its listings already point at, so a regroup merges (the absorbed
id gets `merged_into` and redirects), splits (the core keeps the id), empties
(`delisted_at`, "no longer listed") and revives, recording each in
`product_events`. Never delete a product or look one up by `group_key`; anything
that lists products filters on `Product.is_listed()`. Before deploying a grouping
change, `make regroup-dry-run` shows how many ids it merges and splits.

**A person's ruling outranks the rules** (`grouping_overrides`,
`makhzan_schemas.overrides`). Keyed by the unordered listing pair, because
listing ids are permanent: `never_merge` is one more veto between those two
listings, checked wherever the others are; `must_merge` admits the pair without
title agreement or a shared identifier (their identifier groups are
sub-clustered together, title agreement still admitting only within one), and
the value, form and price vetoes still apply unless `forced`, which lifts them
for that pair only. The same shop never merges, forced or not. The regroup is
the only reader that acts on them; every merge or split one carries out cites
its id under `overrides` in `product_events.detail`. An existing product wins
over a ruling it contradicts, forced or not (owner, November 2026); after each
regroup every ruling's `status` says in effect, BLOCKED (with the listing and
veto), inactive or removed — `./makhzan overrides list` and `reports show`
print it. Removal is soft (`removed_at`/`removed_by`; re-ruling makes a new
row), and the regroup that undoes a removed ruling cites it under
`removed_overrides`. `./makhzan reports accept` writes them (ticked × unticked
offers → never; "same as another" → one must between listings of two shops),
`reject` withdraws them, `./makhzan overrides` lists, adds (note required) and
removes. AI matching must read the same set
(`load_overrides`), never re-ask a model about a ruled pair.

**AI "same" decisions are read only when `worker_state['ai_matching']` is
`live`** (`off` by default; live in production since 2026-11-19;
`makhzan_schemas.ai`, `docs/ai/broker-api.md`).
Then they act last (`grouping._ai_phase`): once the rules and the rulings have
formed every cluster, an AI pair may join two whole clusters, today's vetoes
checked between every member, a ruled pair never read, and a first-judge score
below its floor between any two members blocks the join (`policy.JUDGE_FLOORS`, per
model: Kev's 0.05 for decisions not yet re-scored, H2O's 0.19 confirmed by the owner
2026-11-27, D25 in `docs/ai/decision-review.md`). Acting last is what makes the
result independent of placement order and keeps it from ever splitting a
rules merge. The regroup alone writes `listings.matched_via`
(`matching.matched_by` reads it), and after it commits, in its own transaction,
each standing "same" decision it read gets `ai_decisions.effect` (in effect,
blocked with the AI phase's reason, inactive, overridden), which `./makhzan ai
status` breaks down. With no decision read, grouping is byte for
byte what it was (`test_grouping_differential.py`); `make regroup-dry-run
ARGS=--ai` previews standing decisions while off, which is how the backlog's
groupings are reviewed on a local copy before production.
Pipelines, models and prompts are data (`ai/pipelines.py`, `ai/policy.py`,
`ai/prompt.py`): a new one is a registry entry, not a migration. Policies are
never edited: a new threshold set is a new policy made `ACTIVE` (p3 since
2026-12-15: p2 plus computer hardware's own keys, H2O ≥ 0.578 and pplx ≥ 0.92;
p2, from 2026-11-27: H2O-Lightning ≥ 0.578 on its raw scale, then pplx ≥ 0.95;
p1 was Kev ≥ 0.80). A stage that leaves the registry is not an error: the sweep re-offers its
queued jobs to the pipeline, and decisions carrying its score are re-scored.

**Workers talk only to the broker** (`app.broker.main:app`, its own service
and port, reached only over Tailscale, never under `/api`;
`docs/ai/broker-deploy.md`). Its logic is
`makhzan_schemas.ai.broker`; what follows a score is `ai.flow.advance`, the
one generic step (current scores by request hash, `transition()`, next stage
or `write_decision`), which triggers use too, so an already-scored pair
settles with no lease. After each rebuild `ai_candidates` runs the producers
(`ai/candidates.py`): new or changed electronics listings' top 10 by title
Jaccard, filtered by today's vetoes; re-scores of standing decisions whose
text or judge changed (a "same" whose text changed first; a "not same" whose
text changed just below new pairs, and not at all when its text only gained
information since, by per-field fingerprints in `ai_content_fields`, D30; a new
judge version's re-scores after new pairs and the backlog); the rules-merged audit. The first run
records a baseline and queues nothing: the existing catalogue is
`./makhzan ai backlog`. A dead job is never re-queued by a trigger; a person
retries it (`./makhzan ai jobs retry`). `ON CONFLICT` on a partial index
needs its predicate as literal SQL: bound, it stops matching once asyncpg's
prepared statement goes generic (the sixth run on a connection).

The home server runs the two workers as one compose stack
(`ml/deploy/home-server/`, `docs/ai/worker.md`): each waits for its window
(first judge 06:00–10:00, pplx 10:05–12:00 Africa/Cairo), with a broker-only proxy
as its sole egress. Since 2026-11-27 both judges run on the server's 4 GB AMD
card through one llama.cpp router in the stack (H2O-Lightning Q4_K_M since D25,
Kev Q4_K_M before it; pplx Q4_K_S; `policy.MODELS`, Kev's llama.cpp version kept
as `LLAMACPP_KEV` and the torch versions as `TORCH_MODELS`), one model at a
time: each worker loads its own on its window's first lease. **Since
2026-11-29 the router runs on the server's CPU** (owner), a stopgap until the
card has a proper power supply: the card hung under H2O that morning with the
cap applied, and the cause (card or power feed) is not yet identified
(`docs/ai/gpu-power-cap.md`). Same image and GGUFs with no GPU (`-dev none`,
`n-gpu-layers = 0`), workers at `device = "cpu"`, same windows, so the same
judges (D26); H2O takes 31–80 s a request there (80–82 s at 1,601 tokens in the stack),
pplx 192.7 s for its longest. The home
server README's "Back to the card" lists what to revert. On the card, the
setup is as follows. The stack is
containers only (owner's rule: no host timers or scripts); the host's one
exception is the card's core cap (`docs/ai/gpu-power-cap.md`, since
2026-11-28): the kernel option `amdgpu.ppfeaturemask=0xfff7ffff` and the udev
rule `99-amdgpu-power-cap.rules`, which runs `amdgpu-power-cap.sh` at boot to
keep the card in automatic mode with OverDrive capping every core state at
753 MHz / 824 mV (fallback: manual mode, core levels 0–2). At higher core
states its SATA-adapter power feed hard-resets the whole server, and the router
and each worker refuse to run unless the cap reads applied. The cap cannot hold
the card's video engine: a full-speed decode by another app (Jellyfin, Plex,
Pitlane) still lifts the voltage to 1,150 mV, which reset the server under pplx
on 2026-11-28 (before the cap; measured again under it), so each
worker leases and sends nothing while the card reads above `max_vddgfx_mv`
(1,050 mV). That leaves the request in flight exposed; a proper supply is the
fix. CI builds, smoke-tests and
publishes their images to GHCR and tags `latest` only after the checks pass;
GPU images are local builds. A backlog scored on the GPU enters production
through `./makhzan ai import`, which refuses any line from a judge other than
the code's and decides only pairs whose rendered text is unchanged.

**Non-products are skipped before they are stored** (`normalize.not_a_product`):
placeholder titles ("Item", "point1"), delivery fees, and anything the shop files
under exactly "Services" (or a name of its own listed in the source's
`service_categories`, Shopify only today: Shield Souq's "Custom Printing
Service"). Services are not listed until they are modelled (tracker,
makhzan-config#4). Narrow on purpose — a false positive deletes real stock.
It reads `service_categories_of` (`source_categories`, less a Shopify shop's
tags), so an adapter that does not implement them is never checked for services.

**Two per-shop settings for what a shop shows that is not a listing**
(the registry sets them; owner, 2026-12-07, for the PC shops):
`skip_categories` names categories whose listings are not stored at all
(used and open-box stock; matched like the services skip, folded, filed
categories only). Shopify and WooCommerce only (`categories_on_every_pass`):
Odoo's whole-shop pass and Wix's merchandising galleries name no category,
and would store, uncategorized, what a category partition skipped. List the
names in the crosswalk's `ignore` too, or drift reports them. Any adapter
takes `placeholder_prices`, amounts a shop shows instead of a price
(Compumarts' 1 EGP on out-of-stock items and 1,070,000 on others): such a
price, the listing's or a variant's, is stored as none, like
price-on-request, with what was shown kept as `attributes.placeholder_price`
and the "was" price dropped.

Suppliers do publish SKUs, and they are usually **private catalogue codes, not
MPNs** (one shop uses numeric ids, another descriptive ones). Across the
electronics shops' ~10k SKUs only 15 are shared by two suppliers, and those are
coincidences. Never group on a SKU, **unless the source is verified and opted
in** with `sku_is_part_number = true` (Shopify and Odoo adapters; any other
refuses the key). Some electrical shops' SKUs are the maker's own references
(Schneider `A9F77150`, the same breaker in every shop), measured before opting in:
coverage, exact matches with another shop, and a sample of them read as the same
product (owner, 2026-11-24). An opted-in SKU becomes `RawItem.part_number`, so
it is stored as `attributes.adapter_part_number`, which `assign_identifiers`
uses instead of the title rules (so it works in a department with none), folded
and keyed `mpn:<domain>:ID` like a title code. It is **family-checked**: a SKU
one shop lists under titles that differ, values aside (one bulb and a 10-pack
under one SKU), is dropped as an identity for every shop, and those listings
then have no identifier (the title's rules are not consulted for them). It is still evidence, not proof: title
agreement admits and every veto refuses. A Shopify product with several variants takes no SKU (its
listing is the range, one SKU per variant); Odoo gives a template a reference
only when it has one variant. Matching one shop's listing to one variant of
another's range is not built (owner's call).

## AI and model work

Matching with local models (`ml/`, `docs/ai/`, indexed in `docs/ai/README.md`) is design work the
owner decides.
An agent or a session recommends; it does not choose.

- **Show before running.** Before any experiment, put the full prompt in front of
  the owner as options with real snippets: the instructions and rules, how to
  compare, what counts as the same product, the question, how each listing's
  data is injected (labelled fields, how a missing field is shown, what is left
  out, e.g. price), the label policy, thresholds, the sample design and how
  candidates are found.
- **A judge's prompt carries the owner's policy.** The labelling rulings
  (the private configuration's `labels/README.md`, mirrored in
  `docs/ai/decision-review.md`) apply to
  the judges, not only to labellers: a brand alone never makes a different
  product; a missing or unmentioned field is compatible, never a difference;
  drop-in revisions are the same; a stated contradiction in value, size,
  rating, form or pack size is different. Listings are injected as clearly
  labelled fields with missing ones marked as not stated.
- **No silent defaults.** A choice an earlier experiment made ("simplest within
  noise", an agent's prompt, a threshold) does not carry into later work
  unreviewed. When a finding changes its premise (new rulings, new data),
  revisit it with the owner. Every AI decision, and who made it, is recorded in
  `docs/ai/decision-review.md`.
- **Labels are hard-won.** Pairs, keys and answers live with the listing ids
  beside each label in the private configuration's `labels/` (versioned), never
  only in a session's scratch folder or the public repo: a reboot erased the
  Phase C labels that way.

## Conventions

- Python: ruff, line length 100. `make fmt` before committing. CI pins ruff — do
  not float it, an unpinned formatter silently changed its rules and kept CI red
  for a month.
- Migrations: autogenerate from `packages/schemas`, then **read the generated file**
  before committing.
- Tests live in `apps/ingestion/tests` and `apps/api/tests`, and run against a
  real Postgres (the schema needs JSONB/UUID). Each `conftest.py` forces
  `DATABASE_URL` to a database of its **own test session**: the base name
  (`makhzan_test`, `makhzan_api_test`, or `TEST_DATABASE_URL`'s) suffixed with
  the process id or `TEST_DB_SUFFIX`, created at the start and dropped at the
  end. So it can never truncate your dev data, and any number of runs (both
  suites, two worktrees, two agents) can go at once; one shared database used to
  fail them with `StaleDataError` and "cache lookup failed for type". A session
  killed outright leaves its database behind; drop it by hand.
  `make test-ingestion` / `make test-api` run one suite on its own.
- The API suite drives the real app in-process over an ASGI transport and hits a
  real database; only the Meilisearch client is faked, because a filter built on
  the wrong attribute returns a plausible result set rather than an error, and
  that is exactly what needs asserting.
- **Say plainly when something is not fully done.** A first step, a stopgap, a config
  workaround instead of a code fix, or a known remaining gap is named as such, up front,
  in the commit, the PR description and any report, with what the full fix would be.
  Never let a partial fix read as complete (product ids once looked "handled" when only
  redirects had shipped).
- Commits: conventional prefixes (`feat:`, `fix:`, `docs:`, `ci:`, `style:`).
  Explain *why* in the body, especially for anything that corrects a wrong
  earlier diagnosis.
- **A change people would notice goes in `CHANGELOG.md`**, under `[Unreleased]`, in
  the same PR: a feature, a fix to something visible, a change to the API or MCP
  tools. Written for someone using makhzan, not for its developers; refactors, tests
  and CI do not go in. A release is a new dated section that opens with a bold
  one-line headline; merging it publishes the release (`docs/DEPLOYMENT.md`,
  "Releases"). Pick the version by SemVer: a removed or renamed API field or MCP
  argument is a major bump.

## Current state

See `docs/ROADMAP.md` for what is done, in progress, and next.

The frontend is built to `docs/DESIGN.md` (the November 2026 redesign): the data
behind each layout decision, the page tree and URLs, the style tokens, and rules
(C1–S8) that tests enforce. Read it before touching the frontend. What comes next
(projects, blog, accounts, supplier pages) is `docs/PRODUCT.md`.

**Every static page is an article** (the owner's rule, 2026-12-16; docs/DESIGN.md,
"Articles"): an entry in `lib/content/articles.ts`, its copy as data in `lib/content/`, and a
route in `app/(site)/(articles)/` that renders `ArticleLayout`. Never give one a layout or
markup of its own: if it needs something new, add a block to `lib/content/article.ts` and
`components/article`. `tests/articles.test.tsx` fails a static page outside the system.

`apps/web` has vitest unit tests and Playwright e2e specs under `apps/web/tests`
(`pnpm exec vitest run`, `pnpm exec playwright test`); they are not part of
`make test`, which is the Python suites. Run them when touching the frontend —
they catch prop and state changes the build does not.

Known gaps worth naming: identifiers are read for electronics, tools, chemicals
and seals-bearings only. The other 14 domains have their own taxonomies but no
identifier rules (their codes are family-level or sizes, and each is one shop
today), so their listings group less (`docs/DOMAIN_GENERALIZATION.md`).
Computer hardware (2026-12-07) is the one where this costs most: four shops
selling the same parts, and no identifier rules yet, so its listings do not
group across shops until the owner designs its matching.
