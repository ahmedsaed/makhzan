# How search ranks results

This page explains what a search on makhzan reads and how it orders what it finds, from the
index settings to the category intent. The code lives in
`packages/schemas/makhzan_schemas/search.py` (index settings, shared by the API and the
ingestion worker) and `apps/api/app/search.py` (the query). The website and the MCP
`search_products` tool both go through the API, so they rank the same way.

## 1. What a search reads

Each product in the Meilisearch index is one document. A search reads these fields, in this
order of trust:

| Order | Field                                  | What it is                                                                  |
| ----- | -------------------------------------- | --------------------------------------------------------------------------- |
| 1     | `part_number`                          | The product's part number. Read only for part-number queries (below).       |
| 2     | `search_title_en`, `search_title_ar`   | The product's title, with its quantities' canonical words appended (§6).    |
| 3     | `member_titles_en`, `member_titles_ar` | The titles of the other shops' listings grouped into the product, likewise. |
| 4     | `category_name`, `category_name_ar`    | The name of the product's category in English and Arabic.                   |
| 5     | `brand`, `member_brands`               | The brand, the product's and its listings'.                                 |
| 6     | `member_part_numbers`                  | The listings' part numbers. Read only for part-number queries.              |

**Part-number queries and word queries search different fields.** A query shaped like a
part number (`looks_like_identifier`: "LM358", "6204-2RS") searches every field, part numbers
first. A word query ("lipo battery") skips the part-number fields, so a number buried in a
part number can't outrank a title.

**Category names make Arabic work.** Most titles are English. Every category has an Arabic
name, so "رولمان بلي" (ball bearings) finds the bearings through their category's name even
though no title contains those words. Category names rank after every title, so a product
whose title matches still comes before one that matches only by category.

