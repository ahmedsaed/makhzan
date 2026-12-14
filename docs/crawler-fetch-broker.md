# Crawler fetch broker: sending a shop's requests from another site

Some shops must be read from somewhere other than the cloud server. A source
opts in with `egress = "site:<name>"`; its run stays entirely in production
and only the sending moves. The first site is `eg`, the home server in Egypt.

Code: `apps/ingestion/worker/relay.py` (the worker's transport),
`packages/schemas/makhzan_schemas/crawl_relay.py` (the Redis protocol, both
sides), `apps/api/app/broker/main.py` (`/crawl/v1`),
`packages/schemas/makhzan_schemas/fetchers.py` and `worker/fetchers.py`
(tokens), `apps/fetcher` (the fetcher, its image and its compose file).

## Why, and when a site is chosen (owner rulings)

- **Where a shop's content must be read from.** A new Odoo shop serves its
  euro pricelist to addresses outside Egypt (`43.68 €` from the cloud server where
  an Egyptian address sees `2,551.43 LE`). Read from Egypt, it shows pounds.
  (The Odoo adapter now reads the currency a card shows; any price not in EGP
  is stored unpriced and counted, so a shop read from the wrong place is
  visible, never wrong: `stats.foreign_prices`, CATALOG in `make status`.)
- **By the owner's ruling for a named shop, a shop whose network-wide filter
  refuses data-centre addresses in general** (owner, 2026-12-07). Two shops
  (named in the private configuration) move to site `eg`: their refusals
  were Cloudflare Bot Fight Mode refusing data-centre addresses generally,
  not a block aimed at makhzanbot. They stay on the honest `makhzanbot` identity, signed, so either
  shop can still block us specifically by any supported method (robots.txt,
  a rule on the token or the signature). If either does block makhzanbot
  specifically, it goes back to paused.
- **Never** to evade a block aimed at us, and **never** together with a change
  of identity. This amends the 2026-11-23 rule ("the shops that block us stay
  disabled", the address set never changed to get past a block) for the case
  above only; `worker/egress.py`, `docs/crawler-identity.md` and CLAUDE.md say
  the same.

## Architecture (owner, 2026-12-07: "architecture A")

Production stays the single brain: scheduling, cursors, the per-host pace
gate (`take_turn`), robots.txt, redirects, parsing, the database and every
stat. A fetcher only sends HTTP requests.

```
ingestion worker (cloud)            broker (cloud, Tailscale only)        fetcher (site eg)
  take_turn(host)                      |                                     |
  RelayTransport.handle  --RPUSH-->  Redis  <--BLPOP-- POST /crawl/v1/lease <-- long-poll
     (envelope, unsigned)              |   signs now (Web Bot Auth)  -------->  sends exactly it
  BLPOP result:<id>      <--RPUSH--  Redis  <------- POST /crawl/v1/result <--  status/headers/body
  -> httpx.Response                                                            + lease_to_send_ms
```

Every request a run makes goes through it: pages, retries, each redirect hop
(`worker.http._request` follows them itself, one turn each), robots.txt, the
details stage, archive confirmation and re-checks, a bespoke adapter. They
all build their client with `make_client` (or robots.txt's own, which takes
the same transport), and the run's egress is a context variable, so no adapter
knows. Requests are never batched or reordered: one request, one turn, one
lease.

## The protocol

### Redis keys (`makhzan_schemas.crawl_relay`)

| Key | What | Written by | TTL |
|---|---|---|---|
| `crawlrelay:queue:<site>` | list of request ids, oldest first | worker RPUSH; broker BLPOP | (ids only) |
| `crawlrelay:req:<id>` | the envelope: method, URL, headers in order, body (base64), timeout, `sign`, `keyid`, `signature_agent`, `lease_by` | worker | 310 s |
| `crawlrelay:lease:<id>` | `{fetcher, leased_at}`, set NX once | broker at lease | 310 s |
| `crawlrelay:result:<id>` | list holding the one answer | broker at result | 120 s |

Request and response bodies live only in Redis (the same Redis arq uses) and
expire. Nothing of them reaches Postgres. Postgres holds only the fetchers
(`crawl_fetchers`) and, per run, the counts in `stats.egress`.

### Broker endpoints (`/crawl/v1`, on the AI broker's service and port)

Bearer token per fetcher, stored only as its sha256 (like an AI worker's, in
its own table `crawl_fetchers`: name, site, token, last seen, last hello). A
fetcher's token is not an AI worker's, nor the reverse. Revoked tokens are
refused at once.

- `GET /crawl/v1/health`
- `POST /crawl/v1/hello` — the fetcher's versions (Python, OpenSSL, httpx,
  httpcore, h11, certifi), allow-list and image; kept as `last_hello` for
  status. Answers its name, site, and the bounds (`lease_wait_s` 25,
  `send_within_s` 20, `fetch_s` 90, `max_body` 16 MiB).
- `POST /crawl/v1/lease {wait_s ≤ 30}` — long-poll: the oldest request queued
  for the fetcher's site, signed now, or `{"request": null}` after `wait_s`.
  Each call updates `last_seen_at` (the long-poll is the heartbeat; there is
  no separate heartbeat endpoint).
- `POST /crawl/v1/result` — the answer for a request this fetcher holds:
  `kind` (below), `status`, `http_version`, `reason`, `headers`, `body`
  (base64, as received, still encoded), `error`, `lease_to_send_ms`,
  `elapsed_ms`, `fetcher_sent_at`. 409 `not_leased` for a request it does not
  hold or already answered. Its body limit is its own (about 22 MiB); every
  other POST keeps the AI broker's 256 KiB.

### Answer kinds

| Kind | Sent? | The worker raises / returns |
|---|---|---|
| `response` | yes | an `httpx.Response`: status, raw headers, the body as the shop sent it (the client decodes gzip itself), HTTP version |
| `connect_error` | no (the connection failed) | `httpx.ConnectError` |
| `connect_timeout` | no | `httpx.ConnectTimeout` |
| `timeout` | possibly | `httpx.ReadTimeout` |
| `error` | possibly | `RelayError` (an `httpx.TransportError`) |
| `too_large` | yes | `RelayError` |
| `expired` | **no** | `FetcherUnavailable`: the run stops |
| `refused` | **no** | `FetcherUnavailable`: the run stops |
| `sign_failed` | **no** | `FetcherUnavailable`: the run stops |

The worker's own existing handling then applies unchanged: a timeout slows the
host (`note_trouble`) and is not retried, a 429/503 binds `Retry-After`, a
2xx counts toward recovery.

## Decisions as built

### The broker signs

For a signed identity the worker sends the request unsigned, with `sign`, its
key id and its `Signature-Agent` value. At lease time the broker drops any
signature headers, appends `Signature-Agent`, and signs (`@authority`,
`signature-agent`; `created` = the lease time, `expires` +60 s, a fresh
nonce) with its own `MAKHZANBOT_SIGNING_KEY`, so the signature's minute
starts when the fetcher receives it, not when the request was queued, and the
key never leaves the cloud server. The fetcher sends the headers verbatim, and
must send within 20 s of receiving the lease or answer `expired` unsent.

A key id that differs from the worker's, or no key at the broker, is
`sign_failed`: never sent unsigned, never with another key. **The broker now
holds the crawler's signing key** (its compose environment gains
`MAKHZANBOT_SIGNING_KEY`), which it did not before; it is reached only over
Tailscale (`BROKER_BIND`).

