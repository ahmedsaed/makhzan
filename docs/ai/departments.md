# AI matching per department

**Status:** electronics served as before; computer hardware defined and measured, **not served**
(`policy.DOMAINS = ("electronics",)`) · **Written:** 2026-12-15 · **See also:**
`packages/schemas/makhzan_schemas/ai/{vetoes,prompts}.py`, `decision-review.md`,
`docs/departments.md` §1.4 and §5

Until now, the AI matching had one prompt and one set of vetoes, both written for electronics.
Computer hardware is the next department to serve, and its listings need other rules: the same
graphics card is sold in several colours, a CPU boxed or as a tray, a laptop as many SKUs with
the same specifications. This page records how the matching became per department, the proof
that electronics did not move, and what was built and measured for computer hardware.

## 1. Each department has its own prompt, vetoes and pipelines

- **Vetoes** (`ai/vetoes.py`). A department's `VetoSet` lists its checks by name, in order,
  plus three options: `excluded` (listings kept out of AI matching altogether), `same_leaf`
  (candidates only within one category) and `codes` (an extra candidate source, see 3.3).
  Electronics' set is exactly today's four checks, `same_shop`, `values`, `form`, `price`, and
  none of the options. A department with no set of its own gets electronics', which is what
  every department had before. The candidate producers, the trigger's filter and the regroup's
  AI phase (`grouping._ai_veto`) all ask `vetoes.between(a, b)`. The AI phase still checks every
  member of both clusters, with the shared checks reading the evidence the rules phase built.
- **Prompts** (`ai/prompts.py`). A `DepartmentPrompt` holds the department's RULES, QUESTION
  and record renderer, and names its two variants, one per layout: the rules in the
  instructions (K2, the first judge) and the rules in the state (K1, the second judge). The
  renderer, the hash of what a judge is shown (`hashing.listing_hash`) and the request hashes
  all go through it.
- **Versions name the department.** Electronics keeps `K2-150@6aef2c6c` and `K1-full@6aef2c6c`:
  its variant names, text and hash inputs are untouched, so no electronics pair is re-scored.
  Computer hardware's are `computer-hardware/K2-150@<hash>` and `computer-hardware/K1-full@<hash>`;
  a change to its rules or renderer moves only its own versions.
- **Pipelines** (`ai/pipelines.py`). `match` and `audit` stay electronics'. Each other department
  with a prompt gets `match:<department>` and `audit:<department>`, the same models, policy and
  thresholds (p2), in `DEFINED`. `PIPELINES`, what the producers, the broker and the regroup
  read, holds only the departments in `policy.DOMAINS`.
- **A decision acts only inside its own department.** `load_ai_same` admits a decision while
  both listings are in its pipeline's department, and in `DOMAINS`; the re-score trigger skips
  a decision whose listing has left that department. A pair across departments is never a
  candidate.

### Electronics did not move (2026-12-15)

- `test_ai_prompt.py` (the approved prompt, byte for byte) passes unchanged, and
  `test_ai_departments.py` pins the versions, pipelines, stages and renderer.
- A throwaway restore of the production backup of 2026-12-15 was run through the candidate
  producers (every listing a query), every veto on every candidate, the trigger's filter with
  the real rulings and decided pairs, and the regroup's grouping with the standing AI decisions,
  once with `main`'s code and once with this change. The four outputs are byte-identical
  (35,410 listings; 283,817 candidate pairs; 168,487 vetoed; 32,873 kept; 5,000 AI pairs;
  104,722 groups).

## 2. Computer hardware: the owner's rulings (2026-12-15)

1. A named colour and no colour are different products; **a listing that names no colour is
   the black one**.
2. A boxed CPU is not a tray one; **tray and MPK are the same**; a listing that states no
   packaging is compatible with either.
3. A listing that sells several capacities or colours on one page is **kept out of AI
   matching**.
4. A bundle is not the item alone.
5. Two laptop SKUs with the same specifications are two products.
6. A UK plug is not an EU one.

Ruling 1 holds in every leaf, laptops and desktops included. **Open for the owner:** shops
leave a laptop's colour out far more often than they sell two colours of one SKU, so several
pairs with the same maker SKU, one naming "Luna Grey" and one naming nothing, are two products
under the ruling. `SILENT_COLOUR_UNKNOWN` (empty) would make a laptop's or desktop's silence
unknown instead; section 4 measures both.

## 3. Computer hardware: what was built

### 3.1 The prompt: electronics' text, under its own version

`ai/prompt_computer_hardware.py` renders every pair **byte for byte as electronics' approved
prompt does** (a test pins it), under computer hardware's own versions,
`computer-hardware/K2-150@f7d34e64` and `computer-hardware/K1-full@f7d34e64`.