**Specs and descriptions are stored but not searched.** Both were measured (#135): they
cost more top-3 results than they won and doubled the index. A long description that
happens to contain the query's words close together outranked a title that names the
product.

## 2. How results are ordered

Meilisearch applies its ranking rules in turn; each one only breaks the ties the rules
before it left:

1. **words**: results matching more of the query's words come first.
2. **sort**: the order the visitor chose (price, most shops, recently checked), if any.
3. **typo**: fewer typos first.
4. **proximity**: the query's words closer together first.
5. **attribute**: a match in a field higher in the table above first.
6. **exactness**: exact words before prefixes.

**Sort comes second on purpose** (#130). With Meilisearch's default order it came fifth and
barely acted: "propeller 1045", cheapest first, came back 230, 23, 25, 53.79, 10, 15. Now the
results matching every word come first in price order, then those matching fewer, also in
price order. A product's price for sorting is its lowest priced offer. A "price on request"
offer is left out of that, and a product with no priced offer sorts last both ways.

Under "Best match" (no sort), a **category intent** can then reorder the top results, as
described next.

## 3. Category intent

**The problem.** Meilisearch only sees words. For "lipo battery" it put "Lipo Battery
Charging Cable 30cm" first: its title holds both words, side by side, near the start. The
real battery is titled "Lithium Polymer Battery 11.1V 2200mAh 25C". A person knows the query
asks for a battery and the cable is an accessory. The category intent gives search that
judgement, by reading which category the query's matches fall in.

**It boosts, never filters.** Products of the intended category move up; nothing is hidden,
and the totals, filters and paging stay exactly those of the normal search.

### How it works, step by step

**1. Two questions in one request.** For a word query under "Best match", the API sends
Meilisearch two queries in one multi-search request:

- the normal search, exactly as without intent;
- a counting query: of the products matching **every** word of the query (the _strong
  matches_, `matchingStrategy: "all"`), how many fall in each category and group?

Both come back in one round trip.

**2. Decide whether there is a clear intent** (`infer_intent`). From the counts:

- At least **8** strong matches are needed. Fewer is a coincidence, not a pattern.
- One category, or one group of categories, must hold **more than two thirds** of them. If
  several qualify, the most specific wins: a category over its group, a group over its
  department.
- Otherwise there is no intent, and the results are exactly the normal search's.

**3. Move the intended category's strong matches forward,** within limits:

- They come only from the **first 40** results of the normal order, and at most **10**
  move.
- A product only passes products that Meilisearch ranks **equal or worse on `words` and
  `typo`**. In effect, intent is a ranking rule slotted between `typo` and `proximity`: it
  beats "both words side by side in the title", but an exact "608ZZ" never falls behind a
  "609ZZ" matched with a typo.
- A product that matches **exactly, and only through its category's name**, does not move
  (`_movable`). Otherwise "drone" would match the whole of Drones & RC by name and lift a
  propeller above "Brushless Motor for Drone". A product matched through its category's
  name **with typos** does move: that is how the Arabic "منشار" (saw) reaches the saws,
  whose category is "مناشير".
- Everything else keeps its order behind the moved products.

**4. Totals, facets and paging stay the normal search's.** The result count and the
category counts are unchanged. Pages join into one order, so page 2 continues where page 1
stopped, with nothing repeated or skipped. A page that starts past result 40 is one plain
search, identical to search without intent.

The response says which category was inferred, in `category_intent` (null when none), which
is the first thing to look at when a result looks odd.

### Worked example: "lipo battery"

Most products matching both "lipo" and "battery" are in Batteries & Chargers, so that is the
intent. The batteries that match both words move ahead of the charging cable, which is
filed in another category; the cable stays in the results, lower down.

### When it does nothing

- **Part-number queries** (`looks_like_identifier`): a part number already points at one
  product.
- **Any chosen sort**: price, most shops and recently checked keep exactly the order they
  promise.
- **A search already narrowed** to a category or department: the visitor has said what they
  want.
- **An empty query**, and the MCP tool's count-only fallback search.
- **No clear majority**, or fewer than 8 strong matches.

### The numbers, and why

| Setting              | Value         | Why                                                                                                                                                                                                               |
| -------------------- | ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `INTENT_SHARE`       | more than 2/3 | At 1/2 and 0.6, "propeller" read as Motors (64% of its in-stock matches; that category holds both motors and propellers) and put a motor with propellers in its top 3. From 0.65 to 0.7 the scores were the same. |
| `INTENT_MIN_MATCHES` | 8             | At 3, "flight controller" read as Gamepads: 5 of its 7 strong matches were flight-simulator joysticks, and they passed the Pixhawk. From 8, no other query changed.                                               |
| `INTENT_BOOST`       | 10            | Fewer than 3 would leave "lipo battery"'s cable in the top 3. 10 scored the same top 3 as 5, with fuller first pages.                                                                                             |
| `INTENT_WINDOW`      | 40            | 24, 40 and 80 scored the same; 40 keeps the reordering inside the first pages.                                                                                                                                    |

All four were tuned with `make search-quality` on the 2026-11-26 and 2026-12-09 catalogues.
Change them the same way (section 5).

### What it measured (2026-12-09 catalogue, 178 judged queries)

|                               | Right answer in top 3 | MRR           | Queries with a wrong item in top 3 |
| ----------------------------- | --------------------- | ------------- | ---------------------------------- |
| All products                  | 87.6% → 92.7%         | 0.932 → 0.970 | 7 → 5                              |
| In stock (the site's default) | 82.6% → 86.0%         | 0.924 → 0.945 | 10 → 8                             |

21 queries improved in each view; for example, raspberry pi, arduino, angle grinder, 5mm led,
relay module and زرادية (pliers) gained a right answer in their top 3. Two got worse:
"bosch drill" (in stock, the drill falls behind drill bits) and "18650 battery" (a second
battery holder enters its top 3). The cost is one extra Meilisearch query per word search,
in the same request: about 3 ms at the median, measured locally.

### Its limits

- **It only reorders products that share the query's words.** "4s lipo" can't find packs
  titled "Lithium Polymer 14.8V 4S", and "flight controller" can't find a board titled only
  "Pixhawk". Meaning-based (hybrid) search was measured on 2026-12-10 and did not fix those
  either; it helped mainly Arabic and was parked for its memory cost
  (docs/decisions/0006-hybrid-search-parked.md).
- **It follows the catalogue's majority.** "bosch drill" matches mostly drill bits, so the
  bits move up, though the person may have meant the drill.
- **It trusts the categories.** A misfiled product is boosted in the wrong place, and a
  category still filling up (Drones & RC while shops are re-crawled) can't dominate. Wrong
  categories are fixed in the crosswalks, and per-listing overrides are tracked in #44.

## 4. Filters are not ranking

In stock, Checked recently, the price range, 2+ shops, the shop, the department and the
category are filters: they decide which products are in the results, not their order.
The site shows in-stock, recently checked products by default, in every condition. Condition
(`condition`: new, used, refurbished, open box) is a filter like the others:
a comma-separated list of the ones to show. `condition=new`, sent as `condition NOT IN [used, refurbished, open_box]` also matches a document
indexed before the field existed. A listing is not
new only where its shop says so (its crosswalk's `[condition]`). Listings of
different conditions are never one product (docs/decisions/0007-listing-condition.md),
so a used price never sorts as a new product's.

## 5. Changing how search ranks

Measure every ranking change before shipping it:

1. The judged queries are in `apps/api/search_quality/queries.toml`: about 180 real queries
   (generic, part number, spec, brand, Arabic, typos), each with the products that should
   or must not come first. They are drafts until the owner confirms them (`status`).
2. `make search-quality API=...` runs them against an API and reports, per query and
   overall, success@3, success@10, MRR, P@10 and "must not be top" violations. `--json`
   saves a run and `--compare` diffs two. See docs/DEV.md §5.
3. Run it before and after on the same catalogue: a local index built from a fresh
   production dump (`make db-pull`), never production itself.
4. Ship when success@3 and MRR go up and no query gets clearly worse, and explain each loss.

CI never runs the harness against production; it tests the scoring and the query file only.

## 6. Spec normalisation

Shops write the same value many ways: "100uF", "100 µF", "100 uF"; "10KΩ", "10k ohm",
"10000 Ω"; "1/4W" and "0.25W"; "2.2Ah" and "2200mAh". Meilisearch matches words, so each
spelling only finds itself. `makhzan_schemas/spec_norm.py` rewrites every quantity it reads
into **canonical words**, by fixed rules, in the index and in the query, so the two meet.

### How it works

**A quantity is two words: its number and its unit.** The number carries the largest
metric prefix that keeps it a whole number, in SPICE's letters (`g`, `meg`, `k`, none, `m`,
`u`, `n`, `p`); the unit is its name.

| Written                        | Canonical                                                        |
| ------------------------------ | ---------------------------------------------------------------- |
| 10KΩ, 10Kohm, 10K Ohm, 10000 Ω | `10k ohm`                                                        |
| 100µF, 100uF, 100 uF           | `100u farad`                                                     |
| 0.1uF, 100nF                   | `100n farad`                                                     |
| 2.2Ah, 2200mAh                 | `2200m ah`                                                       |
| 14.8V                          | `14800m volt`                                                    |
| 1/4W, 0.25W, 250mW             | `250m watt`                                                      |
| 1,5V (a decimal comma)         | `1500m volt`                                                     |
| 80cm, 0.8m                     | `800 mm` (lengths stay in millimetres, as the trade writes them) |

There is never a dot in a word: Meilisearch splits words at one ("14.8v" is "14" and "8v").
The unit table is `values.UNITS`, the one the grouping reads (`spec_norm` adds mW, the
henry's spellings and a few ohm spellings on top, without changing it).

A few notations are also written one way: AWG either side of the number (`22 awg`), metric
threads (M8x20 is `m8 20 mm`), motor KV (`1000kv`, one word: the one exception to
"number, then unit". KV is rpm per volt, takes no prefix and is not a kilovolt, and written
as two words its bare `1000` matched every 1000 V meter and plier, which halved "1000kv
brushless motor"'s relevant top 10), sizes (16×2 is `16x2`, 10x4.5 is `10x4p5`), and battery chemistries
by their standard designation, a closed set (Lithium Polymer and Li-Po are `lipo`; `liion`,
`lifepo4`, `nimh`).

**In the index** the canonical words are appended to each title (`augment`), into
`search_title_en`/`search_title_ar` (searched in place of the titles, which are still
shown as the shops wrote them) and into the member titles. Appended, so no original word
moves: a query with no quantity in it ranks exactly as before. **In the query** each
quantity is replaced by its canonical words (`normalize_query`), so "100uf 25v" searches
"100u farad 25 volt". A part-number query (`looks_like_identifier`) is never rewritten:
"3V3" in "TTL-232R-3V3" is a code.

### Global, with two rules that need context

Every rule applies to every title in every department; none depends on a category or a
list of product words. Two rules derive a value the text implies, and only when the text
says what makes it true:

- **Cell count and voltage.** A battery's series cell count and its nominal voltage imply
  each other (14.8 V LiPo is `4s`; a 4S LiPo is `14800m volt`), only when the title names a
  chemistry **and** a capacity. A "4S BMS" or a charger names no capacity, and a power bank's
  "15V" output is no whole number of cells.
- **Propeller size and code.** A propeller's size and its four-digit code imply each other
  (10x4.5 is `1045`, and "Propeller 1045" is `10x4p5`, so a bare "10x4.5" finds it), only
  when the title says prop or propeller. With "propeller" in the query, "10x4.5" is
  searched as `1045`.

### What it deliberately doesn't do

- **It never invents a unit.** A bare "10K" is a number with a prefix and stays `10k`: no
  ohm is added, and a "4K monitor" stays `4k`. Only a code that states its unit by
  convention gets one: a resistor's RKM code (IEC 60062: 4K7, 2R2, 1M5 are `4700 ohm`,
  `2200m ohm`, `1500k ohm`) and a voltage written the same way (3V3 is `3300m volt`).
- **No inches, no horsepower.** A 1/2" drive, a 10" propeller and a 0.96" display are
  nominal sizes, not measurements to convert.
- **No bare "g" for grams.** In a title a G after a number is more often something else:
  "4G", "2.5G LAN", a model number's "-20G". Grams spelled out ("300 gram", "500 gm") and
  kilograms ("40 kg") are read; "500g" is left as written. The grouping still reads "500g"
  as grams (`values.UNITS` is unchanged): this is search's choice only.
- **No ranges of values.** "9-42V" is indexed as its stated ends (`42 volt`; the low end
  too only when it carries its own unit), not as every voltage between.
- **No specs, no descriptions.** Only titles. Indexing the listings' specs' values was
  measured and added noise with no gain, as specs and descriptions did before (§1).
- **No synonyms.** "Electrolytic" is not "cap"; that is a different problem.

### What it measured (2026-12-09 catalogue, 184 judged queries)

| No filter                 | s@3   | s@10  | MRR   | P@10  |
| ------------------------- | ----- | ----- | ----- | ----- |
| Before                    | 0.924 | 0.989 | 0.975 | 0.841 |
| After                     | 0.935 | 0.995 | 0.981 | 0.844 |
| Spec queries (31), before | 0.871 | 0.968 | 0.923 | 0.774 |
| Spec queries (31), after  | 0.935 | 1.000 | 0.956 | 0.790 |

Part-number queries' top 10s are unchanged. "4s lipo" goes from no relevant result in
the top 10 to the 4S packs second; "3s lipo", "2200mah lipo", "lcd 16x2" and "22awg wire"
improve.

**A known trade-off: number and unit are separate words.** That is what lets "0.1uF" meet
"100nF" and "1/4W" meet "0.25W", but a number then matches whatever unit follows it, so
proximity, not the word itself, has to keep "5 amp" together. "12v 5a power supply" lost
two relevant results in its top 10 to a "12V 450mA 5W" module (its `5` and its `amp`
both match), and "12v relay" lost one. Accepted: the first results are still right.

In stock only, "lipo charger"
shows one more battery among chargers. The index grows about 12% (434 to 487 MB) and a full reindex
takes 8 to 10 seconds longer (about 35 s to 44 s); query latency is unchanged within noise (the rewrite takes ~6 µs).