### No fetcher, the run stops; never sent directly

The worker waits `CRAWL_RELAY_LEASE_SECONDS` (default 120) for a lease. If
none comes it withdraws the request (`LREM`, which succeeds only if no broker
popped it) and raises `FetcherUnavailable`, a `HostBackingOff`. The pipeline
stops the run exactly as when the host asks us to wait: cursors kept, no page
counted as sent, `stats.stopped` = `not sent: site eg: no fetcher took the
request within 120 s` (not "refused by its host": it was not the shop). The
request is never sent from the cloud server instead. The same applies to the
unsent kinds above, and to a redirect hop to another host: the site sent
nothing, so the run stops whichever host the request was for.

At cycle end, a confirmation that no fetcher sent is held like a pause
(`Confirmer._paused`): no attempt is counted, so an outage of our own machine
never brings archive candidates nearer to being archived unconfirmed. A run
with no fetcher costs about 240 s before it stops (the pace's robots.txt read
waits once, the page's own request once more).

### Never sent twice

- A queued id is popped at most once (BLPOP is atomic), and a popped request
  is never queued again.
- If the worker's wait for a lease expires and `LREM` finds nothing, a broker
  popped it: the worker waits up to `ANSWER_SECONDS` (120) more for that
  lease's answer and, if none comes (the fetcher died mid-request, the lease
  response was lost, the answer could not be posted), raises `RelayLost`, a
  read timeout. It may have reached the shop, so it stays in `stats.pacing`
  and is not retried.
- A request popped after its `lease_by` is answered `expired` and never handed
  out. The lease key is set NX; a result is taken once (`GETDEL` on the lease)
  and only from the fetcher holding it.
- The fetcher posts an answer up to 3 times and then drops it; it never sends
  a request again.

### Pacing: the time the fetcher sent it