Three drafts carrying the PC rules in the prompt were measured on the dev pairs: one listing
every ruling with examples (with and without a maker code from the SKU in the part-number
field), and two shorter ones. Each made the judges stricter, and none made one more merge
correct: with this department's vetoes in front, no configuration merged a wrong pair, and
the drafts lost 3 to 15 of the 55 true matches the approved text found (section 4). The
rulings are stated differences, which the vetoes refuse exactly and testably; what is left for
the judges is whether two listings describe one product, which the approved text does best. A
department prompt of its own stays possible: a change to this module moves only computer
hardware's versions.

### 3.2 The vetoes

In order (`ai/vetoes_computer_hardware.py`; every one has a synthetic test in
`apps/ingestion/tests/test_ai_vetoes_computer_hardware.py`):

| Check | Refuses | Lets through |
|---|---|---|
| `same_shop` | one shop's two listings | |
| `multi_variant` | a listing selling several options (a variants list, an options list with more than one value, "1TB - 2TB", "Black/White") | |
| `colour` | a named colour against another, or against none (none is black); a white model suffix (`-W`, ` WH`) | switch colours, LED and backlight colours, efficiency ratings ("80 Plus Silver"), product lines ("WD Blue"); one colour named in more words ("Silver White" against a `-W` code) |
| `packaging` | boxed against tray, from words or the maker's box and tray codes (CPUs only) | tray against MPK; unstated |
| `capacity` | different GB or TB (VRAM, storage, a laptop's RAM and storage compared apart) | 1TB against 1000GB; "2.4G" wireless; a motherboard's maximum |
| `kit` | 2x8GB against 1x16GB | 2x16 written as 16x2 |
| `memory_speed` | different MHz or MT/s, different CL (memory only) | |
| `wattage` | different watts (30 W and up) | |
| `screen` | inches more than 0.6 apart; a different refresh rate (monitors, laptops) | 23.8" against 24", 21.5" against 22" |
| `size_mm` | a different stated size in mm | |
| `ddr` | DDR4 against DDR5 (`D4`, `DDR5`) | GDDR; unstated |
| `model_suffix` | a different suffix on the same model number: 225 against 225F, 14700K against 14700KF, 4070 against 4070 SUPER, 9070 against 9070 XT | spacing and case ("4060Ti", "NM610 PRO"); a number with its unit |
| `variant_marker` | ARGB against RGB, V3 against V4, with against without a heatsink, a graphics card's 2X against 3X fans | unstated |
| `bundle` | one side sold with a cooler, a game, a power supply | a case's own fans |
| `plug` | UK against EU (words, or a `-UK` / `-EU` code) | unstated |
| `laptop_sku` | two laptops or desktops each with a maker SKU the other lacks | one side with no SKU; the same SKU in other case or spacing |
| `price` | prices more than 4x apart, both at least 100 EGP | placeholder prices |

Clock speeds in GHz are never compared: shops quote base and boost clocks of one CPU.

### 3.3 Candidates

Title-token neighbours (K = 10, as electronics) **within one category** (a listing with no
category yet may pair with any), plus pairs that share
a maker code of 7 or more characters or a valid EAN (GS1 check digit). A code shared by more
than 6 listings is dropped as too common. A shared code only makes a candidate: the pair is
still vetoed and judged, never merged on the code alone.

## 4. Measurements

Measured on 2026-12-15, on the desktop GPU (the production models and quantisations, llama.cpp
bound to 127.0.0.1), over the 320 computer-hardware pairs labelled for the grouping analysis of
that day and its 80 chained pairs. The labelled pairs were split, before any result was looked
at, into 160 for development and 160 held out, stratified by category and label; the prompts
and vetoes were changed on the development pairs only, and the held-out pairs were scored once.
End to end, a pair merges when it is a candidate, no veto refuses it, neither listing is
excluded, and both judges pass the p2 thresholds in both reading orders.

**Labels follow the owner's rulings.** Where a label contradicted a ruling, the ruling won,
decided from the titles alone, before scoring: 12 pairs labelled "same" with a named colour on
one side and none on the other became "different" (5 in development, 6 held out, 1 chained;
10 of them laptops). Pairs labelled "same" with a listing that sells several options (8 in
development, 10 held out, 1 chained) are out by design (ruling 3); recall is given with them
and without them.

### 4.1 Development (160 pairs, 73 same; 67 without the multi-variant ones)

| Configuration | Candidate recall | Judges P / R | Judges + vetoes P / R | End to end: merged right / wrong | P | R | R without multi-variant |
|---|---|---|---|---|---|---|---|
| (i) today: approved prompt, electronics' vetoes, no category limit | 0.88 | 0.87 / 0.82 | 0.86 / 0.78 | 53 / 8 | 0.87 | 0.73 | 0.73 |
| **(ii) computer hardware's vetoes and candidates, approved prompt (chosen)** | 0.88 | 0.87 / 0.82 | **1.00** / 0.77 | **55 / 0** | **1.00** | **0.75** | **0.82** |
| (iii) the same, draft 1 (all rulings, maker code from the SKU) | 0.88 | 0.92 / 0.59 | 1.00 / 0.56 | 40 / 0 | 1.00 | 0.55 | 0.60 |
| (iii) draft 1 without the SKU field | 0.88 | 0.95 / 0.71 | 1.00 / 0.68 | 49 / 0 | 1.00 | 0.67 | 0.73 |
| (iii) draft 2 (shorter) | 0.88 | 0.95 / 0.71 | 1.00 / 0.68 | 49 / 0 | 1.00 | 0.67 | 0.73 |
| (iii) draft 3 (shortest) | 0.88 | 0.92 / 0.75 | 1.00 / 0.71 | 52 / 0 | 1.00 | 0.71 | 0.78 |

**The open laptop question.** With a laptop's or desktop's unnamed colour unknown instead of
black (and the 3 development laptop pairs left "same"), configuration (ii) merges 57 right and
0 wrong of 76 (R 0.75, 0.81 without the multi-variant pairs): two more true matches, no wrong
merge, on development. Across the 400 pairs, 10 labels turn on it, most of them one maker SKU
named with its colour by one shop and without by the other.

### 4.2 Held out (160 pairs, 77 same; 67 without the multi-variant ones), scored once

| Configuration | Candidate recall | Judges P / R | Judges + vetoes P / R | End to end: right / wrong | P | R | R without multi-variant |
|---|---|---|---|---|---|---|---|
| (i) today | 0.84 | 0.87 / 0.77 | 0.87 / 0.75 | 49 / 9 | 0.84 | 0.64 | 0.67 |
| **(ii) chosen** | 0.77 | 0.87 / 0.77 | 0.98 / 0.68 | **47 / 1** | **0.98** | 0.61 | 0.70 |

### 4.3 Chained pairs (80 pairs, 50 same; 49 without the multi-variant one)

| Configuration | Candidate recall | End to end: right / wrong | P | R | R without multi-variant |
|---|---|---|---|---|---|
| (i) today | 0.70 | 28 / 5 | 0.85 | 0.56 | 0.57 |
| **(ii) chosen** | 0.74 | 31 / 3 | 0.91 | 0.62 | 0.63 |

**Two fixes after the held-out run**, so their numbers are no longer a clean measure: a listing
with no category yet may pair with any category (three held-out matches were lost to a missing
category), and a white model suffix after a space ("E1-410 WH") is read as white. With them,
held out is 49 right / 1 wrong (R 0.64, 0.73 without the multi-variant pairs; candidate recall
0.79), chained 30 / 2, development unchanged at 55 / 0.

### 4.4 What is still wrong

- **Wrong merges** (held out and chained, after the fixes): a power supply whose title says
  "White" but whose maker code is the black one; a colour edition named only by a brand word
  ("ICE" for a white edition); a cooler line and its "VRM" variant.
- **Missed, not a candidate** (the largest loss): in crowded categories (processors, cases,
  graphics cards) the ten nearest titles are taken by other variants of the same model, which
  the vetoes then refuse. Choosing the ten among pairs no veto refuses would recover most of
  them; it is not built.
- **Missed, the judges said no:** a model named with and without its line ("XFX Mercury" /
  "Mercury Magnetic Air"), a short title against a long one, an OC edition named on one side.
- **Missed, a veto:** a suffix written before the model on one side ("Pro K530" / "K530 Pro"),
  a CPU model read as a laptop's SKU, and one memory kit priced 4.8x apart by two shops.

### 4.5 The department's backlog (production backup of 2026-12-15)

30,639 public computer-hardware listings from 9 shops; 1,431 (4.7%) sell several options
and are kept out. Every other listing as a query gives **230,776 candidate pairs** (625 of them
only through a shared maker code or EAN; without the category limit, 22% of a listing's title
neighbours would sit in another category). The vetoes refuse 101,237: colour 38,384, price
24,103, capacity 17,064, screen 12,541, laptop SKU 10,409, model suffix 6,691, wattage 4,959,
bundle 4,041, memory speed 3,800, variant marker 2,199, size 2,053, DDR 1,406, kit 1,092,
packaging 510, plug 24. **129,539 pairs are left to score**: at the desktop's measured rate for
electronics' backlog (about 3,240 pairs an hour, `worker.md`), about 40 hours of the GPU.

## 5. Before computer hardware is served

- **Owner approvals:** electronics' prompt text for this department (3.1), the laptop colour
  question (2), the vetoes and the results (4).
- **`policy.DOMAINS`** gains `computer-hardware`; that registers its two pipelines.
- **The backlog** (about 130,000 pairs, some 40 GPU hours, 4.5) is scored once on the desktop GPU (`worker/ai_import.py`, which today imports
  `match` only and needs a pipeline argument), then the regroup reads it in `live` mode.
- **`/how-we-use-ai`** (`apps/web/lib/content/ai.ts`) names the departments served and summarises
  the rules: it gains computer hardware's rules and figures, and `docs/departments.md` §5 and §20
  change with it.
