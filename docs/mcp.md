# The MCP server

makhzan's public interface for agents: a remote, read-only, anonymous MCP server
at `<SITE_URL>/mcp` (production: `https://makhzan.merope.dev/mcp`). The REST API
under `/api` is the web app's own backend, not for third parties, and serves no
OpenAPI schema or docs outside local development (`API_DOCS=1`, set by `make api`).

## Tools

All five are read-only (`readOnlyHint`, `idempotentHint`, `openWorldHint: false`),
with a `title`. Each returns `structuredContent` and the same data as compact JSON
text. Names and fields are a public interface: add, never rename.

`tools/list` is kept small, since every agent loads it before its first call
(about 5.2 KB on the wire; a test holds it under 8 KB): short descriptions, input
schemas without generated titles, and an `outputSchema` of just `{"type": "object"}`.
The full result shapes are `app/mcp/shapes.py`, and every result is validated
against them before it is sent. Listing them cost about 17 KB. Every argument
has a short description: agents choose tools and fill arguments by them.

Errors are one plain sentence the agent can act on (`limit must be between 1 and
25.`, `No product with id …; ids come from search_products results.`), never a
Pydantic dump; an unexpected failure says only that makhzan could not answer.

| Tool | Reads through | Returns |
|---|---|---|
| `search_products` | `app.search.search_products` | Products: lowest price of one (EGP), cheapest shop, shop count, stock, last check, page `url`. Caps: query 200 chars, `limit` ≤ 25, `offset` ≤ 200 |
| `get_product` | `routers.products.get_product` (+ `redirect_target`) | One product and its offers, cheapest first; each offer's shop, price, stock, check date, `shop_url` (the product on the shop's site, tagged `ref=makhzan.merope.dev&utm_source=makhzan.merope.dev&utm_medium=ai-assistant&utm_campaign=makhzan` as the website tags its links, so the shop can count what assistants sent; `website_url` too). Accepts an id or a product URL. `max_offers` ≤ 30, ≤ 10 with `include_details` |
| `list_categories` | `routers.categories.list_categories` | Departments, and their top-level categories (or one department's whole tree), with product counts rolled up the tree |
| `list_shops` | `routers.suppliers.list_suppliers` | Shops with listings, largest first |
| `get_shop` | `routers.suppliers.get_supplier` | One shop's resolved contact (phones, WhatsApp, email, address, map, hours, branches, and where each was published), top categories |

The tools never query the models themselves: hidden shops (`listed = false`),
archived listings and hidden-shop photos are filtered by the same code as the site.

**Defaults are the website's** (`apps/web/lib/results-query.ts`, `lib/product.ts`),
applied explicitly and reported in each result's `filters`:

- Product links (`url`) are the page's own address, `/products/{id}-{slug}`, the slug built as `apps/web/lib/routes.ts` builds it (`shapes.slugify`; a test runs the web's own cases), so a link answers 200 instead of redirecting.
- `search_products`: `in_stock` and `fresh` (checked within 45 days) default to
  true; within a `shop` whose own data is stale, `fresh` defaults to false, as on
  the shop's page. Both can be set either way. An empty result says how many
  products the defaults hid. `condition` defaults to `"new"`, as on the site:
  `"all"` shows every condition, `"used"` (or `"refurbished"`, `"open_box"`)
  only that one. Every hit, product and offer says its `condition`, and one not
  new says so in its note. Under `sort="relevance"` a word query's results are
  ordered as the website's: when most products matching every word share a
  category, its best matches come first (docs/search.md, "Category intent").
- `get_product`: offers are split as the product page splits them (listed, out of
  stock, stale; a fold is never the whole list). Only the listed ones are returned
  unless `include_out_of_stock` / `include_stale`; `hidden_offers` counts the rest.

A merged product id is followed once (`moved_from`) through a read alone: MCP
traffic does not count as a "use" for redirect retirement (decision 0005).

## Architecture

```
agent → your proxy (TLS) → web (Next.js rewrite /mcp → MCP_INTERNAL_URL/mcp) → mcp → Postgres / Meilisearch
                                                                                  └→ Redis (rate-limit counters)
```

- Code: `apps/api/app/mcp/` (`server.py` tools, `shapes.py` output models,
  `ratelimit.py`, `cache.py`, `main.py` the ASGI app). SDK: `mcp` 2.3
  (`MCPServer`), Streamable HTTP, `stateless_http=True`, `json_response=True`:
  no sessions or SSE, so any worker answers any request and the Next.js rewrite
  needs no streaming. Serves the 2026-07-28 protocol and handshake-era clients
  (2025-11-25 and earlier) from the one endpoint.
- Deployed as the `mcp` compose service from the api image
  (`uvicorn app.mcp.main:app`), like the broker: it cannot take the site's API
  workers, and stops alone.
- In front of the SDK: the kill switch, a 32 KiB body cap (`BodyLimit`), the
  per-visitor request limit; the SDK's Host/Origin check (DNS rebinding) allows
  `SITE_URL`'s host, `mcp:*`, and localhost.

