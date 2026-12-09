# Local development

## Prerequisites
- Docker (for Postgres, Meilisearch, Redis)
- Poetry (Python deps)
- pnpm (web deps) — `corepack enable pnpm`

## Quick start

```bash
make setup     # .env + services + dependencies + migrations
make test      # verify the ingestion, api and AI worker (ml/tests) suites pass
make api       # then, in another shell: make web
```

`make help` lists every target. The rest of this document explains what those
targets do and how to work with the pieces individually.

## 1. Environment
```bash
cp .env.example .env
```

## 2. Infrastructure
Bring up the backing services (no image builds needed):
```bash
docker compose up -d db search redis
```
Postgres → `localhost:5432`, Meilisearch → `localhost:7700`, Redis → `localhost:6379`.

## 3. Database migrations
Migrations live in `packages/schemas` (Alembic, async). Run from there.
`DATABASE_URL` points at `db` inside compose, so from the host use `localhost`:
```bash
cd packages/schemas
poetry install
DATABASE_URL="postgresql+asyncpg://makhzan:makhzan@localhost:5432/makhzan" \
  poetry run alembic upgrade head
```
After changing a model in `makhzan_schemas/models.py`, autogenerate a revision:
```bash
DATABASE_URL="postgresql+asyncpg://makhzan:makhzan@localhost:5432/makhzan" \
  poetry run alembic revision --autogenerate -m "describe change"
# review the generated file in migrations/versions/ before committing, then upgrade
```

## 4. Run an ingestion (bounded, for testing)

Sources are rows in the `sources` table, seeded from a `sources.toml`
(`make setup` does this; re-run `make sources` after editing the file):
```bash
make sources                              # upsert every source in the file
make ingest SOURCE=<source-id> LIMIT=10
```
The real suppliers and their crosswalks are in a private repository. Clone it
beside this one, as `../makhzan-config`, and every `make` target picks it up —
sources, crosswalks, bespoke adapters, and its tests in `make test-ingestion`
(`PRIVATE_CONFIG=<path>` if it lives elsewhere). Without it, a clone runs on
`config/sources.example.toml`: the fixture source only, no crosswalks, and the
per-crosswalk tests skip. That file also documents the format.
Omit `LIMIT` for a full run.

`limit=` also keeps the run *ephemeral*: cursors are left untouched and nothing
is archived, so testing never disturbs a real sweep's resume point.

A full run sweeps every partition of the source and checkpoints after each page.
To run one partition on its own — the unit of work for splitting a source across
workers — use `run_partition`:
```bash
DATABASE_URL="postgresql+asyncpg://makhzan:makhzan@localhost:5432/makhzan" \
  poetry run python -c "
import asyncio
from worker.sources.registry import load_adapters, get
from worker.pipeline import run_partition
async def main():
    await load_adapters()
    await run_partition('shop-a', get('shop-a'), 'instock')
asyncio.run(main())
"
```
Inspect resume state with `select * from source_cursors;` — `next_page` is where
the next run picks up, and `exhausted` marks partitions already swept this cycle.

## 4b. Working against real data

Logic changes to grouping, crosswalks or search are hard to judge against a
handful of fixtures — the failures that matter (a family prefix gluing 22
listings together, a crosswalk key that stopped matching) only appear at
catalogue scale. So pull production down and work on a copy:

```bash
cp .env.local.example .env.local   # then fill in DEPLOY_HOST
make db-refresh                    # = db-pull + db-load
```

Separately if you prefer:

```bash
make db-pull                       # snapshot into seed/, read-only on the server
make db-load                       # replace the local DB with the newest dump
make db-load DUMP=seed/older.dump  # or a specific one
```

`db-pull` runs `pg_dump` inside the production db container and streams the
result back over SSH. It writes nothing on the server and does not block
writers, so it is safe against a live stack. Connection details come from
`DEPLOY_HOST` / `DEPLOY_USER` / `DEPLOY_PATH`, read from `.env.local`, which is git-ignored along with the dumps.

`db-load` **drops your local database** and rebuilds it from the dump, then
applies migrations (a dump is only current to the day it was taken), resets the
sweep cursors, and rebuilds products and the search index. It only ever talks to
localhost. `SKIP_REINDEX=1` skips the last step; `CONFIRM=yes` skips the prompt.

> **Why the cursor reset is not optional.** A dump carries whatever sweep state
> the server had mid-cycle: which partitions were already visited, and when the
> cycle started. Archiving is cycle-gated and keys off `cycle_started_at`, so a
> restored mid-cycle state makes the first local sweep believe the partitions it
> did not visit were checked and never seen — and retire them. A dump taken
> mid-session would have archived roughly 16,600 live listings of the largest supplier. Cursors
> are progress, not data, so clearing them costs nothing.

After a load, `make status` shows what you have, and the product IDs will differ
from the server's if grouping has changed since the dump was taken.

## 5. Search index
The Meilisearch index (`products`) is a rebuildable projection of the DB, one
document per listed product, carrying every active listing's titles, brands
and part numbers in its `member_*` fields (`makhzan_schemas/search.py`), so a
listing is findable whatever product it was grouped into, and its category's
English and Arabic names, searched below every title. There is no listings
index, and nothing indexes incrementally:
each rebuild (`rebuild_and_reindex`, `worker.regroup`) regroups and then
rebuilds the whole index in a staging index swapped in. `make migrate` (and so
`make setup`) applies the index's settings with `python -m worker.ensure_index`,
as the deploy does: after pulling a change to the searched attributes, an old
index makes `/search` fail until it runs. When the searchable attributes changed
it also queues a rebuild for `make worker`. To rebuild it from the groups as
they stand:
```bash
cd apps/ingestion
DATABASE_URL="postgresql+asyncpg://makhzan:makhzan@localhost:5432/makhzan" \
MEILI_URL="http://localhost:7700" MEILI_MASTER_KEY="dev-master-key-change-me" \
  poetry run python -c "
import asyncio
from makhzan_schemas.db import SessionLocal
from worker.indexer import get_client, reindex_all
async def main():
    async with SessionLocal() as s:
        print('indexed', await reindex_all(s, get_client()))
asyncio.run(main())
"
```

