# Hybrid search: measured, and parked

**Status:** parked · **Decided:** 2026-12-10 · **Review:** when the server gains memory, the
judgements are confirmed, or Meilisearch is upgraded for another reason · **See also:**
`docs/search.md`, `docs/ai/research.md` (§3 item 6, D1, D2, D11)

## The decision

Hybrid search (word search blended with meaning-based search over embeddings) beats today's
search on the test set, but only slightly, and almost entirely in Arabic queries. It does not
fix the queries that prompted it ("4s lipo", "flight controller", "18650 battery"). Its main
cost, about 860 MB of memory for the query model, is too much for a server with about 2 GB
free. The owner parked it until the gains or the resources justify it.

If it ships later, it **combines** with word search and never replaces it; part-number queries
stay word-only.

## How it was measured

- **Data:** the production backup of 2026-12-09, restored locally (97,600 products). No
  catalogue text left the machine: open model weights, run locally (decision D2).
- **Engines:** throwaway Meilisearch v1.9 (live) and v1.60.0 (newest stable), with makhzan's
  settings and user-provided vectors.
- **Path:** every run went through the real API with category intent on, through an
  experimental, default-off `semanticRatio` option in `apps/api/app/search.py`.
- **Scoring:** `make search-quality`, 184 judged queries, with no filter and with the
  in-stock default. **The judgements are drafts** written from word-search results; an
  unjudged hit counts as wrong, which biases the test against meaning-based search. The new
  top-3 entries were checked by hand, and most unjudged ones really were wrong.
- **Baseline ("live"):** v1.9, word search plus category intent.

## Results

### The chosen configuration

- **Model:** EmbeddingGemma-2 (`google/embeddinggemma-2`, Apache-2.0, 270M-parameter text
  part), vectors cut to 256 dimensions (as good as 768, half the size).
- **Document text:** title | category name EN / AR | brand | up to 5 short spec values.
- **Blend:** `semanticRatio` 0.4, with a score calibration on the embedder
  (`distribution {mean 0.887, sigma 0.015}`).
- **Guard:** word-only for `looks_like_identifier` queries and for any one-word query that
  holds a digit (catches bearing codes such as 608zz and 6204 that `looks_like_identifier`
  misses).

| 184 queries | Right answer in top 3 | in top 10 | MRR | P@10 | Wrong item in top 3 |
|---|---|---|---|---|---|
| Live, no filter | 0.929 | 0.984 | 0.971 | 0.840 | 5 |
| Hybrid, no filter | **0.940** | 0.978 | 0.966 | **0.864** | 6 |
| Live, in stock | 0.859 | 0.951 | 0.941 | 0.780 | 8 |
| Hybrid, in stock | **0.875** | 0.962 | 0.944 | **0.806** | 7 |

- **By kind:** Arabic top 3 0.80 → 0.90, P@10 0.835 → 0.98. Generic, part-number, spec,
  brand-type and typo queries are flat.
- **Per query, against live:** 18 better and 1 worse with no filter; 17 better and 2 worse in
  stock. Against word search on the same v1.60: 10 and 12 better, 0 worse; 169 of 184 top-10
  lists unchanged.
- **Ratio:** flat from 0.35 to 0.45, so 0.4 is not a knife-edge.

### Models compared

Each with its own query and passage prefixes, at ratios 0.2 to 1.0.

| Model | Best ratio | Top 3 (no filter / in stock) | Meaning-only top 3 | Embedding time, whole catalogue (RTX 3060) |
|---|---|---|---|---|
| multilingual-e5-small | 0.3–0.4 | 0.935 / 0.864 | 0.870 | 16 s |
| multilingual-e5-base | 0.2–0.4 | 0.929 / 0.864 (no gain) | 0.842 | 42 s |
| bge-m3 (dense) | 0.5 | 0.935 / 0.875 | 0.875 | 125 s |
| Qwen3-Embedding-0.6B | 0.5 | 0.935 / 0.875, lower MRR | 0.826 | 366 s |
| harrier-270m | 0.5 | 0.935 / 0.870 | 0.832 | 115 s |
| granite-311m | – | no gain | 0.815 | 76 s |
| **EmbeddingGemma-2, with spec values** | 0.4–0.5 | **0.940 / 0.880** | **0.908** | 289 s |

- Not run: EmbeddingGemma-300M v1 (gated), gte-multilingual-base (needs `trust_remote_code`).
- Spec values in the document text lifted Gemma's meaning-only top 3 from 0.875 to 0.908 and
  did nothing for bge-m3.
- **Calibrate the scores.** Raw semantic scores sit in a narrow band, so without the
  embedder's `distribution` setting Meilisearch's blend flips to all-semantic between ratio
  0.5 and 0.6 (0.6, 0.7 and 1.0 gave identical results).
- **Cheap fallback:** e5-small gets about half the Arabic gain at about 7 ms per query.

### Queries fixed, broken, and not fixed

- **Fixed:** حذاء سيفتي (safety shoes), لمبة ليد (LED bulb), بطارية ليثيوم (lithium battery)
  go from no right answer to one in the top 3 (P@10 about 0.2 → 1.0); مكنسة كهربائية, طفاية
  حريق and مكواة لحام get much fuller pages; "drone" (P@10 0.3 → 0.7, and a hit in the in-stock
  top 3), "emax esc" (0.2 → 0.5); fuller pages for 2200mah lipo, 1000kv motor,
  brushless 1400kv and 3s lipo.
- **Broken:** small in-stock dips for زرادية and متر قياس; an 8045 propeller in the top 3 for
  "propeller 1045"; with the typo setting below, "ddr4 ram 8gb" shows laptops and "ina219" an
  INR21700 battery.
