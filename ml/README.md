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
