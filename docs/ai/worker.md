# AI matching: the worker

The worker scores product pairs for the broker. One worker is one process serving the one model
key its configuration names (the broker takes one model per session, so two models are two
workers: `home-h2o` and `home-pplx`). It talks only to the broker, with its own bearer token, over
Tailscale; leases jobs; scores the requests the broker renders, one per call, in order; and posts
the scores back. Each worker's TOML decides what it runs, on what hardware and when (owner,
2026-11-17).

**Where it runs today.** In production since 2026-11-19. Both judges are served by llama.cpp,
build b12767 (since 2026-11-27): H2O-Lightning-4B Q4_K_M first (D25), pplx-decider-flash-v1.3
Q4_K_S second. On the home server they run on the CPU since 2026-11-29, a stopgap until the AMD
card has a proper power supply (`gpu-power-cap.md`); the desktop's 3060 runs burst workers when
the owner wants a backlog drained. The stack's runbook is `ml/deploy/home-server/README.md`.

Code: `ml/makhzan_ml/worker/`. Tests: `ml/tests/` (`make test-worker`).

| Module | What it does |
|---|---|
| `config.py` | the TOML file: parsing, validation, windows |
| `broker.py` | the HTTP client: bearer token, typed errors, retry with backoff |
| `judges.py` | loading and scoring: the llama.cpp backend (production) and the torch loaders (rollback); pin checks, truncation, the card checks |
| `pins.py` | what each model key is pinned to (a copy of `makhzan_schemas.ai.policy.MODELS`, held equal by a test) |
| `run.py` | one session, from hello to the last release; the voltage guard |
| `supervisor.py` | with `outside_window = "wait"`: sleeps until each window and runs that window's session in a child process |
| `proxy.py` | the broker proxy: a TCP forwarder to one fixed address, the compose stack's only way out |
| `smoke.py` | the image check CI runs before publishing (no weights, no network) |
| `fake_broker.py` | an in-process broker that follows the contract, for the tests and the parity check |
| `parity.py` | the worker's scores, end to end, against stored validated scores |

## The llama.cpp backend (production)

The model runs in llama.cpp's own server (a "sidecar": the home server's router, or a plain
server on the desktop); the worker holds no weights and imports no torch, so production runs the
slim `worker-llamacpp` image.

- **The judge is data** (`pins.ALTERNATIVES[(key, "llamacpp")]`, chosen by `pins.ACTIVE_BACKEND`):
  the GGUF's repo, revision, file and sha256, its decision type and stored temperature, the router
  name, the dtype and the request timeouts. Model versions:
  - `h2o-lightning-4b-Q4_K_M@5ec969c6edba+llama.cpp-b12767-87d189d403fd+T1.0`
  - `pplx-decider-flash-v1.3-Q4_K_S@819a9ad0f8f4+llama.cpp-b12767-87d189d403fd+T1.3303`

  The backend is not part of the judge (D26, owner, 2026-11-28): any official image of build
  b12767 (Vulkan, CUDA, CPU) serves the same judge. The digest prefix in the strings is a
  historical label. Each score records what served it in `extra.serving` (backend, build, and the
  configured `llamacpp_image`).
- **Scoring.** The worker posts the approved payload to `POST /v1/systemone`, one request per
  call, in the order the broker sent them, and reads `answers.same.noul`. A job of a deciding
  stage carries `stop_below` (`broker-api.md` §3.2): after an order scored below it, the worker
  scores no more of that job and posts what it has as finished; the broker counts the job done
  and the pair refused. A recording stage's job (the audit) is always scored in full.
  - **H2O** bakes in a temperature of 0.8, which the worker undoes (`judges.uncalibrate`), so the
    score is raw P(yes), the scale of the policy's 0.578 (and of Kev's 0.8, whose GGUF baked in
    2.406).
  - **pplx** is taken as served (`judges.rescale` is the identity): its own temperature, 1.3303,
    is the scale of every validated pplx score and of the policy's 0.95.
- **Text is sent in Unicode NFC** (`judges.nfc`): the models' own tokenizers normalise to NFC and
  llama.cpp's does not (10 of the 1,800 Phase E requests tokenised differently without it). Only
  what is sent changes; the broker's request hashes are of the payload as rendered.
- **The answer is checked.** A missing or malformed `answers.same.noul`, or a value that is not a
  real number in [0, 1] (NaN, infinite, a bool, a string), is an error on that job, never a score.
- **Timeouts per request:** 60 s on a GPU sidecar; on a CPU one 120 s for H2O (and Kev) and 225 s
  for pplx (its longest known request, 3,574 tokens, took 192 s unconstrained and 192.7 s in the
  stack on the home server's i7-3770, 2026-11-29).
- **Before anything is scored** (a mismatch is a load error, exit 2): the worker's own read-only
  copy of the GGUF (name, sha256, decision type and temperature, read with the standard library);
  the sidecar's `/health`; on a router, `GET /models` listing the model with the pinned file in
  its preset, then `POST /models/load` (retried while the router answers HTTP 500 "model limit
  reached") and a wait until it is loaded (all within 180 s; a load whose child exits fails at
  once), then `/props?model=<name>` for the build; on a single-model server, `/props`, its file
  and build. The worker cannot see the server's file directly: compose mounts the same host file
  into both.
- **No request pays the load:** the model is loaded on the first lease that brings jobs, before
  scoring, and the load's hashing and waiting check the stop between steps.

### Requests too long for the context (owner, 2026-11-27)

A request longer than the server's batch or context (pplx: 4,096 tokens; about 1 pair in 3,000 of
the backlog) is **cut to fit, not failed**: the owner judges the tail of a very long description
irrelevant. It is the worker's llama.cpp path for every judge; the broker's renderer is untouched,
so request hashes and prompt versions do not change.