### Measuring search quality
`apps/api/search_quality/queries.toml` holds real queries (the students' report,
and representative ones per department: part numbers, generic nouns, Arabic,
typos, brand plus type, specs) with the products a good search returns, by
permanent product id or by category and title rule. `make search-quality`
scores a running API against them: success@3, success@10, MRR, precision@10
and `not_top` violations, per query and by kind and department. It is read-only,
one request at a time, and never runs in CI.
```bash
make search-quality ARGS="--json before.json"          # local API on :8000
# ... change the ranking, reindex ...
make search-quality ARGS="--compare before.json"       # what got better or worse
make search-quality API=https://makhzan.merope.dev/api ARGS="--delay 1"   # the live site
```
The local catalogue lacks the shops a dump does not carry (computer hardware is
live-only): pass `ARGS="--skip-department computer-hardware"` there. Judgements
are drafts (`status = "draft"`) until the owner confirms them.

The API itself reorders the head of a word query's results by **category
intent** (CLAUDE.md, "Category intent"; `apps/api/app/search.py`), so a ranking
change is measured through a running API, not Meilisearch alone, and `/search`
reports the intent it applied in `category_intent`. Its tunables
(`INTENT_SHARE`, `INTENT_BOOST`, `INTENT_WINDOW`, `INTENT_MIN_MATCHES`) are
module constants: score a candidate value by serving the API with it patched and
running the harness with and without `--in-stock`.

## 6. API
```bash
cd apps/api
poetry install
DATABASE_URL="postgresql+asyncpg://makhzan:makhzan@localhost:5432/makhzan" \
MEILI_URL="http://localhost:7700" MEILI_MASTER_KEY="dev-master-key-change-me" \
  poetry run uvicorn app.main:app --reload   # http://localhost:8000
```
Tests (needs Postgres running; each run creates its own `makhzan_api_test_p<pid>` database and drops it after):
```bash
make test-api            # or: cd apps/api && poetry run pytest
```

Endpoints:
- `GET /health`
- `GET /search?q=ESP32&category=electronics:resistors&domain=&in_stock=true&fresh=&min_price=&max_price=&min_suppliers=&shop=&facets=&sort=price:asc&limit=&offset=`
  (returns products; `shop` is a supplier slug: only products with an offer from that shop;
  `category_intent` names the category whose best matches were moved first under "Best match",
  or is null: CLAUDE.md, "Category intent")
- `GET /products/{id}`, `/products/{id}/redirect`, `/products/{id}/similar`, `/products/{id}/history`
- `GET /listings/{id}` (includes nested supplier + category + description), `/listings/{id}/history`
- `GET /categories?domain=` (taxonomy with per-category product counts), `GET /stats`
- `GET /suppliers` (every shop: active/in-stock counts, last checked, domains)
- `GET /suppliers/{slug}` (the same, plus location and top categories)
- `GET /suppliers/{slug}/listings?in_stock=&limit=&offset=` (in stock first, then freshest)
- `GET /crawler/activity` (what each run sent, for `/how-we-crawl#activity`)
- `GET /sitemap/products`, `GET /reports/token`, `POST /reports`
- `GET /.well-known/http-message-signatures-directory` (makhzanbot's Web Bot Auth key)
- `GET /docs` (OpenAPI UI): local only, with `API_DOCS=1`, which `make api` sets. Production
  serves no schema; the public agent interface is the MCP server (`make mcp`, `docs/mcp.md`)

Web routes: the page tree in `docs/DESIGN.md` (`/`, `/search`, `/products/[id]`,
`/departments/…`, `/shops/…`, `/how-we-crawl`, `/for-suppliers`, and the content pages).

**Categories:** each department's taxonomy and keyword resolver live in its `DomainProfile`
(`makhzan_schemas/domains/`, `resolve_category_slug`); crosswalks are in the private configuration.
New ingestion assigns categories automatically. To regroup products and rebuild the
index, `poetry run python -m worker.regroup` (from `apps/ingestion`; `make reindex`).
Never `worker.backfill` for that: it re-infers every category from titles and erases
the ones crosswalks set.

## 7. Web (Next.js + shadcn/ui)
Uses **pnpm** (shadcn's Base UI template). Enable via corepack if needed: `corepack enable pnpm`.
```bash
cd apps/web
pnpm install
API_INTERNAL_URL=http://localhost:8000 pnpm dev   # http://localhost:3000
```
Pages fetch on the server, so `API_INTERNAL_URL` is where the Next server reaches
the API; the browser only ever calls `/api`. `apps/web/README.md` has the details
and the test commands.

> **Port conflicts:** if 3000/8000 are already in use, run the web app on another
> port (`pnpm dev -p 3100`), start the API on a free port
> (`uvicorn ... --port 8001`), and set `API_INTERNAL_URL=http://localhost:8001`
> for the web app.

> Full containerized run (`docker compose up` building api/ingestion images) also
> works, but the above host-side loop is faster for iterating.
