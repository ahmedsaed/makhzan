# The home server's AI workers

One folder runs everything: `compose.yml`, a `.env`, the two worker configs (`home-h2o.toml`,
`home-pplx.toml`) and their token files, the llama.cpp router's preset (`models.ini`) and the two
GGUF files. It is containers only (owner's rule): no host timers, scripts or firewall rules. The
reference for the worker itself is `docs/ai/worker.md`.

## Current state: the judges run on the CPU (since 2026-11-29)

A stopgap until the AMD card has a proper power supply (owner). The card hung under H2O on the
morning of 2026-11-29 with its core cap applied, and the cause, the card or its power feed, is not
yet identified (`docs/ai/gpu-power-cap.md`). The router runs the same pinned image and GGUFs with
no GPU, so the judges are the same (D26); the windows are unchanged.

| Service | What it is |
|---|---|
| `h2o` | worker `home-h2o`: H2O-Lightning-4B Q4_K_M, the first judge (D25), 06:00–10:00 Africa/Cairo |
| `pplx` | worker `home-pplx`: pplx-decider-flash-v1.3 Q4_K_S, the second judge, 10:05–12:00 Africa/Cairo |
| `llamacpp` | llama.cpp's router, build b12767: serves both GGUFs, one loaded at a time, asleep when idle |
| `broker-proxy` | our TCP forwarder (`makhzan_ml.worker.proxy`), the workers' only way out |

On the CPU (measured 2026-11-29 on the i7-3770 at 4 threads; the router gets 4 CPUs, 4 threads and
8 GB): H2O takes 31–80 s a request (628–1,601 tokens) in an unconstrained container and 80–82 s at
1,601 tokens in this stack, about 150 pairs a window; pplx takes 192 s for its longest known request
(3,574 tokens) unconstrained and 192.7 s in this stack, against its 225 s CPU timeout. The router
used about 930 MiB during that request. Scores match the
card's within 0.005 (H2O) and 0.002 (pplx).

### Back to the card

When the card has a proper supply and the swap test has cleared it, revert exactly these
(`git show fd1dd81:ml/deploy/home-server/<file>` has each file as it was on the card):

1. `compose.yml`, service `llamacpp`: `entrypoint: ["/bin/sh", "/cfg/llamacpp-guard.sh"]`;
   `-dev Vulkan0` in place of `-dev none`; `group_add` with `${RENDER_GID:?…}` and
   `${VIDEO_GID:?…}`; `devices: [/dev/dri:/dev/dri]`; the mount
   `${WORKER_DIR}/llamacpp-guard.sh:/cfg/llamacpp-guard.sh:ro`; `cpus: 2`, `mem_limit: 4g`,
   `memswap_limit: 4g`.
2. `models.ini`: `n-gpu-layers = 99`, and no `threads` line.
3. `home-h2o.toml` and `home-pplx.toml`: `device = "gpu"`, `require_clock_limit = true`,
   `max_vddgfx_mv = 1050`.
4. The tests that pin these files (`ml/tests`), then the usual PR; on the server `docker compose
   pull`, copy the files, `docker compose up -d`.

The card also needs its core cap installed on the host (below).

## Set up

1. Make the folder and copy in `compose.yml`, `home-h2o.toml`, `home-pplx.toml`, `models.ini`
   and `.env.example` as `.env` (plus `llamacpp-guard.sh` on the card). Fill in `.env`: the folder
   (`WORKER_DIR`), the weights (`WEIGHTS_DIR`, holding the GGUFs below), the user to run as (`UID`,
   `GID`: `id -u`, `id -g`) and the broker's Tailscale address and port (`BROKER_TARGET`, an IP,
   never a name). On the card, also `RENDER_GID` and `VIDEO_GID` (`getent group render video`).
2. Put each worker's broker token in `home-h2o.token` and `home-pplx.token` (`chmod 600`, owned by
   that user). Production issues them: `./makhzan ai worker add home-h2o --models h2o`.