## Limits and abuse protection

Per visitor (`client_ip.rate_limit_key`, IPv6 per /64), hashed with
`MCP_RATE_LIMIT_SALT` (else `REPORT_IP_SALT`) before it keys a Redis counter, so
no address is stored; counters expire with their window. Fail open if Redis is down.

| Limit | Default | Over it |
|---|---|---|
| Tool calls per visitor | 30 / minute, 1,000 / day | `isError` result: "Retry after N s" |
| Tool calls, everyone | 20 / second | `isError`: busy, retry in seconds |
| Calls in flight per visitor (per process) | 5 | `isError` |
| HTTP POSTs per visitor (any MCP method) | 120 / minute | HTTP 429 + `Retry-After` |

Results are cached in-process: search 120 s, product 60 s, categories and shops
1 h. `tools/list` and `server/discover` carry `ttlMs` of a day, `cacheScope: public`.

The posture is "answer a buyer's question", not a data feed (robots.txt says
`ai-train=no`): no list-everything tool, the offset cap, the daily limit.

Each call is logged: tool, outcome (`ok`, `error`, `limited`, `failed`), milliseconds,
User-Agent. Never the address: uvicorn runs with `--no-access-log`, and the service's
log is rotated at 3 × 10 MB. Rate-limit counters hold a salted hash and expire with
their window (a minute, or 24 hours for the daily one). `/privacy` says exactly this
(`apps/web/lib/content/privacy.ts`, held to the code by `tests/privacy.test.ts`).

## Configuration

`mcp` service (`docker-compose.prod.yml`, `.env.prod.example`):

| Variable | Default | |
|---|---|---|
| `MCP_ENABLED` | `false` | Off: every request but `/health` answers 503. The web reads it too (`/llms.txt`) |
| `SITE_URL` | `https://makhzan.merope.dev` | Links in results; an allowed Host/Origin |
| `MCP_RATE_PER_MINUTE` / `_PER_DAY` / `_GLOBAL_PER_SECOND` / `_REQUESTS_PER_MINUTE` | 30 / 1000 / 20 / 120 | |
| `MCP_MAX_CONCURRENT` | 5 | |
| `MCP_RATE_LIMIT_SALT` | `REPORT_IP_SALT` | |
| `MCP_MAX_BODY` | 32768 | Bytes |
| `MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS` | | Comma-separated, added to the defaults |
| `REDIS_URL` | | Unset: counters in process memory (development) |
| `MEILI_SEARCH_KEY` | master key | Optional search-only key |
| `MCP_INTERNAL_URL` (web) | `http://mcp:8000` | The rewrite target |

Turning it off: `MCP_ENABLED=false` and redeploy, or at once
`docker compose -f docker-compose.prod.yml --env-file .env.prod stop mcp`.

## Running and testing locally

```bash
make mcp            # http://localhost:8001/mcp, switched on, counters in memory
make web            # rewrites http://localhost:3000/mcp to it

npx @modelcontextprotocol/inspector          # Streamable HTTP, URL http://localhost:8001/mcp
claude mcp add --transport http makhzan-local http://localhost:8001/mcp
```

Production, once enabled: `claude mcp add --transport http makhzan https://makhzan.merope.dev/mcp`;
in Claude (web or desktop), Settings → Connectors → Add custom connector, the URL, no sign-in.

Tests (`make test-api`): `tests/test_mcp_tools.py` calls every tool in-process
through the SDK client against the test database (Meilisearch faked), checking
results against each tool's `outputSchema`, the defaults, hidden shops, error
paths and size budgets; `tests/test_mcp_http.py` runs the app under uvicorn and
over an ASGI transport with the SDK's Streamable HTTP client in both protocol
eras, and the Host check, body cap, kill switch and limits.

## Discovery

- The official MCP Registry: published as `dev.merope.makhzan/makhzan` from
  `apps/api/app/mcp/server.json` (8 December 2026). Bump `version` with
  `server.VERSION` (a test holds them equal) and publish again to change it.
- `/for-ai-assistants` (`apps/web/lib/content/agents.ts`): the public page about
  the server, for people connecting an assistant and for developers. It is the
  documentation URL the AI apps' directories ask for. It is listed in the
  footer and the sitemap, like every article.
- A browser opening `/mcp` (an `Accept` with `text/html`) is redirected there
  (`apps/web/next.config.ts`); MCP clients never ask for HTML and reach the server.
- `/llms.txt` (`apps/web/lib/llms.ts`): names `/mcp`, its tools and that page
  only while `MCP_ENABLED` is on.
- robots.txt disallows `/mcp` (no page; MCP clients do not read robots.txt).
- Not listed by the registry alone: Claude's and ChatGPT's directories do not
  read it, and each takes its own submission (below).
- Not done, deliberately: RFC 9727 `/.well-known/api-catalog`, and the Server
  Card and `ai-catalog.json` proposals.