- **Detected** from llama.cpp b12767's refusal (`judges.too_long`): HTTP 500 "input (N tokens) is
  too large to process…" or HTTP 400 "request (N tokens) exceeds the available context size (L
  tokens)…", with or without counts. Any other error fails the job as before.
- **What is cut:** only each listing's own description, words from the end, the longest first,
  levelled down so both end at the same length, each ending in the renderer's marker `[…]`. The
  description is found by the renderer's structure (`prompt.block`: each block's fixed last line),
  never by searching for "Description:", since a title or spec value may hold a newline. A state
  not in that shape is not cut and the job fails ("not in the expected shape; nothing cut").
  Titles, category, brand, part number, pack size, specifications, the rules and the question are
  never touched.
- **How much** (`judges.words_to_cut`): the excess plus a 64-token margin, turned into words at
  the refused state's own tokens per word; a later cut uses what the last one actually saved. A
  bare HTTP 400 without counts cuts 15% of the longest description. Equal descriptions are cut in
  the order of their text, so a pair's two orders cut the same listing. Up to 8 retries; then the
  job fails ("too long even with its descriptions cut"). A stop between retries gives the job back
  unscored.
- **Recorded** in the score's `extra`: `{"truncated": {"words_cut": {...}, "tokens_before": N,
  "tokens": M, "limit": L, "attempts": k}}`, where `limit` is the size it was cut to fit (null
  after only bare 400s). The score is of the cut request under the same model version and request
  hash; a re-score on a server with a larger context would see more text, which is accepted.
- Checked for real on 2026-11-27 (pplx Q4_K_S, the pinned image, desktop CPU): 6,000 words landed
  at 4,030 tokens after 2 retries, 3,000 words at 4,074 after 1.

### Swapping a llama.cpp judge (data, not code)

Replacing a judge with a GGUF that carries `qwen35.decision.*` metadata and runs on the pinned
build needs no code:

1. **The worker's pin** (`pins.py`): an `ALTERNATIVES[(key, "llamacpp")]` entry and its key in
   `ACTIVE_BACKEND`. The loader, `--check`, the timeouts, the request's model name, the smoke,
   parity and the fake broker all read it.
2. **The policy** (`makhzan_schemas/ai/policy.py`): the `MODELS` entry (equal to the pin; a test
   holds them equal), a new policy made `ACTIVE`, and the group-check floor in `JUDGE_FLOORS`.
3. **The pipelines** (`makhzan_schemas/ai/pipelines.py`): the stage's name, model and threshold
   key. A stage that leaves is handled (the sweep re-offers its queued jobs; decisions carrying its
   score are re-scored).
4. **The deployment:** a `models.ini` section, the worker TOML (`model`, `expect_version`, `dtype`,
   `gguf_path`), the compose service and the router's mount, and the CI smoke's model list.

Still model-specific in code: the torch loaders (each model's own Python; the rollback), the
prompt layouts (`prompt.VARIANTS`: a function's source is part of its prompt version, so a new
prompt is an owner-reviewed prompt change, not a swap) and the GGUF metadata keys of this
architecture family.

### The torch backend (rollback only)

`backend = "torch"` loads the model's own code in-process from the torch images (`ml/kev`,
`ml/pplx`): Kev through `kev.serve.Server.answer`, pplx through the shim's `serve.build()` and
`Decider.logits` divided by its temperature. It loads offline, checks the snapshot revision, the
temperature and the prefix cache, and on CPU that no weight file stays mapped (`mmap = false`).
The broker refuses the torch versions while the policy names the llama.cpp ones; the rollback is
in the home-server README.

## Lifecycle

1. **Window.** Outside every window, `outside_window = "exit"` (the default) exits 0;
   `"wait"` stays up and waits ("Waiting for the window"), which is how the home server runs.
2. **Pre-flight.** The model key must be loadable in this image. If the container's memory
   limit (cgroup v2 `memory.max`) is below `memory_gib`, the worker refuses to start. It then
   lowers its own priority by `nice`.
3. **`POST /hello`** sends the worker's name, its one model key with its model version and
   weights revision, the image, device, dtype, threads and its configuration. The broker answers
   `ok` and the `stages` that use the key (pipeline, stage and prompt version). `ok: false`
   (version drift) leases nothing and exits 3.
4. **Lease, load, score, submit:**
   - `POST /lease` carries a fresh `lease_request_id`; retries of that call send the same id, so
     a lease whose answer was lost comes back as the same lease. It asks for up to `max_jobs` and
     sends no time (owner, 2026-11-17).
   - Each job's `prompt_version` is compared with hello's; a mismatch is logged, not refused.
   - The model is loaded on the first lease that brings jobs, never on an empty night.
   - Before scoring a request, the worker recomputes `request_sha256` over its payload; a
     mismatch is never scored (the job goes back as an error).
   - A request that fails goes back as an error, costing the job one attempt; a job that fails on
     every lease reaches `max_attempts` and is dead. A model that fails on 3 different jobs in a
     row is broken: the worker stops, and the jobs it never started go back free.
   - `POST /results` once per job. As each job starts, a heartbeat names it in
     `progress.job_id`, so a crash charges an attempt to that job alone.
   - While a lease is held a thread sends `POST /heartbeat` every `heartbeat_s` (lease ids, the
     jobs still held, resident memory, the request in progress). A `409 lease_lost` names the jobs
     that moved on; the worker drops them after its current request without posting them.
5. **Graceful stop** at the window's end, on SIGTERM or SIGINT: no new request starts, the one in
   flight finishes (a forward pass cannot be interrupted), finished orders are submitted, the rest
   goes back with `POST /release` reason `graceful` (no attempt counted), and the model is
   unloaded. A timer enforces the window's end, also between retries.
6. **Empty queue.** `on_empty = "exit"` ends the session; `"wait"` polls every `poll_s` until
   the window ends.
7. **Session end, exactly once.** The broker ends a session at an empty lease or a graceful
   release; otherwise the worker sends `POST /release {"session"}`. Nothing is sent to a broker
   that is unreachable or refused the token, and a stop before hello opens no session.

### Waiting for the window

With `outside_window = "wait"` the process becomes a supervisor (`supervisor.py`) that loads no
model: it logs `sleeping until 06:00 (Africa/Cairo)`, wakes when the window opens (`window open`),
forks a child that runs one ordinary session, and when the child exits (with every byte of the
model's memory) logs `window closed; model unloaded`. SIGTERM while asleep exits 0 at once; during
a window it is forwarded to the child, which stops gracefully.

- `on_empty = "exit"`: an empty queue ends that window's session early; the supervisor sleeps
  until the next window. `"wait"`: the child polls until the window's end.
- **One model at a time, enforced.** A session takes no new lease and starts no load in its
  window's last `no_new_lease_s` (300 s on CPU). A session still running 4.5 minutes
  (`KILL_AFTER_S`, 270 s) after its window's end is SIGKILLed (`KILLING the session`), under the
  5-minute gap before the next window; its lease then expires at the broker.
- A failed session is logged and the supervisor sleeps until the next window, so a compose
  `restart: unless-stopped` never turns it into a loop. Only an unreachable broker (exit 4) is
  retried inside the window, every `poll_s`. With `windows = "always"` a session that ended is
  started again after `poll_s`.
- Signals: the handlers only record the signal (a wakeup pipe ends any sleep); SIGTERM and SIGINT
  are blocked across the fork, so a signal around the fork is never lost.

**Retries.** A network failure, a 5xx or a 429 is retried with exponential backoff (1 s doubling
to 60 s, never shorter than a `Retry-After`) for up to `retry_max_s`. A 4xx is not retried.
Redirects are refused, so the token goes nowhere else; proxy settings in the environment are
ignored.

**A stop sets one deadline.** No retry starts more than 60 s after the stop (`STOP_GRACE_S`), each
attempt then times out after 10 s (`STOP_TIMEOUT_S`). After SIGTERM the worker exits within the
longer of what is in flight or 60 s, plus one 10 s attempt for each call still due (results, the
lease release, the session release) and 10 s to join the heartbeat thread:

| In flight at the stop | Bound |
|---|---|
| a llama.cpp request on a GPU (timeout 60 s) | about 100 s |
| a llama.cpp request on a CPU: H2O (120 s), pplx (225 s) | about 160 s, about 265 s |
| a llama.cpp load (hashing, waiting for the sidecar) | checks the stop between steps: about 2 s, then the release |
| torch on the home server's CPU: a request (up to 104 s), a load (about 150 s) | about 144 s, about 170 s |

So the pplx service has `stop_grace_period: 300s` and the other workers 240 s. Every bound stays
under the supervisor's 270 s window-end kill; a test checks every llama.cpp timeout plus 40 s
against it.

**Never drop a result silently.** A score that is known not to have arrived (broker unreachable
past the retry budget or the stop deadline, a refusal, an error while posting) is logged at ERROR
as `UNDELIVERED` with its job, order, request hash and score, never the payload; the session then
exits 6 if it would otherwise have exited 0. Payloads are never logged or written to disk.

### Exit codes

With `outside_window = "wait"` these are each session's codes, logged by the supervisor; the
process itself exits only on a signal or for a configuration it cannot read (2).

| Code | Meaning |
|---|---|
| 0 | the window ended, the queue was empty (`on_empty = "exit"`), or started outside its window |
| 1 | the model failed on 3 different jobs in a row, or an unexpected error |
| 2 | configuration error, memory limit below `memory_gib`, a model that will not load as pinned, or (with the voltage guard on) no readable card voltage; its lease goes back with no attempt charged |
| 3 | version drift: the broker runs another model version (at hello, or 409 at lease) |
| 4 | the broker could not be reached for `retry_max_s` |
| 5 | 401 or 403: the token is wrong or revoked, or the worker is not registered for the model key |
| 6 | the session ended, but the broker refused some scores; they are logged |

## Configuration reference

One TOML file, by default `/etc/makhzan-ai/worker.toml` in the container. Unknown sections and
keys are errors. `python -m makhzan_ml.worker --config FILE --check` validates a file, checks that
this image can load the model key, and exits.

### `[worker]`

| Key | Default | Meaning |
|---|---|---|
| `name` | required | the worker's name, as registered (`ai_workers.name`) |
| `broker_url` | required | `http://<tailscale-ip>:<port>/ai/v1`, or the compose stack's proxy `http://broker-proxy:8100/ai/v1` (with `broker_via_proxy`). Plain `http://` only to a Tailscale (100.64.0.0/10, fd7a:115c:a1e0::/48) or loopback address, never a name, unless `broker_via_proxy`; anything else must be `https://` |
| `broker_via_proxy` | `false` | also accept plain `http://` to the broker proxy's name, exactly. Safe only inside the compose stack's internal network |
| `broker_proxy_hosts` | `["broker-proxy"]` | with `broker_via_proxy`: the exact names allowed (compose service names, no dots, nothing that reads as an address) |
| `token_file` / `token` | exactly one | the bearer token, preferably as a file |
| `ca_file` | system CAs | for an `https://` broker only: a CA bundle to trust instead |
| `model` | required | the one model key served, from `policy.MODELS`: `"h2o"` or `"pplx"` (`"kev"` for its rollback). A key the image cannot load is refused |