3. Check each worker's configuration (a configuration error exits 2, which `restart:
   unless-stopped` would repeat in a loop):

   ```bash
   docker compose run --rm --no-deps h2o --config /etc/makhzan-ai/worker.toml --check
   docker compose run --rm --no-deps pplx --config /etc/makhzan-ai/worker.toml --check
   ```

   Each prints `configuration ok: ...` with the image's commit.
4. `docker compose up -d`, then the network check below. Docker Engine 26 or newer is needed.

**The GGUFs** go in `WEIGHTS_DIR`. The router and the workers mount them read-only, each worker
hashes its own against the pin before scoring, and the router mounts each file by name: Docker
refuses to start it over a missing file (it did on 2026-11-29, when Kev's GGUF had been removed
but its mount stayed).

| File | sha256 |
|---|---|
| `h2o-lightning-4b-Q4_K_M.gguf` (`h2oai/h2o-lightning-4b-gguf@61f8d8b…`) | `5ec969c6edbad5f1750141742f635cc7f01576bf9432151f730f0a6c30042768` |
| `pplx-flash-v1.3-Q4_K_S.gguf` (our conversion, `ml/experiments/models/convert_pplx_v13.py`) | `819a9ad0f8f4aacb055f6d1783a155e3bd0bf33afb9c2f33749ef25350c61ab3` |

**Updates.** `docker compose pull && docker compose up -d`, then `docker compose restart h2o pplx`
if only their configs changed (a worker reads its TOML at start). To roll back an image, set
`H2O_IMAGE` / `PPLX_IMAGE` in `.env` to an older `sha-<commit>` tag; a build whose pins changed is
refused by the TOMLs' `expect_version`. **Pull before copying configs that use a new key:** a
worker refuses a key its image does not know.

## How it behaves

- **Each worker waits for its own window** (`outside_window = "wait"`), holding only a small
  supervisor (a few tens of MB). When the window opens it forks a session: hello, lease, load the
  model on the first lease with jobs, score, and stop gracefully at the window's end (finish the
  request in flight, submit, release the rest, unload). The log says `sleeping until …`, `window
  open`, `window closed; model unloaded`.
- **An empty queue** (`on_empty = "exit"`) ends that window's session early.
- **One model at a time.** The windows never overlap and the router (`--models-max 1`) unloads one
  model before it loads the other. A worker's load checks its GGUF, waits for the router's
  `/health`, finds its model in `GET /models` (the preset path must be the pinned file), asks for
  it (`POST /models/load`), waits until it is loaded (up to 180 s), and checks the build from
  `/props`. Only then does it lease. **Never send the router anything else during a window:** it
  evicts the window's model and the two swap back and forth. Run parity checks on the desktop.
- **Stops.** `docker compose stop` exits at once while a worker sleeps; in a window it is the
  graceful stop within `stop_grace_period` (240 s; 300 s for pplx, whose CPU request can take
  225 s). A session still running 4.5 minutes after its window's end is killed (`KILLING the
  session`), and its lease expires at the broker.
- **The image names itself at hello** as `ghcr.io/ahmedsaed/makhzan/<image>:sha-<commit>`, and
  each score records the router's image (`llamacpp_image`, D26).

## On the card: the core cap and the guards

Only for the card setup (see "Back to the card"). At higher core clocks and voltages the card's
power feed, a SATA adapter on the original 320 W supply, sagged on the step from idle to full load
and reset the whole server (`docs/ai/gpu-power-cap.md`).

**The core cap, on the host** (root, once; the stack's one host exception):

1. Add `amdgpu.ppfeaturemask=0xfff7ffff` (the default mask plus OverDrive) to
   `GRUB_CMDLINE_LINUX_DEFAULT` in `/etc/default/grub`, `update-grub`, reboot.
2. `cp amdgpu-power-cap.sh /usr/local/sbin/ && chmod 755 /usr/local/sbin/amdgpu-power-cap.sh`,
   `cp 99-amdgpu-power-cap.rules /etc/udev/rules.d/`, then `udevadm control --reload && udevadm
   trigger --subsystem-match=drm --action=add`.
3. Check: `journalctl -t amdgpu-power-cap -b` says "automatic mode; core states 3-7 capped",
   `power_dpm_force_performance_level` reads `auto`, and every `OD_SCLK` line of
   `/sys/class/drm/card*/device/pp_od_clk_voltage` is at most `753MHz 824mV`.

The script rewrites core states 3–7 to 753 MHz / 824 mV, the card's own stock values for state 2,
so nothing runs below stock voltage. If the OverDrive table is missing or the write does not take
it falls back to manual mode with core levels 0–2. The rule also fires for a `simple-framebuffer`
card0 under the same PCI device and logs a harmless fallback; matching `ATTR{device/vendor}==
"0x1002"` too would avoid that (the owner is working on the rule).

**The router's guard** (`llamacpp-guard.sh`, its entrypoint on the card) refuses to start unless
every AMD card reads `auto` with every `OD_SCLK` state at most 753 MHz and 824 mV, or reads
`manual` (the fallback). A refusal is an exit, so `restart: unless-stopped` turns it into a loop
with the reason in `docker compose logs llamacpp`, never an uncapped card. **Each worker re-checks
the cap at every load** (`require_clock_limit`), since the router checks only at its own start.

**The voltage guard** (`max_vddgfx_mv = 1050`). The cap does not hold the card's video engine: a
full-speed decode by Jellyfin, Plex or Pitlane lifts the voltage to 1,150 mV, and full compute at
that voltage reset the server on 2026-11-28 (05:05, Jellyfin's trickplay beside pplx). Our compute
reads at most 950 mV (memory's 1,650 MHz state shares the rail), with single 0.2 s spikes up to
1,018 mV, so each worker reads the card's voltage before every lease and every request and, above
1,050 mV confirmed by a second reading, gives back what it holds and waits until the card has read
low for 60 s (`vddgfx_clear_s`). It cannot protect the request already in flight; a proper supply
is the fix. Keep the media servers' scheduled jobs (Jellyfin's trickplay at 03:00 UTC, Plex's
maintenance) out of the windows.

## Rollbacks

- **To Kev (undoing D25):** one forward commit (`policy.ACTIVE = "p1"`, `MODELS["kev"] =
  LLAMACPP_KEV`, the `match`/`audit` stages back to `kev`, `pins.ACTIVE_BACKEND`, `ai_import`'s
  default `--policy`), not a `git revert` (that would also drop the sweep's re-offer). Then a new
  `home-kev` worker record, Kev's GGUF (`ggml-org/Kev-4B-GGUF@f4624b6…`, sha256
  `33ae6b18926502b2209a1bf7d3b61a350d65938441515c686bb87d226a19eff9`) back in `WEIGHTS_DIR`, and
  its mount and `[kev]` preset section back.
- **To torch** (before D25 only): `policy.MODELS` back to `policy.TORCH_MODELS` and
  `pins.ACTIVE_BACKEND` to `torch`, deploy; re-download the torch weights (about 20 GB, deleted on
  2026-11-27), use `torch-kev.toml` / `torch-pplx.toml` and the `kev-worker-cpu` /
  `pplx-worker-cpu` images, which CI still publishes.

## The network

The workers are on `broker-only`, a Docker network with `internal: true`: no route out and no DNS
beyond the stack's own names. `broker-proxy` sits on that network at a fixed address
(`PROXY_ADDRESS`, 10.231.89.2 by default) outside the workers' range (`BROKER_NET_DYNAMIC`,
10.231.89.128/25) and on an ordinary bridge (`egress`). It listens on its `broker-only` address
only and forwards one TCP port to `BROKER_TARGET`, byte for byte, reading no request, so nothing a
worker sends can name another destination. The TOMLs say `broker_url =
"http://broker-proxy:8100/ai/v1"` with `broker_via_proxy = true`, the only case where the worker
accepts plain http to a name, and only that name: safe only inside this stack.

`internal: true` alone still gives the host an address on the network's bridge;
`com.docker.network.bridge.inhibit_ipv4` (Docker Engine 26+) removes it. Check after `docker
compose up -d`:

```bash
docker version --format '{{.Server.Version}}'   # 26 or newer
docker compose exec -T h2o python - <<'EOF'
import socket
for host, port in [("broker-proxy", 8100), ("1.1.1.1", 443), ("172.17.0.1", 22)]:
    try:
        socket.create_connection((host, port), timeout=5).close(); print(host, port, "CONNECTED")
    except OSError as e:
        print(host, port, "blocked:", e)
try:
    socket.getaddrinfo("example.com", 443); print("DNS example.com RESOLVED: not isolated")
except OSError as e:
    print("DNS example.com blocked:", e)
EOF
docker network inspect makhzan-ai_broker-only -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}'
```

Only `broker-proxy 8100` should connect, the DNS lookup must fail, and the last line should print
nothing: no host address on the bridge.