The gate stays in production and per host; `take_turn` claims the slot before
the request is queued. `stats.pacing` is published as the gaps a shop saw, so
the worker records the fetcher's send time instead of the claim time:

1. The fetcher measures, on its own monotonic clock, the delay from receiving
   the lease response to sending (`lease_to_send_ms`, normally a few ms).
2. The broker adds it to the lease time on its own wall clock (`sent_at =
   leased_at + delay`). The broker runs on the cloud server, the same clock
   as the worker.
3. The worker maps it onto the gate's monotonic clock through the wall and
   monotonic times it read when it queued the request, clamped between then
   and now, moves the logged time (`RequestLog.move`), and raises
   `_LAST_SENT[host]` to it, so the next turn waits the pace from the real
   send.

The fetcher's own wall clock is never used for this (it is recorded as
`fetcher_sent_at`, for comparison only), so clock skew between the sites does
not matter. The estimate is early by the one-way latency of the lease
response over Tailscale, milliseconds, the same for every request. A request
that was never sent is taken out of the log (`RequestLog.retract`). The
published floor ("at least 15 seconds") then holds between send times as long
as one run's requests to a host are sequential, which they are (one run per
source, one page at a time). It does **not** hold, as built, for two sources
sharing a host at one site, nor for two fetchers of one site: the gate
measures from each request's claim while the earlier one may still be
unanswered, so two queued requests can leave back to back. No host is shared
today and each site has one fetcher; either needs the gate to wait on the
host's unanswered request first.

`Retry-After`, the slowdown and `RETRY_AFTER_CAP` are unchanged: they act on
the responses, wherever they were received.

### The fetcher

`apps/fetcher`, its own image (`ghcr.io/ahmedsaed/makhzan/crawl-fetcher`, built
and smoke-tested by `.github/workflows/fetcher-image.yml`, pushed and tagged
`latest` only on main after the smoke test). It holds no database, no crawl
configuration and no adapter code.

- **The worker's HTTP stack.** `requirements.txt` pins httpx 0.28.1, httpcore
  1.0.9, h11 0.16.0, anyio, certifi, idna to exactly
  `apps/ingestion/poetry.lock` (`tests/test_pins.py` fails when they drift),
  installed with `--no-deps`, on the same `python:3.12-slim` base as the
  ingestion image (also tested), so Python and OpenSSL match too. HTTP/1.1, no
  HTTP/2, like the worker. `make status` compares each fetcher's reported
  stack with the worker's and flags a difference. (Both images float on
  `python:3.12-slim`; built on different days they can differ by a patch
  release. FETCHERS shows it when they do.)
- **Exactly the request.** Method, URL, headers in their order, body; a fresh
  client per request (no cookie jar carried between requests, as the worker
  builds one), `follow_redirects=False`, `trust_env=False`, bound to
  `0.0.0.0` so it leaves over the site's IPv4 address.
- **Its own allow-list.** `FETCHER_ALLOW_HOSTS` on the machine; any other
  host, a non-http(s) URL or one with credentials is answered `refused`
  unsent, and that run stops. The broker handing it a URL is not enough.
- One request at a time; `asyncio.timeout(90 s)` around each fetch; a body
  over 16 MiB is `too_large`. SIGTERM lets the request in flight finish and
  its answer be posted.

## Visibility

- `stats.egress` on a relayed run: `{"mode": "site:eg", "site": "eg", "hosts":
  {host: {"relayed": n, "relay": {kind: n, "unleased": n, "lost": n}}}}`.
  Never in `stats.pacing`.
- `make status` / `./makhzan status`: **FETCHERS** — each fetcher's site,
  last seen (red after 5 minutes), and any difference in its HTTP stack; per
  site, its shops, the requests relayed in 7 days and how many were not
  answered by kind; a site with shops and no live fetcher says its runs stop.
  Relayed shops are left out of EGRESS. The dashboard's Crawl page has the
  same panel (`#fetchers`), and its overview lists a site with no fetcher as
  critical.
- `./makhzan fetcher list`.
- /how-we-crawl says that some shops are read from an address in Egypt, with
  no address: the home server's IPv4 carries other traffic, so like the cloud
  server's own IPv4 it is not published.

## Failure modes

