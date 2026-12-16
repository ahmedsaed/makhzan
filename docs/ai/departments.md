# AI matching per department

**Status:** electronics served as before; computer hardware **served since 2026-12-15**
(`policy.DOMAINS = ("electronics", "computer-hardware")`), except the three shops added that day
(`ai_matching = false` until their first crawl is analysed) · **Written:** 2026-12-15 · **See also:**
`packages/schemas/makhzan_schemas/ai/{vetoes,prompts}.py`, `decision-review.md`,
`docs/departments.md` §1.4 and §5

Until now, the AI matching had one prompt and one set of vetoes, both written for electronics.
Computer hardware is the next department to serve, and its listings need other rules: the same
graphics card is sold in several colours, a CPU boxed or as a tray, a laptop as many SKUs with
the same specifications. This page records how the matching became per department, the proof
that electronics did not move, and what was built and measured for computer hardware.

## 1. Each department has its own prompt, vetoes and pipelines

- **Vetoes** (`ai/vetoes.py`). A department's `VetoSet` lists its checks by name, in order,
  plus four options: `excluded` (listings kept out of AI matching altogether), `same_leaf`
  (candidates only within one category), `codes` (an extra candidate source, see 3.3) and
  `neighbours_after_vetoes` (a listing's K nearest titles are chosen among pairs no check
  refuses, 3.3).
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
  with a prompt gets `match:<department>` and `audit:<department>`, the same models and policy,
  in `DEFINED`; its deciding stages name their own threshold keys (`h2o:<department>`,
  `pplx:<department>`), so a department's pass marks can differ (policy p3, section 5.7). `PIPELINES`, what the producers, the broker and the regroup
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