## Publishing to the MCP Registry (owner)

The name `dev.merope.makhzan/...` is proved by HTTP authentication: the registry
fetches `https://makhzan.merope.dev/.well-known/mcp-registry-auth` (GET,
`Accept: text/plain`, `User-Agent: mcp-registry/1.0`, from Google Cloud
addresses; 200 only, **redirects are not followed**, body ≤ 4096 bytes, 10 s
timeout) and checks it against a signature made with your private key
([registry docs](https://modelcontextprotocol.io/registry/authentication)). The
mcp service serves that record from `MCP_REGISTRY_PUBLIC_KEY`, through the web's
rewrite, even while `MCP_ENABLED` is off; unset, the path is a 404. Only the
public key ever reaches the server.

1. On your own machine (OpenSSL 3; macOS needs `brew install openssl@3`), in a
   directory outside any repository:

   ```bash
   openssl genpkey -algorithm Ed25519 -out mcp-registry-key.pem
   chmod 600 mcp-registry-key.pem
   openssl pkey -in mcp-registry-key.pem -pubout -outform DER | tail -c 32 | base64
   ```

   Keep `mcp-registry-key.pem` with the other production secrets (a password
   manager), never in git or on the server.
2. Put the printed base64 public key in `.env.prod` as
   `MCP_REGISTRY_PUBLIC_KEY=...` and deploy (`SKIP_PULL=1 ./scripts/deploy.sh`).
   Check it as the registry will, from outside your network:

   ```bash
   curl -sS -o - -w '\n%{http_code}\n' -H 'Accept: text/plain' -A 'mcp-registry/1.0' \
     https://makhzan.merope.dev/.well-known/mcp-registry-auth
   # v=MCPv1; k=ed25519; p=<your public key>
   # 200
   ```

   A Cloudflare bot or WAF rule that challenges non-browser clients on that path
   makes the login fail with `token exchange failed with status 401`.
3. Install `mcp-publisher`
   ([quickstart](https://modelcontextprotocol.io/registry/quickstart)), then
   log in and publish from `apps/api/app/mcp/` (where `server.json` is):

   ```bash
   cd apps/api/app/mcp
   PRIVATE_KEY="$(openssl pkey -in /path/to/mcp-registry-key.pem -noout -text \
     | grep -A3 'priv:' | tail -n +2 | tr -d ' :\n')"
   mcp-publisher login http --domain makhzan.merope.dev --private-key "${PRIVATE_KEY}"
   mcp-publisher publish
   ```

   Publish only once `MCP_ENABLED=true` in production: a registry entry must be
   publicly reachable. To rotate the key, repeat 1-3 with a new one.

## Claude's and ChatGPT's directories (owner)

The listing copy and each submission's status: `docs/mcp-listings.md`.

Neither reads the MCP Registry; each is its own submission, reviewed by hand or
by scan. Both accept a server with no authentication for public data. As of
8 December 2026:

- **Claude** (Connectors Directory), **listed 8 December 2026** at
  https://claude.ai/plugins/id/plugin_01CioEN7zXYEMXzWPz4xAd68?via=directory.
  Submitted at `https://claude.ai/directory/manage` →
  Submit new → MCP connector, from a paid plan (an Owner on Team/Enterprise).
  Needs: a title and `readOnlyHint` on every tool (we have both), a
  documentation URL (`/for-ai-assistants`), the privacy policy
  (`/privacy#agents`), a support contact, an icon, 1–5 categories, and the data
  handling answer "our own service". Listed as Community after automated
  checks; Anthropic may escalate to Verified review. Docs:
  `https://claude.com/docs/directory/publish`.
- **ChatGPT** (plugins), **published 10 December 2026** at
  https://chatgpt.com/plugins/plugin_asdk_app_6b181dc163048191a1a5fb675cca8587.
  Submitted at `https://platform.openai.com/plugins`, by an
  organization owner after individual or business verification. Needs:
  domain verification at `/.well-known/openai-apps-challenge`, served by the mcp
  service from `OPENAI_APPS_CHALLENGE` in `.env.prod` (plain text, the bare
  token; 404 while unset, and answered even while `MCP_ENABLED` is off),
  `readOnlyHint`,
  `destructiveHint` and `openWorldHint` set explicitly (we do), website,
  support, privacy and terms URLs, a square logo, 5 positive and 3 negative test
  prompts, a video walkthrough, and the countries it is offered in. No widget
  is required. Docs: `https://developers.openai.com/plugins/deploy/submission`.

  The submission is a ZIP: `apps/api/app/mcp/chatgpt-plugin/` (`plugin.json`
  with the listing, test cases and review fields; `mcp.json`, the server with
  `auth.type: "none"`; `assets/logo.png`). Build it with the demo video's URL:
  `./scripts/chatgpt-plugin.sh <https URL>` writes
  `dist/makhzan-chatgpt-plugin.zip`. Keep `version` with `server.VERSION`.