| What | What happens |
|---|---|
| No fetcher running, or it cannot reach the broker | Requests wait 120 s unleased, are withdrawn; the run stops at its first request, cursors kept. FETCHERS shows the fetcher red and the site "no fetcher". |
| Fetcher dies mid-request | That request fails as a timeout (`RelayLost`) after up to 240 s; the next one is unleased and stops the run. |
| Home connection down or slow | Connect errors and timeouts come back as such: the host is slowed (`note_trouble`), pages fail and are retried next run as usual. |
| Shop answers 403/429/503 | An answer like any other (`kind: response`, with the shop's own status and headers): `Retry-After` binds, the run's own handling applies. Never re-routed. Neither the broker nor the fetcher ever makes up a status or a `Retry-After`. A relay failure is `FetcherUnavailable`, `RelayLost` or `RelayError`: never a hold, and never counted toward passing a page over (crawler-scheduling.md, "A page that keeps failing"). |
| Broker restarts | Long-polls drop; the fetcher retries with backoff. A request popped while its fetcher's poll was closing goes back to the head of the queue unsent (`relay.unlease`); one popped and lost in a broker crash fails as `RelayLost`. |
| Redis restarts | Queued envelopes are lost; their workers time out and withdraw (LREM finds nothing, so they wait for an answer that never comes: `RelayLost`). Nothing is sent twice. |
| Broker key differs from the worker's, or is missing | `sign_failed`, nothing sent, the run stops. Fix `.env.prod`. |
| Host not in the fetcher's allow-list | `refused`, nothing sent, the run stops. Add the host on the fetcher. |
| Worker timeout or deploy mid-wait | The run's task is cancelled; it withdraws its queued request first (`LREM`), so no fetcher sends it for a run that no longer logs it. One already leased is sent and its answer expires unread. |
| Fetcher revoked during a lease's long poll | The broker re-checks the token before handing the request out and puts it back unsent. |

## Adding a site or a fetcher

1. `./makhzan fetcher add <name> --site <site>` on the cloud server prints the
   token once. A site is lowercase letters, digits and dashes.
2. On the site's machine: the image, `apps/fetcher/deploy/compose.yml`, a
   `.env` from `.env.example` (broker URL over Tailscale, the shops' hosts,
   the token file), `docker compose up -d`. The machine must be on the tailnet
   and allowed to reach the broker's port.
3. Check FETCHERS in `./makhzan status`: the fetcher seen within the minute,
   no stack difference.
4. In `sources.toml` (private configuration): `egress = "site:<site>"` on the
   source, a commit, a deploy. The next run is relayed; watch FETCHERS and the
   run's `stats.egress`.

Several fetchers may serve one site: each leases the oldest request, so they
share the site's queue. The pace is still per host, in production.

## Deploying the first site (`eg`, the home server)

Cloud server (production):

1. Merge, then `./makhzan deploy`: migrates (`crawl_fetchers`), and the broker
   comes up with `MAKHZANBOT_SIGNING_KEY` from `.env.prod` (already there for
   the worker). `BROKER_BIND` is already the Tailscale address.
2. `./makhzan fetcher add luna-eg --site eg`; keep the token.

Home server:

3. `mkdir /mnt/disk3/makhzan-fetcher` (beside the AI stack's
   `/mnt/disk3/makhzan-ml`), copy `apps/fetcher/deploy/compose.yml` and
   `.env.example` there, `.env` filled in: `FETCHER_BROKER_URL=http://<cloud
   tailscale ip>:8100/crawl/v1`, `FETCHER_ALLOW_HOSTS` with the relayed shops'
   hosts (from sources.toml), the token in a file readable by `UID`
   (`chmod 600`).
4. `docker compose pull && docker compose up -d`; `docker compose logs -f
   fetcher` shows `fetcher luna-eg for site eg`.

Then:

5. `./makhzan status`: FETCHERS lists `luna-eg` seen just now.
6. In the private configuration, set `egress = "site:eg"` on the shops the
   owner moved (the euro-pricelist Odoo shop; the two Bot Fight Mode shops,
   resumed on makhzanbot, signed), commit, deploy. Try one with a `limit=` run first (the dashboard's
   Run, or `make ingest SOURCE=<id> LIMIT=10` on the server): it is relayed like
   any run.

## Not done

- **The probe of a relayed shop asks makhzanbot only, and no IPv6.** Since
  makhzan#115 `./makhzan probe` and the dashboard's Probe send a relayed
  source's robots.txt and page through its site's fetcher (`using_egress`
  around the whole row), so what they read and record (the robots cache, the
  host's trouble) is what its runs see. The browser column is not sent from a
  site (a site egress is makhzanbot only) and the IPv6 column says `via site
  eg`. So "is it the headers or is it us?" is answered for makhzanbot versus
  signed only; comparing against the browser identity from Egypt is not done.
- **No `listed`-style dry run for relaying.** A first relayed run is real; use
  a `limit=` run first.
- **Address check.** The fetcher does not verify that its requests leave from
  the expected public IPv4; a change of the home connection's address is not
  noticed by the crawl.
- The images pin `python:3.12-slim` by tag, not digest, as the ingestion image
  does; see "The worker's HTTP stack" above.