**Laptops and pre-built desktops are the exception to ruling 1** (the owner, 2026-12-15, after
round 1): shops leave a laptop's colour out far more often than they sell two colours of one
SKU, so a laptop or desktop that names no colour is of **unknown** colour, compatible with any
(`SILENT_COLOUR_UNKNOWN`). Two named colours still differ. Every other leaf keeps silence as
black. Round 1's numbers (4.1 to 4.5) were measured with silence as black everywhere;
round 2's (section 5) with this exception.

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
| `colour` | a named colour against another, or against none (none is black, except for laptops and desktops, where it is unknown); a white model suffix (`-W`, ` WH`); a maker's colour name read in its family ("Rose" pink, "Lilac" and "Lavender" purple, "Mint" green, "Navy" blue, "Teal" cyan, "Graphite" black); a white edition named by a word ("Snow", "Ice", "Frost edition", "Arctic") | the maker ARCTIC ("Arctic Freezer"), "Arctic Grey" (grey), a fan model's "Arctic" in a case's list of fans; switch colours (also "Red Linear", "Green Mechanical Switches"), LED and backlight colours, efficiency ratings ("80 Plus Silver"), product lines ("WD Blue"); one colour named in more words ("Silver White" against a `-W` code) |
| `packaging` | boxed against tray, from words or the maker's box and tray codes (CPUs only) | tray against MPK; unstated |
| `capacity` | different GB or TB (VRAM, storage, a laptop's RAM and storage compared apart) | 1TB against 1000GB; "2.4G" wireless; a motherboard's maximum |
| `kit` | 2x8GB against 1x16GB | 2x16 written as 16x2 |
| `memory_speed` | different MHz or MT/s, different CL (memory only) | |
| `wattage` | different watts (30 W and up) | |
| `screen` | inches more than 0.6 apart; a different refresh rate (monitors, laptops) | 23.8" against 24", 21.5" against 22" |
| `size_mm` | a different stated size in mm | |
| `ddr` | DDR4 against DDR5 (`D4`, `DDR5`) | GDDR; unstated |
| `model_suffix` | a different suffix on the same model number: 225 against 225F, 14700K against 14700KF, 4070 against 4070 SUPER, 9070 against 9070 XT | spacing and case ("4060Ti", "NM610 PRO"); a number with its unit; a suffix written before the model on one side ("Pro K530" / "K530 Pro") |
| `chip` | a different CPU (i7-13620H against i5-13420H, Ryzen 7 7700 against 7800) or graphics chip (RTX 4060 against 4070) in processors, graphics cards, laptops and desktops | one side naming none |
| `variant_marker` | ARGB against RGB, V3 against V4, with against without a heatsink, a graphics card's 2X against 3X fans, a cooler's VRM variant against the plain one | unstated; except a graphics card's **OC** version ("OC", "Overclocked", an ASUS "O16G"), which differs from a title that does not say it (owner, 2026-12-16, after the first live audit) |
| `bundle` | one side sold with a cooler, a game, a power supply | a case's own fans |
| `plug` | UK against EU (words, or a `-UK` / `-EU` code) | unstated |
| `laptop_sku` | two laptops or desktops each with a maker SKU the other lacks | one side with no SKU; the same SKU in other case or spacing; a CPU model, a series name the other title spells out, or title words glued together ("165HZ", "DDR5"); a maker's name glued to the front |
| `price` | prices more than 4x apart, both at least 100 EGP | placeholder prices |

Clock speeds in GHz are never compared: shops quote base and boost clocks of one CPU.

### 3.3 Candidates

Title-token neighbours (K = 10, as electronics) **within one category** (a listing with no
category yet looks in every category; a categorised listing looks only in its own), **chosen
among the pairs no veto refuses** (`neighbours_after_vetoes`, round 2): in a crowded category
the nearest titles are mostly other variants of the same model, which the vetoes refuse, and
choosing the ten before the vetoes left the true match out. Electronics keeps the plain ten
nearest. Plus pairs that share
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
excluded, and both judges pass the p2 thresholds in both reading orders (sections 4 and 5;
computer hardware's own marks since p3 are in 5.7).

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

### 4.4 What was still wrong after round 1

- **Wrong merges** (held out and chained, after the fixes): a power supply whose title says
  "White" but whose maker code is the black one; a colour edition named only by a brand word
  ("ICE" for a white edition); a cooler line and its "VRM" variant.
- **Missed, not a candidate** (the largest loss): in crowded categories (processors, cases,
  graphics cards) the ten nearest titles are taken by other variants of the same model, which
  the vetoes then refuse. Choosing the ten among pairs no veto refuses would recover most of
  them (built in round 2, section 5).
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

## 5. Round 2 (2026-12-15)

### 5.1 What changed

- **Neighbours among the pairs no veto refuses** (`neighbours_after_vetoes`, 3.3), for this
  department only. A categorised listing looks only in its own category; one with no category
  yet looks in every category.
- **Laptops and desktops: silence is unknown colour** (the owner's decision, section 2).
- **`chip`**, a new check: a different CPU or graphics chip model, in processors, graphics
  cards, laptops and desktops. With the neighbour change it keeps a crowded category's other
  models from filling the ten.
- **Model and suffix fixes:** a suffix written before the model ("Pro K530" / "K530 Pro"); a
  white edition named by a word (a short, conservative list: "Snow", "Ice" but not "Ice Lake",
  "Frost edition", "Frosted white", "Arctic White"); a cooler's "VRM" variant; a laptop SKU
  no longer read from a CPU model, from title words glued together ("165HZ", "DDR5") or from a
  series name the other title spells out, and a maker's name glued to its front is dropped.
- **Not changed: the price check.** The memory kit priced 4.8x apart (11,001 against 53,000
  EGP) stays refused: from the listings alone there is no telling which price is stale, and the
  check's other refusals at that ratio are mostly different products.

### 5.2 Electronics did not move

The same throwaway restore of the 2026-12-15 backup, run once with round 1's code (`main`) and
once with round 2's: the candidates, vetoes, kept pairs, groups and summary are byte-identical
(35,410 listings; 283,817 candidate pairs; 168,487 vetoed; 32,873 kept; 104,722 groups). The
neighbour change is behind the department's own option, which electronics' set does not have,
and a test pins electronics' plain ten nearest.

### 5.3 Numbers

Labels follow the rulings with the laptop and desktop exception (section 2), so development has
76 same pairs (70 without the multi-variant ones), held out 83 (73) and chained 51 (50); round
1's configuration is re-measured on the same labels. The judges' scores are unchanged: the
prompt and its versions did not move, so no pair was re-scored for development, held out or
chained.

**Which numbers are independent.** Round 2's fixes were chosen from round 1's errors on
**all three** earlier sets, held out and chained included, so none of them measures round 2
cleanly any more; they are given to compare with round 1. The **fresh set** (5.4) is the
independent check: 198 new pairs from the 2026-12-15 backup, sharing no listing with the
earlier 400, stratified by category (18 pairs in each of 11 groups) and drawn from title
neighbours, shared codes and model families; labelled by the rulings before any score was
seen, scored once, after the code was final.

| Set | Configuration | Candidate recall | Judges + vetoes P / R | End to end: right / wrong | P | R | R without multi-variant |
|---|---|---|---|---|---|---|---|
| Development | (i) today | 0.88 | 0.89 / 0.78 | 55 / 6 | 0.90 | 0.72 | 0.73 |
| | (ii) round 1 | 0.84 | 1.00 / 0.74 | 55 / 0 | 1.00 | 0.72 | 0.79 |
| | **round 2** | **0.91** | **1.00 / 0.76** | **58 / 0** | **1.00** | **0.76** | **0.83** |
| Held out (not independent) | (i) today | 0.86 | 0.94 / 0.76 | 54 / 4 | 0.93 | 0.65 | 0.68 |
| | (ii) round 1 | 0.74 | 0.98 / 0.63 | 49 / 1 | 0.98 | 0.59 | 0.67 |
| | **round 2** | **0.84** | **0.98 / 0.68** | **56 / 1** | **0.98** | **0.67** | **0.77** |
| Chained (not independent) | (i) today | 0.71 | 0.88 / 0.71 | 29 / 4 | 0.88 | 0.57 | 0.58 |
| | (ii) round 1 | 0.73 | 0.95 / 0.71 | 30 / 2 | 0.94 | 0.59 | 0.60 |
| | **round 2** | **0.94** | **1.00 / 0.75** | **37 / 0** | **1.00** | **0.73** | **0.74** |

### 5.4 The fresh set (198 pairs, 93 same; 84 without the multi-variant ones), scored once

| Configuration | Candidate recall | Judges P / R | Judges + vetoes P / R | End to end: right / wrong | P | R | R without multi-variant |
|---|---|---|---|---|---|---|---|
| (i) today | 0.83 | 0.92 / 0.76 | 0.92 / 0.73 | 62 / 6 | 0.91 | 0.67 | 0.67 |
| (ii) round 1 | 0.83 | 0.92 / 0.76 | 0.98 / 0.67 | 60 / 1 | 0.98 | 0.65 | 0.71 |
| **round 2** | **0.85** | 0.92 / 0.76 | **1.00 / 0.68** | **63 / 0** | **1.00** | **0.68** | **0.75** |

Round 1's one wrong merge here is a case's "Ice" (white) edition against the plain one, which
round 2's edition words refuse.

### 5.5 What is still wrong

Nothing below was fixed after the fresh set was scored, so its numbers stay independent.

- **Wrong merge** (held out): a power supply whose title says "White" while its maker code is
  the black one's.
- **Missed, the judges said no** (the largest loss everywhere: 16 of the fresh set's 30
  misses): short against long titles of one model ("MSI PRO B650M-B" against "Msi Pro B650M B
  Motherboard"), a model named with and without its line, an OC edition named on one side.
- **Missed, kept out by design:** 9 fresh pairs have a listing selling several options
  (ruling 3).
- **Missed, a veto** (fresh): a fan size in one title against a CPU clearance in the other
  (`size_mm`); ARGB against RGB for one product a shop names both ways; a power supply read as
  a bundle; one monitor whose listing states the wrong size and refresh rate. Held out: the
  memory kit priced 4.8x apart (5.1); a white monitor named only by its `W` model code on one
  side; two laptop SKUs that are two identifiers of one machine.
- **Missed, not a candidate:** a contact frame titled two ways; two motherboards whose model is
  written in another order ("H610M-K Prime" against "H610M PRIME-K D4"); a graphics card whose
  line and model are written in another order.

### 5.6 The department's backlog, round 2

The same 30,639 listings (1,431 kept out). Every other listing as a query now gives **218,850
candidate pairs** (839 of them only through a shared maker code or EAN). Because the ten are
chosen among pairs no veto refuses, the vetoes refuse only 569 of them, the code pairs and a
listing taken into another's ten through `mutual`. **218,281 pairs are left to score**,
against round 1's 129,539: each listing that round 1 lost to refused neighbours now gets ten
real candidates instead. At about 3,240 pairs an hour that is **about 67 hours of the desktop
GPU** (round 1: about 40). Fewer neighbours would cut it, at a cost in recall that has not
been measured. Choosing the neighbours costs CPU too: every listing as a query took about 18
minutes, against about 4 for the plain ten nearest; since the exact speed-ups of 2026-12-15
(per-category postings, each listing's facts read once, a heap instead of a sort) it takes
about 50 seconds (electronics' pass: 17 seconds, from 69), with byte-identical candidates. The
daily run queries only new and changed listings.

### 5.7 Its own pass marks: policy p3 (owner, 2026-12-15)

The owner approved computer hardware's own pass marks: **H2O 0.578 (unchanged), pplx 0.92**
(electronics stays at 0.95). Policy `p3` is `p2` plus `h2o:computer-hardware` and
`pplx:computer-hardware`, and `ACTIVE` is p3; p1 and p2 are never edited.

- **How they were chosen.** On the stored scores, no GPU: tuned on the development pairs, then
  read on the held, chained and fresh sets. A first rule (the most right merges with none wrong
  on dev) went to (0.26, 0.84) and made 3 wrong merges on held: rejected. A short list of
  conservative points was then read on every set, so **held, chained and fresh are not
  independent for the chosen point.** 0.92 is the largest step that added no wrong merge on any
  set; 0.90 adds one on chained.

  | Set (right / wrong merges) | p2 (pplx 0.95) | p3 (pplx 0.92) |
  |---|---|---|
  | development | 58 / 0 | 61 / 0 |
  | held out | 56 / 1 | 61 / 1 |
  | chained | 37 / 0 | 41 / 0 |
  | fresh | 63 / 0 | 67 / 0 |

  On the uniform sample of 2,000 backlog pairs (round 2's vetoes, before the colour words of
  2026-12-15), "same" goes from 97 to 112: about 10,600 to 12,200 of the 218,281 pairs.
- **Electronics is unchanged.** Its stages keep the keys `h2o` and `pplx`, equal in p2 and p3;
  every standing electronics decision with H2O scores (28,172 on the 2026-12-15 backup)
  replays identically under both, with and without the one-order skip.
- **The one-order skip** reads the stage's own key: computer hardware's pplx stops below 0.92,
  its H2O below the shared H2O floor (0.19, `JUDGE_FLOORS` is per model, not per department).
- **Moving `ACTIVE` re-scores and re-decides nothing:** the re-score producer reads model and
  prompt versions and listing texts, never the policy. A standing decision keeps the
  `policy_version` it was written under (p1 or p2) until it is written again for another
  reason, when it takes p3 in place. `./makhzan ai redecide --dry-run` shows what p3 would change
  on stored scores (for electronics, nothing).
- **The import** names the policy a run was approved under: `--policy p3` now (the default).

## 6. Before computer hardware is served

Prepared on 2026-12-15 (the enable-prep change): everything that assumed one department now
follows `policy.DOMAINS`, tested with computer hardware added
(`apps/ingestion/tests/test_ai_enable_computer_hardware.py`: candidates, the backlog, a worker
leasing both departments at their own prompt versions through the broker, decisions read back
per department, the audit and the import). What is done and what is left:

- [ ] **Owner approvals:** electronics' prompt text for this department (3.1), the vetoes and
  the results (sections 4 and 5). The laptop colour question (2) is decided.
- [ ] **`policy.DOMAINS`** gains `computer-hardware`; that registers its two pipelines. One pull
  request with the page's `AI_DEPARTMENTS` (below) and the docs that say "not served"; the
  runbook (section 7) is the order.
- [x] **The import takes a pipeline:** `./makhzan ai import DIR --pipeline
  match:computer-hardware` (`worker/ai_import.py`; `match`, electronics, stays the default and
  behaves as before). It refuses a pipeline that is not registered and names the right
  `--pipeline` for a line of another department's stage.
- [x] **The first daily run after the department is added** records its baseline and offers none
  of its pairs (`candidates.CandidatesTrigger`): its catalogue is the backlog's, at the backlog's
  priority, not 30,000 listings' worth of daily-priority jobs. Electronics is offered as before.
- [x] **The audit** counts a pair as audited in its own department's audit pipeline
  (`audit:computer-hardware`); it used to look only in electronics' `audit`, so each daily run
  would have offered every audited computer-hardware pair again.
- [x] **`load_catalogue`** reads the served departments when called, not when imported.
- [x] **Status and the admin page** show decisions per pipeline (they already did in `./makhzan
  ai status`; the admin page summed them) and the audit per pipeline once there are two.
- [x] **`/how-we-use-ai`** (`apps/web/lib/content/ai.ts`) has its computer-hardware text written:
  both departments, each with its own checks, and what computer hardware's checks never merge
  across. It is shown only while `AI_DEPARTMENTS` names `computer-hardware`, and a test on each
  side (`tests/how-we-use-ai-copy.test.tsx`, `test_ai_enable_computer_hardware.py`) holds
  `AI_DEPARTMENTS` equal to `policy.DOMAINS`, so neither can change alone. With electronics
  alone the page is byte for byte what it was.
- [ ] **The backlog** (about 218,000 pairs, some 67 GPU hours, 5.6), scored on the desktop GPU
  (section 7).
- [x] **On the day** (2026-12-15): the page's `updated` date and a dated go-live sentence in its "How we
  checked it" section; `docs/departments.md` §5 and §20 ("built, not served" becomes served);
  this page's status line; CLAUDE.md's "AI matching serves electronics only today".

Checked and needing nothing: the broker (leases by judge, any registered pipeline; renders each
job at its stage's prompt), the worker in `ml/makhzan_ml/worker` (it renders nothing and only
logs a prompt version hello did not announce; hello announces every registered stage), the judge
sweep and stage ordering (per registered pipeline; a pipeline that leaves the registry has its
queued jobs cancelled), the re-score trigger (skips a decision whose listing left its
department), `load_ai_same` and the regroup's AI phase (per department), `redecide` and revoking
(by the decision's own pipeline), and the admin page's review of AI merges (every deciding
pipeline, each card naming its pipeline).

## 7. Enable-day runbook: computer hardware

Nothing here runs before the owner's approvals (section 6). The AI mode is already `live`, so
a computer-hardware "same" decision takes effect at the next regroup after it is written: there
is no preview in production. The safeguard is to drain the backlog in stages and audit the first
products before the rest.

1. **The enable pull request.** `policy.DOMAINS = ("electronics", "computer-hardware")` and, in
   the same change, `AI_DEPARTMENTS` in `apps/web/lib/content/ai.ts` (CI fails if they differ),
   the page's `updated` date and a dated go-live sentence, and the docs listed in section 6 ("On
   the day"). CI green; merge.
2. **Deploy** (`make deploy` on the server, docs/DEPLOYMENT.md). Then `./makhzan ai status`
   should list the stages `match:computer-hardware.h2o`, `.pplx` and `audit:computer-hardware.h2o`
   once they have jobs, and `./makhzan ai worker list` the desktop workers (`desk-h2o`,
   `desk-pplx`; `./makhzan ai worker add` if not). The next daily `ai_candidates` records the
   department's baseline and offers none of its pairs ("first run for computer-hardware" in the
   worker's log, `baseline` in its counts); the audit starts queueing its rules-merged pairs at
   priority 10.
3. **Queue the backlog:** `./makhzan ai backlog`. Every listing of both departments is a query
   (about a minute for computer hardware's, under half a minute for electronics'); about 218,000
   computer-hardware pairs are queued in `match:computer-hardware` at priority 40, behind the
   daily pairs (60). Electronics pairs already decided or queued are not queued again.
4. **Drain it on the desktop** (docs/ai/worker.md, "Running on the desktop"): the two llama.cpp
   sidecars, two H2O workers on one sidecar and one pplx worker, connected to the production
   broker. About 3,240 pairs an hour, so about 67 hours in all. **First stage: stop after about
   three hours** (some 10,000 pairs; `docker stop`, which hands leased jobs back) and let the
   rebuild the broker queues when a worker's session ends (P16) apply what was decided.
5. **Monitor**, during and after each stage: `./makhzan ai status` (queue and nights to drain per
   pipeline and stage, dead jobs, flags such as `version_drift`, decisions per pipeline with what
   the last live regroup found: in effect, blocked and why) and the admin page's AI section;
   `make status` for the regroup and the reindex. Expect most decisions to be "not same", and a
   "same" share near the dev sets'. Stop the desktop workers on dead jobs piling up, a
   `version_drift` flag, or a "same" share far above them.
6. **Audit the first products** before the second stage: in the admin page's "Review AI merges"
   (cards naming `match:computer-hardware`), or on the site by the AI badge, read at least ten
   AI-made products in each of processors, graphics cards and monitors, every listing on each,
   against the rulings: boxed against tray (tray and MPK alike), a model suffix (14700K against
   14700KF, 4070 against 4070 SUPER), VRAM and capacity, colour, size and refresh rate, bundles.
   All right: go on (step 7). One wrong: revoke it (step 8), and decide with the owner whether
   it is a one-off or a check to fix before scoring the rest.
7. **The rest of the backlog:** restart the desktop workers and let them run until the queue is
   empty (the H2O workers exit on an empty queue). Re-audit a few products from each of the
   three categories at the end. The home server's windows lease these jobs too, at their own
   pace; the daily pairs (60) stay ahead of them.
8. **Roll back.**
   - *One wrong merge:* `./makhzan ai revoke DECISION_ID --note "why"` (or the admin page's
     Revoke): the pair splits at the next regroup and is not asked again until its text changes.
     For good: `./makhzan overrides add A B --kind never`.
   - *Stop scoring, keep what is decided:* `docker stop` the desktop workers; the jobs stay
     queued.
   - *The whole department:* revert the enable pull request (`DOMAINS` and `AI_DEPARTMENTS`
     together) and deploy. At the next regroup `load_ai_same` reads no computer-hardware
     decision (`inactive`), so every computer-hardware AI merge comes apart and the page no
     longer claims the department; the judge sweep cancels its queued jobs; its listings leave
     `ai_listing_state`. Decisions and scores are kept: enabling it again reads its standing
     decisions at once (the re-score trigger re-asks those whose text changed), and records a
     new baseline.

**A preview on a local copy instead** (P4, as electronics' backlog was in November): restore a
production backup on the desktop with the enable change, run the broker there
(`broker_url = "http://127.0.0.1:<port>/ai/v1"`, docs/ai/worker.md), `make ai ARGS=backlog`,
drain it, and review with `make regroup-dry-run ARGS=--ai`. Pushing the result to production
needs its scores as `scores-*.jsonl` for `./makhzan ai import DIR --pipeline
match:computer-hardware`; no command exports a broker's stored scores in that format yet (the
November backlog wrote them from its own driver), so this path needs that export first, or
serves as a preview only before the live run above.
