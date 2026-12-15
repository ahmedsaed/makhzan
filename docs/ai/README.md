# AI matching: documents

Local models decide whether two listings from different shops are the same product. A "same"
decision joins their products at the regroup, last, behind every veto and a person's rulings.
It has been live for electronics since 2026-11-19. **Where things stand today** is the first
section of `decision-review.md`.

How it fits together: after each rebuild the producers queue candidate pairs
(`packages/schemas/makhzan_schemas/ai/`); the broker (`apps/api/app/broker`, Tailscale only)
leases them to workers; a worker (`ml/makhzan_ml/worker`) scores each pair on a llama.cpp server,
first with H2O-Lightning-4B, then, where it passes, with pplx-decider; the broker writes the
decision under the active policy (p3: p2, plus computer hardware's own pass marks); the regroup reads standing "same" decisions; `./makhzan ai
status` shows all of it.

**The public explanation is `/how-we-use-ai`** (`apps/web/lib/content/ai.ts`): the models, the
department served, what a judge is shown, the rules in summary, how AI acts last, and the dated
go-live figures. It must change with the policy: a new model, a second department, a change to
what a judge sees or to the rules is also a change to that page. It never names hosts, addresses,
the network the workers sit on or their hardware.

## Reference: the system as it runs

| Document | What it is for |
|---|---|
| `decision-review.md` | **The decision record.** The current state, every decision (D1–D29, P1–P17), who made it and when; the labelling rulings the judges carry |
| `broker-api.md` | The broker's contract: endpoints, leases, versions and re-scoring, triggers, importing a locally scored backlog |
| `broker-deploy.md` | Deploying the broker in production (Tailscale-only service), worker records and tokens |
| `worker.md` | The worker: lifecycle, configuration, the llama.cpp backend, truncation, the card's guards, images, the desktop runs, tests |
| `../../ml/deploy/home-server/README.md` | The home server's stack: setup, current state (CPU), "Back to the card", rollbacks, network isolation |
| `departments.md` | AI matching per department: each one's prompt, vetoes and pipelines; computer hardware's rules, vetoes and measurements, and what serving it needs |
| `gpu-power-cap.md` | The home server's AMD card: its power feed, the core cap, the video-engine limit, the 2026-11-29 hang and what is planned |

## Records: how the choices were made (dated, not updated)

| Document | What it records |
|---|---|
| `plan.md` | The original plan, phases A–G, with each phase's state |
| `research.md` | The broad research of 2026-11-13: techniques, decision models, runtimes, risks |
| `model-shortlist.md` | The models surveyed on 2026-11-13, from primary sources |
| `phase-b-identifier-measurement.md` | Where rule-based identifiers pay off outside electronics (Phase B) |
| `phase-d-bakeoff.md` | The Phase D bake-off of candidate finding and pair judging (its judge results are confounded, D7) |
| `kev-llamacpp.md` | Kev-4B on llama.cpp: quantisation, CPU, the AMD card's first soaks (2026-11-26) |
| `pplx-llamacpp.md` | pplx on llama.cpp: conversion, quantisation, the context limit (2026-11-26) |
| `decision-models.md` | H2O-Lightning, Liquid d1 and Intern against Kev and pplx, which led to D25; every number reproducible by the scripts in `ml/experiments/models/` |

The research code and its own record of the serving and benchmark work are in `ml/experiments/`
(`ml/experiments/README.md`). Labels live in the private configuration's `labels/`, never in this
repository.
