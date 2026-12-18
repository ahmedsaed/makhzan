# Crawler scheduling: more freshness from the same requests

Status, 2026-11-19: **Phases 0 and 1 are implemented, with T1 shipped in
shadow.** The owner approved Phase 1 on 2026-11-13. Phase 0 (measurement)
shipped beside it: the per-listing check log (`listings.checks`, `changes`,
`first_checked_at`/`last_checked_at`, `pipeline._count_check`), validator
logging (`stats.validators`, T11), category churn (`stats.categories`) and
`make freshness` (`scripts/freshness.py`). Phases 2 and 3 are not started;
the one piece of T3 that exists is the re-check of a listing a person reported
(`worker/recheck.py`, below), not a volatility lane. Suppliers are named by
role, as in CLAUDE.md.

## The rule that does not change

Better *choices* of which requests to send, never more requests:

- one request at a time per host, at least 15 s apart (or the host's Crawl-delay);
- every request goes through `take_turn` (`worker/http.py`), robots.txt
  checked on the full URL, the source's identity, and its Retry-After and
  error slowdown;
- `max_pages_per_run` stays the hard ceiling;
- `stats.pacing` is what was sent, and stays public-safe. New request purposes go
  in `stats.requests` as labels only.

Archiving stays cycle-gated and keyed on `last_seen_at`. Nothing archives on
partial evidence: a listing's absence from a confirmation, a sitemap or a failed
check is never the reason it is archived. Per-page checkpointing is untouched.

## What production showed

`price_observations` (one row per change, since 2026-11-09) gives each listing
one interval-censored sample. Read these as orders of magnitude, not rates:

- **Most listings almost never change.** About 3 % moved in 3–4 weeks (shop 2's
  bulk reprice aside). A uniform weekly sweep spends almost every request
  confirming an unchanged price.
- **Change is concentrated.** Listings at 200 EGP or more are about 24 % of
  listings and carry about 76 % of price changes. Out-of-stock listings restock
  at ~9 % in three weeks.
- **Change comes in shop-wide repricing waves** (median ×1.10, almost all up),
  not as independent events.
- **Multi-day offset paging skips listings.** Shop 1 archived 173 listings on
  2026-11-12. 48 of them came back within two cycles under the same id: they
  had not gone, the sweep had missed them (W5).

## Where the requests went (the waste)

- **W1.** The Odoo shop reads each product twice a cycle (170 leaf categories
  plus the whole-shop pass), and every partition pays one request for the repeat
  page Odoo serves after its last. That is 497 requests a cycle for 2,877
  listings.
- **W2.** Every WooCommerce and Shopify partition pays one request to read an
  empty page.
- **W3.** Every listing is re-read at the same cadence, whatever its volatility.
- **W4.** The order is fixed regardless of value. The details backfill is
  newest-first.
- **W5.** Offset paging over several days skips listings, and a skipped listing
  is archived.

## The plan

| Phase | What | State |
|---|---|---|
| 0 | Measure: a per-listing check log, a freshness report, validator logging, category churn | **implemented**; collecting data |
| 1 | T1 short-page end, T2 (a), T4 confirm before archiving, T12 sitemap veto, T10 details ordering | **implemented**; T1 ships in shadow |
| 2 | WooCommerce lanes: modified-since (T5), `include[]` recheck (T3), wave sentinels (T9), newest page (T13) | not started; needs decision D2 (only the reported-listing re-check below uses `include` so far) |
| 3 | Per-listing change rates (T7), click-weighted importance (T8), T2 (c), marketplace partition order | not started; needs Phase 0 data |

### Phase 1, as built

**T1, ending a partition on a short page** (`worker/sources/short_page.py`). The
Odoo, WooCommerce Store API and Shopify adapters can end a partition on the page
that says it is the last. For Odoo that is the pager's disabled "next" item, or
no pager on page 1. For WooCommerce it is fewer than 100 products, or
`X-WP-TotalPages`. For Shopify it is fewer than 250 products. This saves the
terminal request: about a third of the Odoo shop's cycle.

Each source sets it with `end_on_short_page = "shadow" | "live" | "off"`. The
default is **shadow**: behaviour is unchanged, and each run records in
`stats.source_report.short_page` whether the stop would have been right:

- the next page is empty, or (Odoo) adds no new ids: the stop agrees;
- anything new on that page is a disagreement.

A verdict that falls in the next run (one page a run) travels in the report's
`pending`. `make status` shows, per source, the partitions compared and the
disagreements since the last completed cycle began. It says "ready" after a full
cycle with zero disagreements. **Going live is a config change per source, made
by the owner after that cycle; it is not done.**

**T2, the Odoo shop's double read: option (a).** Both passes stay, the leaf
categories and `/shop`, and T1 provides the saving: ≈ 497 → ≈ 326 requests a
cycle, once T1 is live. There is no structural change.

**T4, confirm before archiving** (`pipeline.Confirmer`). When a cycle completes,
its candidates (active, `last_seen_at` before the cycle began) are first put to
the source, most recently seen first, up to 500 a run. Beyond 500 the cycle
archives as before: that is a shop that changed, not drift.

- WooCommerce: `include=<ids>&per_page=100` on the Store API, 100 ids a request.
  - A returned product is upserted like any card: seen and verified, with
    `via = "confirm"` on its history row. It never clears a category and
    does not count as category churn.
  - A returned product that is not upserted (skipped as not a product, routed
    to review, failed) is not kept: it archives like an absence.
  - One not returned is archived.
- Requests are counted as `stats.requests.confirm`. Every one goes through
  `take_turn`, and counts against the run's ceiling as one more partition
  would: at most `max_pages_per_run`, within what an adaptive page budget has
  left. The run's time and its host's refusal are checked before each one.
- Candidates not asked about (the asking failed, the budget or time ran out)
  are not archived. The cycle stays open with every cursor exhausted, and the
  next run asks again. The hold is bounded:
  - after 2 runs whose asking failed, the unasked archive as before;
  - after 3 runs held for want of room to ask (the Odoo shop's 20 pages a
    run), the remainder archives as before;
  - after one cycle of time from when the sweep finished, or from when a
    person last resumed the shop or the crawl if later (`sources.resumed_at`,
    `crawl_pause.resumed_at`) (the source's `target_cycle_days`, else as long
    as the cycle took, at least a day), whatever is left archives as before.
  - a run held because the shop or the crawl is paused counts against none
    of these (`worker/pause.py`).
- Hold time is not part of `stats.cycle.cycle_seconds`: a held cycle's length
  ends when its sweep did.
- Never on a `limit=` run.
- Sources without a cheap way to ask (Shopify, Wix, the marketplace) archive as
  before.

**T12, the sitemap as an archive veto (the Odoo shop).** One `/sitemap.xml`
request per confirmation:

- a candidate it does not list is archived;
- one it lists is held, and its product page is read, at most 20 a run:
  - the product's own page keeps the listing, setting `last_seen_at` only,
    since no price is read;
  - a 404/410, or a redirect elsewhere, archives it;
  - any other page error leaves only that candidate unasked; a refusing host
    leaves the rest unasked;
  - held candidates with no room left this run wait for the next.

Sitemap presence never sets `last_seen_at`, because a sitemap can lag the shop.
A sitemap that is no usable census vetoes nothing, and the cycle archives as
before: a 404, gzip-only files, an index of more than 5 files, no product
pages, or one disallowed by robots.txt. A 5xx or a refusing host on the sitemap
is a failed attempt. `sitemap_veto = false` turns the veto off.

**T10, details ordering.**

- Never-fetched listings are read in order of importance,
  w = 1 + 1·[in a product several suppliers offer] + 0.5·[in stock], then
  newest first.
- For card-hash sources (the Wix shop, the marketplace), the age-based refresh
  adapts per listing, as Nutch's AdaptiveFetchSchedule does:
  - ×0.8 after a re-read that found the page changed (a change never
    lengthens the interval);
  - ×1.4 after one that found it unchanged;
  - kept between 30 days (or `max_age_days`, if lower) and the source's own
    `max_age_days`, in `attributes.details_interval_days`. The configured age
    stays the ceiling, so adapting only brings a volatile page forward. It
    never leaves a page longer than the owner set. This departs from the
    plan's [30, 180] range, which would have stretched past a 90-day setting.
- That key is carried over by the list-page upsert, like the other details keys.
- The Odoo shop's token is its own last-write stamp, so its age stays fixed.

`make status` shows the T1 tally under SHORT-PAGE END and each source's last
confirmation under CONFIRM BEFORE ARCHIVING.

**Re-check first (added 2026-11-17, `worker/recheck.py`).** Not a Phase 2 lane:
when a person accepts a "wrong price or stock" report, the offers ticked get
`listings.recheck_requested_at`. The next full run reads them first where the
adapter can re-read by id (`rechecks_by_id`, WooCommerce's `include`, the same
call T4 uses; at most 100 a run, counted as `stats.requests.recheck`), else at
their partition's turn. Only a read that writes price and stock clears the
marker; the details stage never does. Paused shops and `limit=` runs ask
nothing.

### Known gaps in Phase 1

- **T1 is not live anywhere.** It needs one shadow cycle per source with zero
  disagreements, then a config change.
- **A held confirmation pauses the sweep.** While a cycle is held, no new cycle
  starts, so the source sweeps nothing until the confirmation succeeds or a cap
  passes. That is normally one day, at most two runs on failure or three on a
  page backlog. Holding is still preferred to archiving stock the shop still
  sells.
- **Hidden out-of-stock products.** A WooCommerce shop that hides out-of-stock
  products may leave them out of an `include` answer too. Those archive as
  before; `hides_out_of_stock` shops keep them through their unlisted pass.
- **Unverified on the live shops:** `include` with 100 ids, and the Odoo
  shop's pager markup and sitemap layout. Shadow runs and the confirmation's
  own report settle them. A sitemap that lists no products vetoes nothing; it
  is never read as "nothing exists".

## T2 option (c), for later

Sweep `/shop` every cycle for price and stock, and the 170 leaf categories only
every Nth cycle, for category.

- **Cost.** With T1 live, ≈ 96 + 230/N requests a week: ≈ 154 at N = 4. Or, at
  today's spend, prices and stock checked about three times a week instead of
  once.
- **Why it is safe for categories.** The `/shop` pass already carries no
  category signal (`knows_category` is False), so it never erases one.
- **Risks:**
  - a new product stays uncategorized until the next leaf sweep, because the
    source is authoritative and nothing is inferred for it;
  - a product the shop moves between categories keeps the old category for up
    to N cycles;
  - the crosswalk-drift `unused` report only means something on cycles that
    swept the leaves, so it must be computed from those alone;
  - a leaf-only product (one `/shop` does not show) would be seen only every Nth
    cycle and archived in between. The two passes must be diffed first, as
    CLAUDE.md requires before any partitioning change.
- **What Phase 0 must show first.** The per-sweep category record
  (`stats.categories`, in `make freshness`) must show
  **category churn below ~1 % of listings a cycle**, measured over at least two
  closed cycles. It must also show that no product is reachable only through a
  leaf. Then N can be chosen from the churn, with N = 4 as the starting point.
- **Multi-category products.** Much of that churn is a product filed under
  two leaves the crosswalk maps differently: the leaf swept last wins, so it
  flips each cycle. Since 2026-11-19 each category partition records the
  shop's category names it saw a listing under, per cycle, in
  `attributes.categories_seen` (the Odoo and Wix adapters,
  `records_categories_seen`), and `./makhzan categories-seen [--source ID]
  [--conflicts-only]` reports them (`worker/categories_seen.py`). Since
  2026-11-24 the pipeline files such a product by the owner's rule over the
  names seen in both kept cycles, not by sweep order, so that churn stops
  (CLAUDE.md; step 3 of the rule is not built).
- **What it needs in code.** A per-partition cadence in
  `_partitions_for_this_run`: a leaf partition is due only every Nth cycle, and
  the cycle-close check expects only the partitions due this cycle. Archiving
  must then key on the partitions that ran. A listing seen only by leaves keeps
  its `last_seen_at` from the last leaf cycle, so it needs the T4/T12
  confirmation, or an exemption, before any archive.

## A page that keeps failing

A partition stops at the page that failed, and the next run starts there, so a
host that rate-limits mid-catalogue cannot make the tail unreachable. The
reverse case had no way out: a shop that answers *one* page with an error
every time held its partition at that page for ever, and with a long
`Retry-After` on the error, the whole shop. Production showed exactly that: a
shop answered one page with a 503 and `Retry-After: 86400`. Each night's 24 h
hold ended a minute or so after the next run started, short enough (under
`RETRY_AFTER_CAP`, 600 s) to be waited out in place; the run's first page was
that page again, its 503 armed a fresh 24 h hold, and every other partition
was refused unsent. The shop read 0 items a night, its first cycle unfinished.

**First, broken pages are told from a shop that is down**
(`pipeline.BrokenPageCheck`; owner, 2026-12-16, widened 2026-12-18). A page a
run gets a server error (5xx) for, with a `Retry-After` past `RETRY_AFTER_CAP`
(a shorter wait `_request` already waits out and retries itself), is first
**read once more**, at the host's pace, its `Retry-After` lifted for that one
request (owner's ruling, 2026-12-18; at most `MAX_PAGE_RETRIES`, 3, a run). A
second read that gets no answer at all (a timeout) leaves the first answer to
count. If that loads, nothing is
counted and the host is left free (`stats.page_retries`). If it fails too, the
page is put aside and its `Retry-After` lifted from the host. The next page the
sweep wants anyway, in another partition and at the usual pace, is the check:

- **It loads:** every page put aside is passed over the same night, the run goes
  on, and each `Retry-After` binds that page's URL alone (kept in `host_holds`
  like a host's).
- **It fails with a server error too:** it is read once more and put aside with
  the others, up to `MAX_PAGE_CHECKS` (3) pages a run; the next page is the check.
- **Anything else fails, the third is put aside and the next fails too, or
  nothing was left to check with** (one partition, or the run's budget spent):
  the hold is back on the host, the longest of them, and the run stops there.
  Each page put aside counts a failed run, as below.

Why three and a second read: the Elnekhely shop answers several pages a night
with an instant, empty 503 and `Retry-After: 86400`, to every client, each
loading again minutes later (2026-12-18: graphics-card p3 failed and loaded two
minutes apart from the same machine). With one check a run, the check page was
often one of them, and the run stopped after two pages. A shop that is really
down now costs up to 7 page requests a run (three pages read twice, one last
check) before it is left alone; it was 2. A 403 or a 429 is never read again or
checked: those are about us, not a page.

**Two 403s in a row end the run** (owner, 2026-12-18: "after the first one or
two"). On 2026-12-18 a new shop's first run sent 20 GraphQL requests, one per
category, and its Cloudflare edge answered every one with 403: it refused
makhzanbot from our data-centre address, and nothing stopped the run. Now the
run's `RequestLog` counts its own host's answers to `http._request` (list
pages, cycle data, the re-check and the confirmation, product pages; not
robots.txt, not another host such as an image CDN): a 403 adds one, any other
answer from that host resets the count. At `REFUSALS_TO_STOP` (2) `_request`
raises `HostRefused`, a `HostBackingOff` for the run's own host, in place of
the second error, and refuses to send that host anything more in the run. The
run then stops like any refusal by its own host: one error per answered page,
`stats.stopped` ("refused (403) by the host twice in a row: the run stopped,
the cursors resume next run"), every cursor kept, the partitions after it not
touched, cycle data not stamped as attempted. Both answered pages count once
in `_note_failed_page`, as any error answer does. An answer is counted for the
host the request was sent to, so a shop whose pages redirect to `www.` (or a
CDN) and are refused there counts as its own host refusing. Refused while
confirming, what happens to the candidates is the adapter's: the Odoo,
OpenCart, Magento, Locafy and woocommerce_html adapters catch the
`HostBackingOff` and stop asking, so those not yet asked are held for want of
room (`held_runs`), not counted as a failed check; WooCommerce's `include`
confirmation lets it through, and the check counts as failed. Either way
nothing unasked is archived, `stats.stopped` says why, and the details stage
is not started; it stops at its own first 403 anyway. Two, not
one: a single 403 can be one restricted page, and stays that page's error.
Not 429, which has `Retry-After` and the slowdown; not 401, never seen and a
missing credential rather than a refusal of us. A shop that refuses us is so
asked twice a night (plus robots.txt), not once per partition.

The count, for what the check does not settle (`pipeline._note_failed_page`; `source_cursors.failed_page`,
`failed_runs`, `skipped_pages`):

- **Only an answer counts.** A run whose request for the page came back with an
  HTTP error status (`HTTPStatusError`: 4xx or 5xx, after `http._request`'s own
  retries) adds one to the page's count. A 429 does not: it is about how often
  we ask, not about the page. Nor does a page refused before sending
  (robots.txt, a host still held), a relayed request no fetcher sent
  (`FetcherUnavailable`), a timeout or a connection error: they
  say nothing about the page. A relay failure is never a shop's `Retry-After`
  either: worker/relay.py raises, and never sets a hold.
- **After `STUCK_PAGE_RUNS` (3) runs in a row on the same page** the cursor
  moves to the next page. Nothing more is sent in that run, which stops as it
  would have; the next run starts after the page, once the host's hold is
  over. The page goes in the cursor's `skipped_pages`.
- **A second page passed over in the same partition and cycle ends the
  partition** there (`MAX_SKIPPED_PAGES`; the entry is marked `ended`), so a
  host refusing every page is not walked through one page every few days.
- **A cycle that passed a page over archives nothing.** What the page listed
  was not seen, so nothing may be retired for being unseen. The cycle still
  closes, its cursors reset and the next starts; `stats.cycle.skipped_pages`
  says what was passed over.
- **Reading the page clears its count.** The count outlives the cycle, so a
  page still broken next cycle is passed over at its first failure rather than
  after three more runs; a different page failing starts again at one.

Politeness: the check is at most one request a run sent while a `Retry-After`
stands, and only after a server error. Otherwise none is sent sooner, and the
`Retry-After` binds the host as before. **A hold now survives a restart**
(`worker/holds.py`): `_NOT_BEFORE` is process memory, and a deploy between two
runs let the next run ask the shop about 20 s before its 24 h were up. Every
run stores its hosts' pending holds in `worker_state["host_holds"]` (the wall
time each ends) when it ends; every run, and the worker at startup (for the
probe), loads them back before sending anything.

What it costs: a page passed over is not refreshed that cycle (its products
keep their last price and stock until the next cycle reads them, or a run reads
them under another category), and the cycle archives nothing. A page that fails
three runs in a row for a passing reason (a shop down two days) is passed over
once. And when the failing request comes late in a run, its 24 h hold still
covers the next night's start by more than `RETRY_AFTER_CAP`: that night is
refused before sending anything, and the night after is free.

`make status` shows a partition waiting on such a page ("stuck on `<partition>`
page N: the shop answered it with an error N runs in a row") and every page
passed over this cycle.

## Decisions and their state

- D1, what to do with the savings: bank the Odoo shop's T1 saving.
- D3, lane sightings may set `last_seen_at`/`last_verified_at`: applied to T4's
  WooCommerce re-reads.
- D4, the Odoo shop's double read: (a) now; (c) in Phase 3 if churn is low.
- D5, sitemap as a veto, never as "seen": applied.
- D6, importance weights before click data: the starting weights above.
- D11, details backfill order: importance first, then newest.
- D2, D7–D10 and D12 belong to Phases 0, 2 and 3.

## Further reading

- `docs/crawler-scheduling-plan.md`: the research behind this plan (change rates measured on production, the techniques T1–T13, metrics, invariants and decisions D1–D12).
- `docs/crawler-phase3-design.md`: the design for Phase 3 (visits and change rates steering a gentler, longer coverage sweep); open decisions P3-D1–D12.