### `[model.<key>]` (optional)

| Key | Meaning |
|---|---|
| `expect_version` | the model version this file was written for; refused if the image serves another (the image or the file is stale) |

### `[compute]`

| Key | Default | Meaning |
|---|---|---|
| `backend` | `"torch"` | `"llamacpp"` (production) or `"torch"` (rollback) |
| `device` | `"cpu"` | `"cpu"` or `"gpu"`. Recorded with each score; GPU and CPU are the same model version (P8) |
| `dtype` | per backend | llama.cpp: the pinned GGUF's, `"q4_k_m"` (H2O, Kev) or `"q4_k_s"` (pplx). Torch: `fp32` on CPU, `bf16` on GPU |
| `threads` | the container's CPU quota | torch's thread cap. On llama.cpp the sidecar does the compute, so the `threads` a score records is the worker container's quota, not the router's |
| `nice` | 10 on CPU, 0 on GPU | how much the worker lowers its own priority (0 to 19) |
| `memory_gib` | unset | expected peak resident memory (torch); refused under a smaller container limit |
| `mmap`, `weights_cache` | torch only | `mmap = false` reads weights with pread(2) and fails if any stays mapped; `weights_cache` is the Hugging Face home, read-only, always offline |
| `llamacpp_url` | none | llama.cpp only, required: the sidecar's base URL, plain `http://` to a compose service name or a loopback address; no path except llama-swap's per-model passthrough, `/upstream/<model>` (D32) |
| `gguf_path` | none | llama.cpp only, required: the GGUF the sidecar serves, mounted read-only into the worker too, which checks it against the pin |
| `llamacpp_image` | none | llama.cpp only, informational: the image the sidecar runs, by digest, recorded with every score (D26). Unset, the worker warns once and records null |
| `require_clock_limit` | `true` on a GPU | llama.cpp only: refuse to load unless every AMD card's core is capped ("The AMD card's guards"), re-checked at every load. `false` for a GPU that is not that card (the desktop's NVIDIA) |
| `max_vddgfx_mv` | `1050` with `require_clock_limit`, else `0` (off) | llama.cpp only: score only while the AMD card's core voltage is at most this, checked before every lease and every request |
| `vddgfx_clear_s` | `60` | with `max_vddgfx_mv`: after a reading above it, the card counts as busy until it has read low this long on end (0 to 3600) |