- **Not fixed:** "4s lipo" (no model puts the "Lithium Polymer 14.8V 4S" packs in its top 10,
  even meaning-only), "flight controller" in stock, "18650 battery" (holders stay on top),
  "esp32", "propeller".
- **At ratio 0.6** "18650 battery" and "propeller" are fixed, but 130 of 184 top-10 lists
  change, MRR falls about 0.02, and new errors appear: 100uF → 100nF, lipo charger → lipo
  cells, M8 → M3/M5 screws, 12V 5A → 24V 5A.

### Failure modes of meaning-based matching

- **Look-alike part numbers:** 608zz → "BOSCH 2608900582"; 6205-2rs → 6305-2RS; 6204 → 624ZZ
  and a MOSFET; 1045 → 8045 propeller; 22awg → AWG-24.
- **Wrong category:** drone → a DVR camera; blheli → sprinkler fittings; flight controller →
  flight-sim joysticks; emax esc → "Electronic Scale"; زرادية → a glass cutter and zener
  diodes; soldring iron → ferrite rings.
- **Accessory instead of product:** lipo charger → lipo cells.
- **What the blend lets through:** of 74 wrong or unjudged top-3 picks in meaning-only search,
  the 0.4 blend lets 3 into a top 3 that live doesn't already have (one from hybrid, two from
  the typo setting). At 0.6, 35 get through. Words must stay the main signal.

## Costs on production (EmbeddingGemma-2, 256 dimensions)

| | Cost |
|---|---|
| Query model memory | about **860 MB** (ONNX fp32 on onnxruntime). The int8 community build uses 517 MB but was slower (61 ms); PyTorch fp32 took 44 ms and 1.4 GB. |
| Query embedding | median 14 ms, p95 17 ms on 4 cores of a desktop CPU; estimated 30–45 ms on the server's 4-vCPU Broadwell (not measured there) |
| `/search`, end to end (local, median / p95) | v1.9 words 7.2 / 11 ms; v1.60 words 9.8 / 15 ms; hybrid 27.7 / 36 ms |
| Index | 366 MB → 606 MB (+240 MB; 768 dimensions would be +460 MB) |
| Indexing time (12-core desktop) | 4 s words only → 23 s with vectors |
| Embedding the catalogue | about 5 minutes on the RTX 3060 |

## The Meilisearch upgrade trap: Arabic typos

**Upgrading Meilisearch past v1.9 on its own makes Arabic search worse.** v1.9 counts a word's
length in bytes when deciding how many typos to allow, and an Arabic letter is 2 bytes, so short
Arabic words get typo tolerance. Newer versions count characters. Category intent's Arabic
matching relied on that quirk.

- Plain v1.60, word search only: top 3 drops to 0.918 / 0.848 (from 0.929 / 0.859). 170 of
  184 top-10 lists are identical; every loss is Arabic. "زرادية" (pliers) returns 0 hits
  instead of 1,226.
- Setting `typoTolerance.minWordSizeForTypos` to `{oneTypo: 4, twoTypos: 6}` restores parity
  (0.929 / 0.864), at the cost of some noise: "ddr4 ram 8gb" returns laptops, "ina219" shows an
  INR21700 battery in its top 3.
- Or keep the default typo settings and let hybrid restore Arabic: 0.940 / 0.870, but زرادية
  and قاطع كهرباء stay worse than live.

Whoever upgrades Meilisearch must choose one of these deliberately and measure before and
after with `make search-quality`.

## What a rollout would need

1. **Upgrade Meilisearch** as its own change (D11), choosing the typo setting first. v1.9 has
   no dumpless upgrade, but the index is rebuilt from Postgres anyway: start the new version
   on an empty data directory and run `ensure_index` and `worker.reindex` (about 30 s
   locally).
2. **Embedding pipeline on the owner's machines** (D1, D2): a
   `product_embeddings(product_id, model, text_hash, 256 × fp16)` table (about 50 MB), filled
   by a batch job that re-embeds only changed text. The indexer attaches the vector, or `null`
   for products not yet embedded, which stay word-only. Re-measure the calibration whenever the
   model or document template changes.
3. **Query side:** the ONNX text model (about 1 GB on disk, about 860 MB RAM) on onnxruntime
   with `tokenizers` and no PyTorch, a query-vector cache, and a fall back to word search after
   about 150 ms.
4. **API:** the ratio setting; both part-number guards; hybrid off when the visitor picked a
   sort; category intent reorders only the word-matched results; and **totals and facets from
   a word query.** Under hybrid, Meilisearch reports 50,000 results and counts facets over the
   whole catalogue ("lipo battery" showed 3,023 o-rings); one `limit: 0` word query in the same
   multi-search fixes that, at about 3 ms.
5. **Re-judge:** confirm the draft judgements, the Arabic ones first, and add queries word
   search cannot match.

## What would reopen it

- The server gains enough memory for the query model, or the query embedder can run elsewhere
  within the latency budget.
- Confirmed judgements show a clearly larger gain than these drafts.
- A Meilisearch upgrade happens for other reasons: then the typo choice above is needed anyway,
  and hybrid is the alternative fix for Arabic.

For "4s lipo"-style spec queries, no model helped. What would is reading cell count, voltage
and capacity out of specs into structured fields (structured specs), not embeddings.

## Where the experiment lives

The API change (`semantic_ratio`, default off), the scripts and every run file are kept on the
owner's machine, outside the repo, because the run files hold catalogue titles. Model weights
are in the local Hugging Face cache.
