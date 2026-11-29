# ml/: AI matching

The worker that scores product pairs for makhzan's AI matching, its images and deployment, and
the research behind it. How the matching works end to end (broker, policy, decisions) is
`docs/ai/README.md`.

| Path | What it is |
|---|---|
| `makhzan_ml/worker/` | **The production worker.** Leases pairs from the broker, scores them on a llama.cpp server, posts the scores. Reference: `docs/ai/worker.md` |
| `deploy/home-server/` | **The home server's stack**: the two workers, the llama.cpp router and the broker proxy, with its runbook (`README.md` there) |
| `tests/` | The worker's tests (`make test-worker`): no database and no model |
| `worker-llamacpp.Dockerfile` | The production image: the worker alone on python-slim (the model runs in llama.cpp's own image) |
| `worker.Dockerfile`, `kev/`, `pplx/`, `docker-bake.hcl` | The torch images: CPU workers kept for a rollback (CI still builds and publishes them) and the desktop's GPU images |
| `experiments/` | **Research only**: the bake-offs, prompt and quantisation studies, the decision-model comparison and their reproducibility scripts (`experiments/README.md`). Nothing in production imports it |
| `out/`, `.cache/` | Git-ignored: experiment outputs (catalogue text and labels stay local) and model weights |

## Commands

```bash
make test-worker                                   # the worker's tests
make lint                                          # ruff over ml/ with the rest of the repo
docker buildx bake -f ml/docker-bake.hcl worker-llamacpp --load   # the production image, locally
```

CI (`.github/workflows/ai-worker-images.yml`) builds, smoke-tests and publishes the worker images
to GHCR from `main`, and tags `latest` only after the smoke test passes.

The worker's environment is the ingestion project's (`apps/ingestion`), because its tests compare
the worker's pins and request rendering with production's (`packages/schemas/makhzan_schemas/ai`).
Those contract tests are why the worker lives in this repository.

## The torch images (rollback)

Production runs `worker-llamacpp`; the torch images are kept for a rollback to the torch
judges (`deploy/home-server/README.md`, "Rollbacks").

**The lean CPU images and their workers.** `kev/Dockerfile.cpu-lean` (`makhzan-ml/kev-cpu-lean:1.0`,
about 2.6 GB) and `pplx/Dockerfile.cpu-lean` (`makhzan-ml/pplx-decider-cpu-lean:1.3`, about
1.8 GB) are python-slim plus the CPU-only torch wheel; the other packages are the GPU image's
`uv pip freeze` (`requirements-cpu.txt`) minus nvidia-*, triton and flash-linear-attention. The
workers on them, `kev-worker-cpu` and `pplx-worker-cpu`, are each one chain from
`docker-bake.hcl`: the lean base, then `worker.Dockerfile` on exactly that build. CI builds,
smoke-tests and publishes them with `worker-llamacpp` (`docs/ai/worker.md`, "Images"); locally:

```bash
docker buildx bake -f ml/docker-bake.hcl kev-worker-cpu --load    # makhzan-ml/kev-worker-cpu:local
```

- **Pinned:** both base images by digest, the Kev source by commit and tarball checksum (recorded
  in the image as `MAKHZAN_KEV_COMMIT`, which the worker checks against its pin), the
  pplx_decider source files by sha256, the pplx checkpoint by revision (`d06fb3f…`) and the Kev
  checkpoint by revision (`jaredpalmer/kev-4b@6cfce5c…`; its `head.pt` pins its base,
  Qwen/Qwen3.5-4B-Base@1001bb4…). Change the Kev revision in both the Dockerfile's CMD and
  `experiments/models/bench_cpu.py`'s `KEV_REVISION`.
- **Offline:** `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1` are set
  in the images, so the weights must be in the mounted cache; run with `--network none` too.
- **Licences:** Kev's `LICENSE` ships with its source in `/opt/kev`; pplx-decider's `LICENSE` and
  `NOTICE` (Apache-2.0, from the pinned revision, sha256-checked) are in `/opt/pplx`.
- **Not done: hash-pinned wheels.** Packages are pinned by version, not by hash; the full fix is
  `uv pip install --require-hashes` with a hashed requirements file, torch's CPU wheel included.

**The GPU images** (`makhzan-ml/kev-worker-gpu`, `makhzan-ml/pplx-worker-gpu`, about 26 GB and
20 GB) stay local builds on the desktop. Build the model images first (`kev/Dockerfile`,
`pplx/Dockerfile`; `experiments/README.md` has how they were served), then the worker layer:

```bash
docker build -f ml/worker.Dockerfile --build-arg BASE=makhzan-ml/kev:1.0 \
  --build-arg IMAGE_REPO=makhzan-ml/kev-worker-gpu --build-arg REVISION="$(git rev-parse HEAD)" \
  -t makhzan-ml/kev-worker-gpu:1.0 ml
docker build -f ml/worker.Dockerfile --build-arg BASE=makhzan-ml/pplx-decider:1.3 \
  --build-arg IMAGE_REPO=makhzan-ml/pplx-worker-gpu --build-arg REVISION="$(git rev-parse HEAD)" \
  -t makhzan-ml/pplx-worker-gpu:1.0 ml
```

A local base is referenced by tag, so its `FROM` cannot pin a digest; pass the built image's id as
`MAKHZAN_IMAGE` when running it, and the worker reports it at hello. Run a GPU torch worker with
`--stop-timeout 120` and the Triton cache mounted writable at `/tmp/.triton` (without it the
first Kev request spends about 60 s compiling).