### `[schedule]`

| Key | Default | Meaning |
|---|---|---|
| `windows` | `"always"` | `"always"`, or one or more `"HH:MM-HH:MM"` in local time; a window may cross midnight; touching windows run on as one |
| `timezone` | required with windows | an IANA zone such as `"Africa/Cairo"` (a container's local time is UTC otherwise) |
| `on_empty` | `"exit"` | `"exit"` or `"wait"` |
| `no_new_lease_s` | 300 on CPU, 0 on GPU | no new lease and no model load this close to a window's end; must be shorter than every window |
| `outside_window` | `"exit"` | `"exit"`: exit 0 outside every window. `"wait"`: stay up and run each window's session in a child |
| `poll_s` | 600 | with `"wait"`, how often to ask for work again; at least 5 |

### `[leases]`

| Key | Default | Meaning |
|---|---|---|
| `max_jobs` | 2 | jobs per lease (a job is one pair, up to two requests); never batched inference |
| `lease_s` | 900 | the lease length reported at hello, 60 to 7200 |
| `heartbeat_s` | 60 | at least 5, at most half of `lease_s`; a shorter interval from hello wins |
| `retry_max_s` | `lease_s` | how long to retry a call through network failures |

## Example configurations

The worker's tests parse every block below, and compare the two `home-` ones with the compose
stack's files. Hosts and tokens are placeholders.

The home server's first judge, as `ml/deploy/home-server/home-h2o.toml` has it (on the CPU since
2026-11-29; the card's settings are in the home-server README, "Back to the card"):

```toml
# home-h2o.toml
[worker]
name = "home-h2o"
broker_url = "http://broker-proxy:8100/ai/v1"
broker_via_proxy = true
token_file = "/run/secrets/makhzan-ai-token"
model = "h2o"

[model.h2o]
expect_version = "h2o-lightning-4b-Q4_K_M@5ec969c6edba+llama.cpp-b12767-87d189d403fd+T1.0"

[compute]
backend = "llamacpp"
device = "cpu"  # on the CPU since 2026-11-29, until the card has a proper supply
dtype = "q4_k_m"
llamacpp_url = "http://llamacpp:8080"
gguf_path = "/models/h2o-lightning-4b-Q4_K_M.gguf"
nice = 10

[schedule]
windows = ["06:00-10:00"]
timezone = "Africa/Cairo"
outside_window = "wait"
on_empty = "exit"

[leases]
max_jobs = 2
lease_s = 900
heartbeat_s = 60
```

The home server's second judge; its window follows H2O's and its first lease asks the same router
for `pplx`, which unloads H2O's model first:

```toml
# home-pplx.toml
[worker]
name = "home-pplx"
broker_url = "http://broker-proxy:8100/ai/v1"
broker_via_proxy = true
token_file = "/run/secrets/makhzan-ai-token"
model = "pplx"

[model.pplx]
expect_version = "pplx-decider-flash-v1.3-Q4_K_S@819a9ad0f8f4+llama.cpp-b12767-87d189d403fd+T1.3303"

[compute]
backend = "llamacpp"
device = "cpu"  # on the CPU since 2026-11-29, until the card has a proper supply
dtype = "q4_k_s"
llamacpp_url = "http://llamacpp:8080"
gguf_path = "/models/pplx-flash-v1.3-Q4_K_S.gguf"
nice = 10

[schedule]
windows = ["10:05-12:00"]
timezone = "Africa/Cairo"
outside_window = "wait"
on_empty = "exit"

[leases]
max_jobs = 2
lease_s = 900
heartbeat_s = 60
```

The desktop's GPU burst workers ("Running on the desktop"), which run until their queue is empty:

```toml
# desk-h2o.toml
[worker]
name = "desk-h2o"
broker_url = "http://<tailscale-ip>:<port>/ai/v1"
token_file = "/run/secrets/makhzan-ai-token"
model = "h2o"

[model.h2o]
expect_version = "h2o-lightning-4b-Q4_K_M@5ec969c6edba+llama.cpp-b12767-87d189d403fd+T1.0"

[compute]
backend = "llamacpp"
device = "gpu"
dtype = "q4_k_m"
llamacpp_url = "http://127.0.0.1:8130"
gguf_path = "/models/h2o-lightning-4b-Q4_K_M.gguf"
llamacpp_image = "ghcr.io/ggml-org/llama.cpp@sha256:87d189d403fda2a612a23c9dcd35c482967f48586e93d812a01e7a1f5e3a1486"
# The desktop's NVIDIA card is not the home server's clock-limited AMD card.
require_clock_limit = false

[schedule]
windows = "always"
on_empty = "exit"

[leases]
max_jobs = 32
lease_s = 600
heartbeat_s = 60
```

```toml
# desk-pplx.toml
[worker]
name = "desk-pplx"
broker_url = "http://<tailscale-ip>:<port>/ai/v1"
token_file = "/run/secrets/makhzan-ai-token"
model = "pplx"

[model.pplx]
expect_version = "pplx-decider-flash-v1.3-Q4_K_S@819a9ad0f8f4+llama.cpp-b12767-87d189d403fd+T1.3303"

[compute]
backend = "llamacpp"
device = "gpu"
dtype = "q4_k_s"
llamacpp_url = "http://127.0.0.1:8131"
gguf_path = "/models/pplx-flash-v1.3-Q4_K_S.gguf"
llamacpp_image = "ghcr.io/ggml-org/llama.cpp@sha256:87d189d403fda2a612a23c9dcd35c482967f48586e93d812a01e7a1f5e3a1486"
# The desktop's NVIDIA card is not the home server's clock-limited AMD card.
require_clock_limit = false

[schedule]
windows = "always"
on_empty = "exit"

[leases]
max_jobs = 32
lease_s = 600
heartbeat_s = 60
```

## Running on the home server

The home server runs both workers, the llama.cpp router and the broker proxy as one compose stack
(`ml/deploy/home-server/`; setup, card settings and rollbacks are in its README). It is containers
only (owner's rule); the host's one exception, for the card, is its core cap.

| Time (Africa/Cairo) | Worker | The router |
|---|---|---|
| 06:00–10:00 | home-h2o scores | loads `h2o` when home-h2o's session asks |
| 10:05–12:00 | home-pplx scores | loads `pplx`, unloading `h2o` |
| otherwise | waiting | the last model sleeps after 10 idle minutes |

- **The router** (`llamacpp`, from `models.ini`): `--models-max 1`, models loaded on demand by
  each worker's session, `--sleep-idle-seconds 600` (a sleeping model wakes on its first request
  in about 6 s). On the CPU since 2026-11-29: `-dev none` (no GPU at all, so the Vulkan build
  cannot fall back to Mesa's software renderer), `n-gpu-layers = 0`, `threads = 4`, 4 CPUs and
  8 GB. On `broker-only` only, no published port, non-root, read-only, no capabilities.
- **Never point anything else at the router during a window:** a parity run or a request for the
  other model evicts the window's model and the two swap back and forth. Run parity on the
  desktop.
- **The workers**, per service: `cpus: 6`, `cpu_shares: 256` (anything else on the machine wins
  contention), `nice = 10`, `mem_limit: 20g` without swap, read-only with a tmpfs `/tmp`,
  `cap_drop: [ALL]`, `no-new-privileges`, `pids_limit: 256`, `init: true`, `stop_grace_period`
  240 s (300 s for pplx). `TZ=Africa/Cairo` sets only the log's timestamps; the windows use the
  TOML's `timezone`. The 5-minute gap between the windows covers the first judge's graceful stop
  (`ml/tests/test_worker_deploy.py` holds it).
- **Egress to the broker only:** the workers are on an `internal: true` network whose one way out
  is `broker-proxy`, our standard-library TCP forwarder to the broker's Tailscale address. It
  reads no request, so nothing a worker sends can name another destination. The network sets
  `com.docker.network.bridge.inhibit_ipv4` (Docker Engine 26+) so the host has no address on it;
  the README has the check.
- **Updates:** `docker compose pull && docker compose up -d`. A build whose pins changed is
  refused by `expect_version` until the TOMLs follow; to roll back, set `H2O_IMAGE` /
  `PPLX_IMAGE` to an older `sha-<commit>` tag.

### The AMD card's guards (for the card setup)

Kept for when the judges go back to the card ("Back to the card" in the README;
`gpu-power-cap.md` for why).

- **The core cap.** The host runs the card in automatic mode with OverDrive rewriting core states
  3–7 to 753 MHz / 824 mV (fallback: manual mode, core levels 0–2). The router's entrypoint
  (`llamacpp-guard.sh`) refuses to start, and each worker refuses to load (`require_clock_limit`,
  `judges.check_clock_limit`), unless every AMD card reads `auto` with every `OD_SCLK` state at
  most 753 MHz and 824 mV, or reads `manual`. Both parsers refuse exactly the same tables
  (strict `N: …MHz …mV` lines, no indentation, no CR); a missing, unreadable or uncapped table
  refuses.
- **The voltage** (`max_vddgfx_mv`, 1,050 mV). The cap cannot hold the card's video engine: a
  full-speed decode by another app (Jellyfin's trickplay, a Plex or Pitlane transcode) lifts the
  core voltage to 1,150 mV, and full compute at that voltage reset the server on 2026-11-28.
  Our own compute reads at most 950 mV (the memory's 1,650 MHz state shares the rail), with single
  0.2 s spikes up to 1,018 mV. So each worker reads the amdgpu hwmon's `in0_input` (the highest of
  every amdgpu card; a runtime-suspended card reads 0):
  - a reading above the limit is confirmed by a second one 0.5 s later (`run.CARD_CONFIRM_S`);
  - the card then counts as busy until it has read low for `vddgfx_clear_s` on end, so the gaps
    between a trickplay job's items do not end the wait;
  - busy before a lease: no lease, holding nothing, reading every 5 s until clear, a stop or the
    window's end; busy before a request: the finished order is posted and the job goes back
    gracefully;
  - a failed read is retried twice, 1 s apart; a non-amdgpu hwmon, or an amdgpu one without a
    readable voltage beside a readable card, is skipped; no readable card ends the session
    (exit 2).

  It cannot protect the request in flight when another app starts, and the router never checks;
  a proper power supply is the fix.

## Running on the desktop

The owner decides when a backlog runs (P10). Desktop workers connect to the broker over
Tailscale and drain the queue alongside the home server (leasing skips locked jobs, so two
workers never get the same job, P16).

Start the sidecars first, from any official llama.cpp image of build b12767; both models fit on
the 12 GB 3060 at once (about 3.6 and 4.2 GB):

```bash
# server-vulkan, build b12767 (pins.LLAMACPP_IMAGE)
IMAGE=ghcr.io/ggml-org/llama.cpp@sha256:87d189d403fda2a612a23c9dcd35c482967f48586e93d812a01e7a1f5e3a1486
docker run -d --name desk-h2o-llamacpp --gpus all -e NVIDIA_DRIVER_CAPABILITIES=all \
  -v <models dir>:/models:ro -p 127.0.0.1:8130:8080 "$IMAGE" \
  -m /models/h2o-lightning-4b-Q4_K_M.gguf -ngl 99 -dev Vulkan0 -np 1 -c 4096 -b 2048 -ub 2048 \
  --host 0.0.0.0 --port 8080
docker run -d --name desk-pplx-llamacpp --gpus all -e NVIDIA_DRIVER_CAPABILITIES=all \
  -v <models dir>:/models:ro -p 127.0.0.1:8131:8080 "$IMAGE" \
  -m /models/pplx-flash-v1.3-Q4_K_S.gguf -ngl 99 -dev Vulkan0 -np 1 -c 4096 -b 4096 -ub 4096 -fa on \
  --host 0.0.0.0 --port 8080
```

Then each worker (`desk-h2o.toml`, `desk-pplx.toml` above), as the 2026-11-28 runs started them:

```bash
NAME=desk-h2o GGUF=h2o-lightning-4b-Q4_K_M.gguf   # then NAME=desk-pplx GGUF=pplx-flash-v1.3-Q4_K_S.gguf
IMAGE=ghcr.io/ahmedsaed/makhzan/worker-llamacpp:latest
docker run -d --name "makhzan-ai-$NAME" --init --stop-timeout 120 --network host \
  --user "$(id -u):$(id -g)" --tmpfs /tmp -e HOME=/tmp \
  -e MAKHZAN_IMAGE="$(docker image inspect -f '{{index .RepoDigests 0}}' "$IMAGE")" \
  -v "<models dir>/$GGUF:/models/$GGUF:ro" \
  -v "<config dir>/$NAME.toml:/etc/makhzan-ai/worker.toml:ro" \
  -v "<config dir>/$NAME.token:/run/secrets/makhzan-ai-token:ro" \
  "$IMAGE" --config /etc/makhzan-ai/worker.toml
```

- `--network host` makes `127.0.0.1:8130` / `8131` the sidecars; the worker mounts the GGUF its
  sidecar serves and hashes it against the pin.
- `--stop-timeout 120`: Docker's default of 10 s would kill a worker mid-request, before it posts
  its finished orders and releases the rest. 120 s covers the GPU stop bound (about 100 s: the
  60 s of retries outlast any GPU request, then 3 × 10 s of last posts and the heartbeat join),
  so `docker stop` hands the leased jobs back gracefully, with no attempt counted.
- No restart policy: a burst runs while the desktop is on. The H2O worker exits when its queue is
  empty (`on_empty = "exit"`); pplx's queue is fed by H2O's, so its worker can use
  `on_empty = "wait"`. A second H2O worker (its own registration and token) on the same sidecar
  fills the gaps while the first posts results.

- **Measured on the 3060 (2026-11-28, `ml/out/desktop-speed`):** H2O Q4 at batch 2048 runs 3.1
  requests/s on Vulkan (two of five runs fell to 0.95, unexplained; scores identical) and 3.5 on
  `server-cuda`; pplx 2.7 against 3.0. Parallel slots (`-np 2`, `4`) gained nothing. Live, two H2O
  workers on one sidecar beside the pplx worker drained about 3,240 pairs an hour (one: about
  2,400; three: no gain).
- **Batch:** H2O is causal, so the batch changes speed, not scores (Kev at 2048 against 512
  differed by at most 0.03 raw, no decision moved); pplx is non-causal and needs 4096 everywhere.
- **CUDA is allowed under D26 but not adopted:** `server-cuda` of the same build
  (`…@sha256:d3160910fcaebaf9a6223a5cb7ca8305b5530af2c740884b0ec3789761580273`, `-dev CUDA0`) was
  11–14% faster with 3 borderline stage moves in 250 pairs, so the desktop runs Vulkan until the
  owner chooses.
- `-dev` makes a missing card a startup error rather than a silent CPU run.

For a backlog scored against a local copy (P4), run the broker on the desktop too and set
`broker_url = "http://127.0.0.1:<port>/ai/v1"`; the result goes to production with `./makhzan ai
import` (`broker-api.md`, §6.1).

## Images

No image holds model weights: they are mounted at run time.

- **`worker-llamacpp`** (production since 2026-11-27): `ml/worker-llamacpp.Dockerfile`, the
  worker alone on a pinned python-slim base, about 180 MB, no torch. It runs both home workers and
  the broker proxy.
- **`kev-worker-cpu`, `pplx-worker-cpu`** (rollback): each one chain from `ml/docker-bake.hcl`, the
  lean model image (`ml/kev`, `ml/pplx`) then the worker layer (`ml/worker.Dockerfile`, build
  context `ml/` with an allow-list `.dockerignore`) on exactly that build.
- **The GPU torch images** (`makhzan-ml/kev-worker-gpu`, `pplx-worker-gpu`, about 26 GB) are local
  builds on the desktop, kept for a rollback.

**CI** (`.github/workflows/ai-worker-images.yml`, steps in `ai-worker-image-build.yml`) builds all
three on every push to `main` that touches `ml/` (pull requests build and test without pushing).
One build loads the image on the runner and pushes it by digest, untagged; then
`python -m makhzan_ml.worker.smoke` runs in it (`--network none`, read-only, no capabilities: no
torch on the llama.cpp image, the loader refusing a non-GGUF, `--check`, a whole session against
the fake broker, the supervisor's fork, the proxy, the recorded commit) and a scan fails on any
file over 100 MB that is not a shared library. Only then are `sha-<commit>` and `latest` put on
that digest, so `latest` only ever points at a tested build. A failed run on `main` leaves an
untagged image in GHCR (accepted: the build contexts never hold weights). The images are public.

**Each image names itself at hello** as `ghcr.io/ahmedsaed/makhzan/<image>:sha-<commit>` (CI bakes
in `MAKHZAN_IMAGE_REVISION` and `MAKHZAN_IMAGE_REPO`; `MAKHZAN_IMAGE` overrides; a local build says
`makhzan-ml/<image>:local`), and the broker keeps it with the session. Locally:

```bash
docker buildx bake -f ml/docker-bake.hcl worker-llamacpp --load
docker run --rm --network none --entrypoint python makhzan-ml/worker-llamacpp:local \
  -m makhzan_ml.worker.smoke --backend llamacpp --model h2o
```

## Parity with the validated scores

`python -m makhzan_ml.worker.parity` runs real requests through `fake_broker` on 127.0.0.1 and a
real worker through the whole protocol (hello, lease, request-hash check, scoring, results,
release), and compares the scores with stored ones. It needs no network and its report holds no
catalogue text. With llama.cpp:

```bash
python -m makhzan_ml.worker.parity --model pplx --backend llamacpp --device gpu \
  --llamacpp-url http://127.0.0.1:8131 --gguf-path /models/pplx-flash-v1.3-Q4_K_S.gguf \
  --requests /req/pplx-K1-full.jsonl --stored ml/out/gguf-pplx/Q4_K_S.jsonl --stored-temperature 1
```

`--stored-temperature` is the temperature the stored scores were read at (1 for scores already on
the policy's scale, 0.8 for H2O's served scores, 2.406 for Kev's). Results: H2O on the 3060
(2026-11-27), 20 requests within 3.4e-9 of the stored label-test scores; Kev (2026-11-26), 40
within 0.016, one near-threshold move (E0251, 0.806 against 0.790, from a server with 4 slots and
an 8k context); pplx (2026-11-26, CPU sidecar), 6 requests within 0.019. The torch backend's
parity (2026-11-17) was bit-identical on the GPU and within the known fp32/bf16 difference on
CPU. Reports are under `ml/out/`.

## Tests

`make test-worker` runs `ml/tests/` in the ingestion environment, with no database and no model;
CI runs it with the ingestion suite. No test reads the machine's own `/sys` (a fake card is set
up for every test). The suites:

- **Configuration** (`test_worker_config.py`): defaults, every refusal, windows (midnight, touching
  windows, time zones), and every example in this document.
- **Lifecycle** (`test_worker_lifecycle.py`), against the fake broker with a fake judge and clock:
  sessions, empty queues, windows closing mid-job, signals, retries and `Retry-After`, heartbeats
  and lost leases, undelivered scores, version drift, tampered payloads, failing models, refused
  tokens, every session ending exactly once.
- **Waiting for the window** (`test_worker_supervisor.py`): models loaded only inside windows and
  freed by the child's exit, sleeps, empty queues, stops, retries, the 4.5-minute kill, signals
  around the fork.
- **llama.cpp** (`test_worker_llamacpp.py`): the loader's checks, router and single-model servers,
  uncalibration, NFC, answer validation, truncation (with the real renderer), the clock-cap guard
  and its shell twin, the compose stack and preset.
- **The card's voltage** (`test_worker_card_voltage.py`): the guard's waits, holds, confirmations,
  retries and refusals on a fake sysfs.
- **The broker proxy** (`test_worker_proxy.py`), **deployment** (`test_worker_deploy.py`: the
  compose stack, windows never overlapping) and **pins** (`test_worker_pins.py`: `pins` equals
  `policy.MODELS`, the request hash equals `prompt.request_sha256`).

## Not done

- **The home server's card is out of use** (since 2026-11-29): the judges run on its CPU until the
  card has a proper power supply and the swap test has said whether the card or the feed is at
  fault (`gpu-power-cap.md`). On the card, the voltage guard leaves the request in flight exposed.
- **A lease taken seconds before a window's end can still start a load**; nothing is scored (the
  window is checked again after the load) and the lease goes back gracefully, but the worker
  overstays by the load's length.
- **Nothing checks from the starting side that the previous window's model has unloaded**; the gap
  is enforced from the stopping side only (no lease or load in a window's last 5 minutes, a kill
  4.5 minutes after its end).
- **`inhibit_ipv4` depends on the Docker Engine**; the README has the check.
- **The compose stack's isolation was checked by hand** (2026-11-19), not in CI.
- **A failed CI run on `main` leaves an untagged image in GHCR.** The full fix is to push only
  after the checks, from a byte-identical copy (an OCI layout copied with `skopeo copy
  --preserve-digests`).
- **The torch images:** hash-pinned wheels are not done for the lean bases, the GPU images are
  local builds, and a Kev base built before `MAKHZAN_KEV_COMMIT` was recorded leaves Kev's commit
  unchecked (logged).
