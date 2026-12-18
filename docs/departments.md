# Departments: what applies to each

This page lists, for each of makhzan's 18 departments, which features apply to it, from
crawling to the product page. A department is what the code calls a **domain**: one
`DomainProfile` in `packages/schemas/makhzan_schemas/domains/`, registered in
`domains/__init__.py`. Everything here was read from the code on 2026-12-11 (the taxonomy
again on 2026-12-13, after its tidy-up). Where the code
and a document disagree, the code is described and the disagreement is listed at the end
("Discrepancies found").

Section 1 covers what applies to **every** department. The department sections (2–19) list
only what differs or is worth knowing. Section 20 is a matrix of departments against features.

Shop counts ("shops that map into it") come from the private configuration (`makhzan-config`,
its `main` branch on 2026-12-11). Each one is the number of shops whose crosswalk maps at least
one category into the department. The private configuration holds each shop's settings; this
page does not repeat them.

## At a glance

| Department (slug) | Name | Arabic name | Groups | Leaf categories | Default department of | Shops that map into it |
|---|---|---|---|---|---|---|
| `electronics` | Electronics | إلكترونيات | 8 | 37 | 9 shops | 11 |
| `tools` | Tools & Equipment | أدوات ومعدات | 5 | 31 | 4 shops | 15 |
| `electrical` | Electrical & Control | الكهرباء والتحكّم | 9 | 30 | 2 shops | 9 |
| `computer-hardware` | Computer Hardware | مكونات وأجهزة الكمبيوتر | 7 | 32 | 7 shops | 7 |
| `safety` | Safety & Protection | السلامة والوقاية | 2 | 15 | 2 shops | 7 |
| `seals-bearings` | Seals & Bearings | منتجات الإحكام والرولمان | 3 | 14 | none | 1 |
| `chemicals` | Chemicals & Lubricants | الكيماويات والزيوت | 3 | 9 | none | 7 |
| `photography` | Photography & Video | التصوير والفيديو | 2 | 3 | none | 1 |
| `automotive` | Automotive | السيارات | 2 | 5 | none | 3 |
| `cleaning` | Cleaning Equipment | معدات النظافة | 2 | 3 | none | 4 |
| `garden` | Garden & Outdoor | الحدائق والمساحات الخارجية | 1 | 3 | none | 3 |
| `machinery` | Industrial Machinery | المعدات الصناعية | 3 | 9 | none | 11 |
| `materials` | Industrial Materials | الخامات الصناعية | 2 | 6 | none | 4 |
| `piping` | Piping & Fluid Systems | المواسير وأنظمة السوائل | 3 | 6 | none | 2 |
| `rigging` | Lifting & Rigging | الرفع والتحميل | 1 | 2 | none | 3 |
| `security` | Security & Access | الأمن والتحكّم في الدخول | 3 | 5 | none | 6 |
| `timber` | Timber & Wood | الأخشاب | 2 | 9 | none | 1 |
| `welding` | Welding & Cutting | اللحام والقطع | 3 | 6 | none | 3 |

In total, 61 groups and 226 leaf categories (75 and 299 before the tidy-up of
2026-12-13, which merged thin leaves into a sibling; see the CHANGELOG). Each leaf is the target of at least one
shop's crosswalk.

---

## 1. What applies to every department

### 1.1 Taxonomy

- **Two levels.** Each profile's `taxonomy` lists `(slug, name_en, name_ar, parent)`. A node
  with no parent is a browse **group**. A node with a parent is a **leaf**. Products are filed
  only on leaves (`domains/base.py`, `TaxonomyNode`).
- **Every node has an Arabic name.** It is seeded into the `categories` table with the English
  name (`apps/ingestion/worker/categorize.py`, `seed_categories`/`_write_taxonomy`) and is
  searched (1.5).
- **A slug is unique only within its department.** A category is identified by its
  `ref` = `domain:slug` everywhere (`makhzan_schemas/search.py`, `category_ref`). Five slugs
  exist in more than one department: `displays` (computer-hardware, electronics),
  `power-supplies` (computer-hardware, electrical, electronics), `lighting` (electrical,
  photography), `hand-tools` and `measurement` (electronics, tools).

### 1.2 Shops and crawling

Crawling is configured **per shop, never per department**. A shop's listings can land in
several departments. The marketplace's crosswalk alone maps into 16 of the 18 departments.
The features below therefore apply to a department only through the shops that sell in it.

| Adapter kind | How it partitions | Categories are… | Product-page details | Short-page stop |
|---|---|---|---|---|
| WooCommerce (`worker/sources/woocommerce.py`) | by stock status | a tag cloud (not authoritative) | no | yes |
| WooCommerce, HTML (`woocommerce_html.py`) | the shop archive, one partition | a tag cloud (not authoritative) | yes | yes |
| Shopify (`shopify.py`) | one feed | `product_type`, optionally collections and tags (tag cloud) | no | yes |
| Odoo (`odoo.py`) | by leaf category, plus a whole-shop pass | authoritative when browsed by category | yes | yes |
| Wix Stores (`wix.py`) | by gallery page, plus a sitemap check | a tag cloud (`authoritative_categories = False`) | yes | no |
| OpenCart / Journal 3 (`opencart.py`) | by leaf category, plus "All Products" | authoritative when browsed by category | yes | yes |
| Bespoke (the marketplace, in the private configuration) | by category | authoritative | yes | n/a |

The general features, all per shop (CLAUDE.md, "How ingestion works"):

- **Page budgets.** `max_pages_per_run`, `max_partitions_per_run`, `target_cycle_days` and
  `max_requests_per_run` spread a cycle over daily runs.
- **The details stage** (`worker/details.py`) reads descriptions, specs, documents and photos
  from product pages, for shops with `details = { enabled = true }`. Only adapters with
  `fetch_details` accept it. A product page shows specs and documents when its shop's
  adapter reads them, whatever the department.
- **The short-page stop** (`worker/sources/short_page.py`) is `"shadow"` by default and set
  `"live"` per shop.
- **Pausing** (`worker/pause.py`), **`listed = false`** (crawl without showing) and
  **`ai_matching = false`** (keep a shop out of AI matching) are per shop.
- **What is not stored:** services and placeholders (`normalize.not_a_product`),
  `skip_categories` (Shopify and WooCommerce only), and `skip_titles` (whole titles, any
  adapter: a shop's PC configurator pages).
- **Products a WooCommerce shop files under nothing:** `type_categories` maps a product type
  to the category name it is read as filed under, for the crosswalk to map (PC builds are
  `composite` products that can arrive with no category). A category the shop names wins.
- **Condition:** the crosswalk's `[condition]` marks used, refurbished and open-box
  stock, which is listed as its own products and hidden from search by default
  (decision 0007). Any department. Only where the shop exposes it: an attribute, a
  category or a whole-shop default, and title words only for a shop that opts in
  (`title_words = true`).
- **What is not a price:** `placeholder_prices` stores an amount a shop shows instead of a
  price as no price.
- **Price breaks and fits:** WooCommerce's `price_breaks` reads quantity-break prices, and
  `compatibility_from_titles` (`worker/compatibility.py`) reads what a spare part fits.
  Both are for display only.

### 1.3 Classification

The order is fixed in `apps/ingestion/worker/pipeline.py` (the item step, around lines 482–579):

1. **The crosswalk is always tried first** (`adapter.category_for`). It maps the shop's own
   category name to a `domain:slug` ref (`domains/crosswalks/__init__.py`, `Crosswalk`), so
   the crosswalk decides the **department** as well as the category. Names are matched after
   `normalize_category_name` folds dashes, quotes, `×`, whitespace and case.
   **Then the crosswalk's title rules, if the category has any** (`title_rules`,
   `SourceAdapter.refine_by_title`). A shop category that holds more than its majority
   kind keeps its majority mapping, and its rules send the rest to their own leaf by
   title: an ordered list of `{ to = "domain:slug", match = [keywords] }`, the first
   match winning, in the profiles' keyword grammar (`domains/base.py`,
   `compile_keywords`). They read only listings the crosswalk filed under that category
   (any of the listing's names that maps to the chosen category and carries rules), so
   a rule is a fact about one shop category, not a guess across the catalogue. A title
   no rule matches keeps the mapping. Rules can point into any department.
2. **On a miss, an authoritative source stops.** A source browsed by category (Odoo,
   OpenCart, the marketplace) leaves the listing's category as it is, or uncategorized. It
   never guesses (CLAUDE.md, "On an authoritative source, only a mapped category knows").
3. **On a miss, a tag-cloud source guesses** (WooCommerce, Shopify, Wix). It runs keyword
   inference (`DomainProfile.resolve_category_slug`, `domains/base.py:121`), which reads the
   shop's tags first and then the title. **Inference runs only under the shop's default
   department** (`Supplier.domain`, default `electronics`: `worker/sources/base.py:335`). A
   profile's keyword rules therefore work only for shops whose default department it is.
   **Only electronics (46 rules) and safety (1 rule) have any.** In the other 16 departments a
   crosswalk miss stays uncategorized.
4. **An uncategorized listing takes the shop's default department.**

Other rules that apply everywhere:

- **`ignore`** names categories that are deliberately unmapped (brand tags, sales, "new
  arrivals").
- **`prefer`** ranks mapped categories when a listing carries several (`Crosswalk.prefer`).
- **Shops that file a product under several categories** (Odoo, Wix, OpenCart) choose one by
  `worker/categories_seen.py`, `choose` (CLAUDE.md, "A product filed under several categories
  gets one").
- **A mixed category is mapped, not ignored** (owner, 2026-12-09; CLAUDE.md). A shop category
  holding several kinds of product is mapped to the makhzan category most of them belong to.
  The minority is sent to its own leaf by that category's title rules (step 1, issue #44,
  2026-12-14); what no rule catches waits for per-listing category overrides. That rule is
  applied in the crosswalks, so it holds in every department.
- **No AI categorization.** AI matching only decides whether two listings are the same
  product; categories come from crosswalks and rules alone (`docs/DOMAIN_GENERALIZATION.md`,
  non-goals).

### 1.4 Identifiers and grouping

- **Identifier rules belong to the profile** (`identifier_rules`, `makhzan_schemas/identifiers.py`).
  They are tried in order, and the first that answers wins
  (`DomainProfile.title_identifier`).
- **Shop-stated fallback.** Where `shop_stated_identifiers` is on, a shop's stated
  `mfr_part_number` or "Model" spec stands in when the title names nothing
  (`identifier_candidates`, `domains/base.py:104`).
- **Opted-in SKUs work in any department.** A shop opted in with `sku_is_part_number`
  (Shopify, Odoo) or `model_is_part_number` (OpenCart) has its SKU used *instead of* the title
  rules (`grouping.assign_identifiers`, `grouping.py:1127`). This works even in a department
  with no rules (CLAUDE.md, "Suppliers do publish SKUs").
- **Model codes are family-checked.** A code that one shop lists under titles that differ is
  dropped as an identity (`assign_identifiers`).
- **Keys are scoped to the department.** A key is `mpn:<domain>:<ID>`; electronics keys stay
  bare (`mpn:<ID>`) (`grouping.identity_key`, `grouping.py:90`). Two listings in different
  departments never share a key.
- **A shared identifier is evidence, not proof** (`grouping._subcluster`). Titles must agree
  (Jaccard over `cluster_threshold`, 0.34 in every profile). Then the vetoes apply:
  - the same shop never merges;
  - stated values differ (`makhzan_schemas/values.py`, pack counts included: a 3-pack is
    not one);
  - stated form differs (only where the profile has `form_markers`);
  - prices are too far apart (`merge_price_ratio`, 4.0 in every profile).

  A person's rulings (`grouping_overrides`) outrank all of these.
- **AI matching serves electronics and computer hardware** (since 2026-12-15).
  `policy.DOMAINS = ("electronics", "computer-hardware")`
  (`makhzan_schemas/ai/policy.py`, `DOMAINS`). The candidate producers (`ai/candidates.py`) and
  the regroup's AI phase (`ai/decisions.py`, `grouping._ai_phase`) read nothing outside it.
  A listing that moves out of electronics takes its AI merge apart at the next regroup.
  Prompts, vetoes and pipelines are per department (`ai/prompts.py`, `ai/vetoes.py`,
  `docs/ai/departments.md`): a department without its own uses electronics', and a decision
  acts only while both listings are in its pipeline's department.
- **Variant families are not built.** Grouping a product sold in several colours or
  materials is in the AI plan (`docs/ROADMAP.md`, "Grouping by material"; `docs/ai/research.md`,
  D8).
- **Pack size and units are not parsed** (`docs/decisions/0002-pack-size-and-units.md`, still
  deferred). `Listing.unit` has no writer, and there is no per-unit price. Offers are compared
  by the **price of one as each shop publishes it** (`makhzan_schemas/pricing.py`,
  `unit_price`). The value veto keeps a stated pack apart from a single unit.

### 1.5 Search

How search ranks is explained in [search.md](search.md). What matters per department:

- **One index, across departments.** The department is a facet and a filter (`domain`), never
  a partition (`makhzan_schemas/search.py`, `FILTERABLE_ATTRIBUTES`, `FACET_ATTRIBUTES`).
- **The searched fields are the same for every department.** They follow the default
  profile's (electronics) order, so `part_number` ranks first (`SEARCHABLE_ATTRIBUTES`,
  `search.py:129`). The other profiles' `search_attributes` are not read: Meilisearch settings
  apply to the whole index.
- **Part-number queries use every department's rules.** `looks_like_identifier`
  (`search.py:202`) asks every profile's identifier rules. A query such as "6204-2RS"
  (seals-bearings) or "ASR-6014" (tools) is treated as a part number wherever it is typed.
  Products only *have* part numbers where a department's rules, a stated fallback or an
  opted-in SKU produced one.
- **Arabic queries find products through category names.** Every category's Arabic name is
  searched (`category_name_ar`), so an Arabic query finds English-titled products in any
  department.
- **Category intent** (`apps/api/app/search.py`, `infer_intent`, `_intent_applies`) picks a
  leaf or a group, never a department. It is off when the search is already narrowed to a
  department or category.
- **Judged queries** in `apps/api/search_quality/queries.toml` are tagged by department. That
  is where `make search-quality` reports per-department scores (counts in each section below).

### 1.6 Site and MCP

- **The same pages for every department.** `/departments`, `/departments/{department}` and
  `/departments/{department}/{category}` use one template
  (`apps/web/app/(site)/departments/_components/department-browse.tsx`). They show the tree, the
  products and the same filters: in stock, checked recently, price, 2+ shops, shop. No
  department has filters, spec columns or a layout of its own.
- **Department names on the site are derived from the slug** (`apps/web/lib/departments.ts`,
  `departmentLabel`: "seals-bearings" → "Seals & Bearings"). Only `computer-hardware` has a
  fixed label. The MCP uses the profile's `name_en` instead (see Discrepancies).
- **Icons and colours.** Every department and every category has a drawn icon
  (`apps/web/components/category-icon-sets/`). Seven departments have their own colour in a
  shop's department bar: tools, electronics, computer-hardware, electrical, security, safety
  and chemicals. The rest share a grey (`apps/web/lib/department-colors.ts`).
- **Similar products** are other products in the same leaf. An uncategorized product falls
  back to its department (`apps/api/app/routers/products.py`, `similar`).
- **Home page shelves** take departments in turn by ISO week. A leaf qualifies only when at
  least `SHELF_MIN_SHOPS` (3) shops offer it in stock (`apps/api/app/home.py`). A department
  whose categories are sold by fewer shops never gets a shelf.
- **The identifier label is not shown.** Each profile defines `identifier_label_en`/`_ar`
  ("Part number", "Model", "Reference"…), but nothing reads them. The product page always
  says "Part number" (`apps/web/app/(site)/products/[id]/page.tsx`).
- **MCP.** `search_products` takes `department`, one of every profile's slugs
  (`apps/api/app/mcp/server.py:69`, `DEPARTMENTS`). `list_categories` lists departments that
  have products, with counts rolled up the tree (`_category_list`). Both go through the same
  router as the site, so every rule above applies unchanged.

### 1.7 Leaf boundaries: one leaf per kind of product

Cross-department matching is off, so the same product filed in two departments never
groups, and a category page then shows only some of the shops that sell it. Every shop's
crosswalk therefore sends **one kind of product to one leaf**, whatever the shop calls it and
whichever department the shop mostly sells. These are the boundaries that were in doubt
(consistency pass of 2026-12-13, issue #44). Each is where most shops already filed the kind,
so a crosswalk author follows the majority rather than the shop's own word. A shop category
that holds several kinds is still mapped to its majority kind (section 1.3); its title rules
send the rest to the leaves below, and what they miss waits for per-listing overrides.

**Boards, chips and modules (electronics)**

- A bare microcontroller chip (ATmega, PIC, AT89, STM32 in a package) is `ics`. A board
  that carries one (Arduino, Pi, Pico, shields, HATs, their cases and accessories) is
  `dev-boards`.
- Anything that senses, in any package (sensor IC, breakout or module), is `sensors`.
- A bare radio module (ESP-01, WROOM, nRF24, HC-05, LoRa, GSM, GPS, RFID, antennas) is
  `wireless`. A USB development board built on one (NodeMCU, ESP32 DevKit) is `dev-boards`.
- Other function boards (motor drivers, speed controllers, converters, RTC, SD, USB-TTL,
  programmers) are `modules`. A relay module is `switches-relays`. Solenoids and linear
  actuators are `servos` ("Servos & Actuators").

**Motion hardware and printer parts (electronics)**

- `mechanical` is motion and build hardware that is not specific to one machine: belts,
  pulleys, couplers, lead screws, shafts, rails, linear bearings, V-slot and wheels, and
  fasteners, spacers, standoffs and magnets.
- `printer-parts` is what only a printer or a CNC uses: nozzles, hotends, extruders, beds,
  printer boards and displays, spindle collets.
- Wire for building circuits (hook-up, jumper, ribbon, FFC, crocodile leads) is
  `prototyping-supplies`; heat shrink and cable ties are `accessories`; computer and AV
  cables (HDMI, video adapters, hubs) are `computer-hardware:cables-adapters`.

**Bearings (owner, 2026-12-13)**

- A rotary bearing (608ZZ, 6000 series, thrust, flange units) is `seals-bearings:bearings`,
  where the marketplace's bearings are. There its designation is read as an identifier, so
  the same bearing groups across shops.
- A linear bearing (LM, SCS, SBR) is `electronics:mechanical`, with the rails and shafts it
  rides on. Every shop already files it there.
- A shop tag that holds both kinds goes to its majority.

**Measurement**

- Meters and electrical testers (multimeters, clamp meters, oscilloscopes, insulation and
  earth testers, thermometers and IR thermometers, thermal cameras, environmental, sound,
  light and vibration meters, tachometers) are `electronics:measurement`, at tool shops too
  (owner, 2026-12-13).
- `tools:test-instruments` keeps detectors and trade testers: wall scanners, voltage-tester
  screwdrivers and pens, gas detectors, moisture meters, pressure and tyre gauges.
- Laser distance meters are `tools:measurement-other`; laser levels are
  `tools:levels-squares` (owner, 2026-12-07). Calipers are `tools:precision-measure`.

**Power supplies**

- DIN-rail supplies and control transformers are `electrical:power-supplies`.
- Enclosed and open-frame SMPS, adapters, DC-DC converters and inverters are
  `electronics:power-supplies`.
- Lithium charger and power-bank boards are `electronics:batteries`. A bare IGBT, thyristor
  or diode module is `electronics:transistors` or `electronics:diodes`, even when a shop
  calls it a "power module".
- LED drivers are `electrical:lighting-control-gear`; a UPS is `electrical:ups`.

**Hand tools and soldering**

- Hand tools are filed by product, not by shop (owner, 2026-12-13). Tools made for
  electronics work (tweezers, precision screwdrivers, fine-wire strippers and flush cutters,
  desoldering and PCB tools) are `electronics:hand-tools`. General pliers, screwdrivers, hex
  keys, wrenches and crimpers are the `tools` hand-tool leaves, at electronics shops too. A
  shop tag that holds both goes to its majority.
- Soldering irons, stations, solder and flux are `electronics:soldering` at every shop.
  `tools:welding-tools` keeps pipe-fusion welders; arc, MIG and TIG machines are
  `welding:welding-machines`.

**Impact wrenches (owner, 2026-12-16)**

- A powered impact wrench is a power tool, never a hand wrench. Electric and cordless ones
  are `tools:drills` ("Drills & Drivers"), with impact drivers; air ones are
  `tools:air-tools`. Impact sockets are `tools:sockets-drivers`.

**Tool accessories**

- Blades and cutting discs cut: `tools:blades-discs`. Abrasives grind, sand and finish
  (grinding, flap, fibre and sanding discs, wire wheels and brushes, files, stones):
  `tools:abrasives`.
- Anything a drill, driver or router holds and cuts or drives with (drill bits, hole saws,
  router and end-mill bits, screwdriver bits) is `tools:drill-bits`. What holds the bit
  (collets, chucks, chuck keys, adapters) is `tools:consumables-other`; a CNC spindle's
  collets are `electronics:printer-parts`.
- Component organisers, storage boxes and toolboxes are `tools:tool-storage`. A project
  enclosure is `electronics:accessories`.
- Push-in air fittings, air cylinders and valves are `tools:pneumatic-accessories`.

**Computer storage**

- An external or portable drive (external SSD, portable HDD, drive enclosure) is
  `computer-hardware:external-storage`; an internal SSD is `ssds`; memory cards and flash
  drives are `flash-memory`.

**Other**

- Small DC water and air pumps are `machinery:general-pumps`.
- DIN-rail terminal blocks are `electrical:junctions`; PCB terminals and lever
  splicing connectors are `electronics:connectors`.
- A potentiometer is `electronics:potentiometers`, even under a shop's "Resistors" tag; such
  a tag still maps to its majority (resistors).

---

## 2. Electronics (`electronics`)

The first department and the default. It has the most features: it is the only department
with title inference at scale, form checks and AI matching.

- **Taxonomy** (`domains/electronics.py`). It has 8 groups:
  - Components المكوّنات, 14 leaves
  - Boards & Modules اللوحات والوحدات, 6
  - Power الطاقة, 4
  - Motors & Actuators المحرّكات والمشغّلات, 3
  - 3D Printing & CNC الطباعة ثلاثية الأبعاد و CNC, 4
  - Tools & Equipment الأدوات والمعدات, 3
  - Prototyping النماذج الأولية, 2
  - Accessories & Other إكسسوارات وأخرى, 1

  Notable leaves:
  - **Drones & RC** (`drones-rc`, الدرونز والتحكّم عن بُعد, `electronics.py:78`, since
    2026-12-08) holds propellers, ESCs, flight controllers, frames and RC radios. Brushless
    motors stay in Motors and LiPo packs in Batteries & Chargers. Four shops' crosswalks map
    into it.
  - **Cameras & Imaging** (`cameras`) holds camera modules, depth cameras and webcams. Camera
    *gear* belongs to photography.
  - **Educational & Robot Kits** (`kits`).
- **Shops.** It is the default department of 9 shops, and 11 shops' crosswalks map into it.
- **Classification.** Crosswalks come first. On a miss at a tag-cloud shop, **46 keyword
  rules** cover all 37 leaves (`CATEGORY_RULES`, `electronics.py:125`). They are ordered most
  specific first, with `!` vetoes and `a ... b` gaps:
  - kits come first;
  - then four Drones & RC rules (ESCs, flight controllers, propellers, frames and radios),
    each with vetoes;
  - then brushless motors ahead of connectors;
  - the camera rules carry long accessory vetoes (`_FOR_A_CAMERA`).

  `_GENERIC` (`electronics.py:570`) holds 11 tag names that inference skips because they
  name a mixed bag: "components", "products", "new", "3d printer filament", "security
  camera", "brushless motor", "dc brushless motors" and others. This is the only department
  with `generic_categories`.
- **Identifiers** (`_IDENTIFIER_RULES`, `electronics.py:30`), tried in order:
  1. MPNs from component families plus a guarded generic pattern
     (`makhzan_schemas/part_number.py`: LM358, ESP32-WROOM-32, 1N4007);
  2. miniature bearings that state their seal (`miniature_bearing`: 608ZZ, 623-2RS);
  3. hyphenated hobby codes (`hyphenated_model_code`: DT-830, KY-032). These are
     family-checked.

  The shop-stated fallback is on. Keys are bare `mpn:<ID>`.
- **Grouping.** It is the only department with:
  - **form markers** (`_FORM_MARKERS`, `electronics.py:665`): a bare chip, a module and an
    accessory never merge, and an accessory conflicts even with a title silent on form
    (`accessory_forms`);
  - **noise tokens** (41 words dropped from title signatures, `_NOISE`).

  **AI matching is on** (`policy.DOMAINS`): the two-judge pipeline, its decisions read in
  `live` mode, and "Matched by AI" badges on product pages (`makhzan_schemas/matching.py`).
- **Search.** The default profile's order, `part_number` first, is this department's. It has
  103 of the judged queries. Category intent examples ("lipo battery", "propeller", "drone")
  are mostly electronics; `_movable` exists because "drone" matches all of Drones & RC by its
  category name.
- **Site and MCP.** Its own colour. Nothing else is specific to it.
- **Special.** `DEFAULT_DOMAIN = "electronics"` (`domains/base.py:36`) is the fallback for any
  listing or shop without a department, and the bare key prefix. Rows written before
  departments existed were backfilled to it.

## 3. Tools & Equipment (`tools`)

- **Taxonomy** (`domains/tools.py`). It has 5 groups:
  - Hand Tools أدوات يدوية, 10 leaves
  - Power Tools أدوات كهربائية, 7
  - Measurement & Layout القياس والتخطيط, 5
  - Accessories & Consumables ملحقات ومستهلكات, 6
  - Pneumatic & Air أدوات هوائية, 3

  The tree is deliberately coarse, because the marketplace alone publishes about 300 tool
  categories. "Soldering & Pipe Welding" (`welding-tools`) holds PPR fusion; soldering irons
  are `electronics:soldering` at every shop (section 1.7), and arc, MIG and TIG machines are
  `welding:welding-machines` (owner, 2026-12-07).
- **Shops.** It is the default department of 4 shops, and 15 shops map into it: the widest
  reach of any department.
- **Classification.** By crosswalk only. `category_rules=[]` (`tools.py:82`) on purpose:
  electronics' "socket" rule would file socket wrenches as connectors. A tag-cloud shop whose
  default is tools leaves a crosswalk miss uncategorized.
- **Identifiers.** `model_code` (`tools.py:83`) reads a letter-led catalogue code (ASR-6014,
  TU-501, MR818). It was measured at about 90% precise. It is family-checked, and sizes and
  threads are never read. The shop-stated fallback is on. Keys are `mpn:tools:<ID>`.
- **Grouping.** It uses the common vetoes; there are no form markers. **AI matching:
  not applied.**
- **Search.** 34 judged queries. "bosch drill" is the known intent miss: it reads as Drill
  Bits (search.md, "Its limits").
- **Site and MCP.** Its own colour.

## 4. Electrical & Control (`electrical`)

- **Taxonomy** (`domains/electrical.py`). It has 9 groups and 30 leaves:
  - Protection & Switchgear الحماية ولوحات التوزيع
  - Motor Control التحكّم في المحركات
  - Switches المفاتيح
  - Control & Signalling التحكّم والإشارة
  - Relays & Timers الريليهات والمؤقتات
  - Automation & Sensors الأتمتة والحسّاسات (PLCs & Controllers, and one Industrial Sensors
    leaf for every kind of industrial sensor)
  - Wiring & Distribution التوصيل والتوزيع
  - Lighting الإضاءة
  - Power Supply & Quality مصادر وجودة الطاقة

  UPS units from the PC shops are filed here (`electrical:ups`), not under computer hardware.
- **Shops.** It is the default department of 2 shops, and 9 shops map into it.
- **Classification.** By crosswalk only (`category_rules=[]`, `electrical.py:118`).
- **Identifiers.** The profile has **no identifier rules** and no shop-stated fallback.
  Grouping comes from **opted-in SKUs** instead: some electrical shops publish the maker's
  own reference as their SKU (Schneider `A9F77150`). After measurement they are opted in with
  `sku_is_part_number` (CLAUDE.md, "Suppliers do publish SKUs", owner 2026-11-24). Those keys
  are `mpn:electrical:<SKU>` and family-checked. Listings from shops that are not opted in do
  not group.
- **Grouping.** The common vetoes apply. **AI matching: not applied.**
- **Search.** 10 judged queries.
- **Site and MCP.** Its own colour. The label "Catalogue reference" is defined but not shown.

## 5. Computer Hardware (`computer-hardware`)

- **Taxonomy** (`domains/computer_hardware.py`). It has 7 groups:
  - PC Components مكونات الكمبيوتر, 9 leaves
  - Storage وحدات التخزين, 4
  - Computers أجهزة الكمبيوتر, 2
  - Monitors & Displays الشاشات, 2
  - Peripherals الملحقات الطرفية, 9
  - Networking الشبكات, 4
  - Accessories الإكسسوارات, 2

  Left out on purpose (owner): consoles, gaming chairs, phone accessories, software licences
  and furniture, which the crosswalks leave unmapped. Pre-built PCs go to Desktops. A case
  sold with its power supply goes to PC Cases. A UPS goes to `electrical:ups`.
- **Shops.** It is the default department of 7 shops (the PC shops, added 2026-12-07), and the
  same 7 map into it.
- **Crawling.** Two per-shop settings were built for these shops (CLAUDE.md, "Two per-shop
  settings"):
  - `skip_categories` keeps used and open-box stock out;
  - `placeholder_prices` stores placeholder amounts such as 1 EGP on out-of-stock items as
    no price.
- **Classification.** By crosswalk only (`category_rules=[]`). Keyword rules over PC titles
  would guess wrong ("RGB fan" in a case's title is not a case fan).
- **Identifiers and grouping.** **Not applied.** There are no identifier rules and no
  shop-stated fallback (the owner is designing matching, 2026-12-07). So **its listings do not
  group across shops**: every listing is its own product, unless a person's `must_merge`
  ruling joins two. This is the department where that costs most, with seven shops selling the
  same parts (CLAUDE.md, "Current state"). **AI matching: served since 2026-12-15**
  (`docs/ai/departments.md`): its own prompt (`ai/prompt_computer_hardware.py`), vetoes
  (`ai/vetoes_computer_hardware.py`: colour, CPU packaging, capacity, kit, speed, wattage,
  model suffix, CPU and graphics chip, bundle, plug, laptop SKU and more; a laptop's or
  desktop's unnamed colour is unknown), candidates within one category chosen among the pairs
  no veto refuses, plus shared maker codes and EANs, and a listing selling several options
  kept out. Live for the shops already crawled (owner, 2026-12-15); the three shops added
  that day (`ai_matching = false`) follow once their first crawl is analysed. Its backlog is
  scored on the desktop.
- **Search.** 6 judged queries. The department is **live-only**: the local catalogue built
  from a dump lacks its shops, so local runs pass `--skip-department computer-hardware`
  (`docs/DEV.md` §5).
- **Site and MCP.** It has its own colour and the only fixed department label in
  `lib/departments.ts`.
- **Special.** The home page's "newly listed" row ignores a shop's first 14 days
  (`FIRST_CRAWL_GRACE`, `apps/api/app/home.py`). That rule came from these shops' first crawl
  filling the row on 2026-12-08.

## 6. Safety & Protection (`safety`)

- **Taxonomy** (`domains/safety.py`). It has 2 groups:
  - Personal Protection الوقاية الشخصية, 12 leaves, including Fall Protection and
    Lockout / Tagout
  - Fire Protection مكافحة الحريق, 3 leaves: Fire Extinguishers & Firefighting Gear (hoses,
    nozzles, foam, cabinets and reels too), Fire Alarms & Evacuation, Rescue Equipment

  PPE and fire protection are one department on purpose: the same HSE buyer buys both.
- **Shops.** It is the default department of 2 shops, and 7 shops map into it.
- **Classification.** Crosswalks come first. They also correct the marketplace's filing:
  flashlights go to tools (work lights) and webbing slings to rigging. It is the **only
  department besides electronics with a keyword rule**, and it has one: `lockout-tagout`
  (`safety.py:65`). The rule fires on "lockout", "lock out", "tagout" and "tag out", with
  vetoes for "lock outdoor" and "tag outdoor". It exists because Safety Masr files lockout
  padlocks under a mixed "work site safety" category (owner, 2026-12-07). It fires only for a
  safety-default shop's crosswalk miss. A plain padlock is `security:door-access`.
- **Identifiers.** None (label "Standard / size", not shown). Listings group only through an
  opted-in SKU or a ruling. **AI matching: not applied.**
- **Search.** 9 judged queries.
- **Site and MCP.** Its own colour.

## 7. Seals & Bearings (`seals-bearings`)

- **Taxonomy** (`domains/seals_bearings.py`). It has 3 groups:
  - Seals & Gaskets منتجات الإحكام والجوانات, 5 leaves, Gaskets & Sealing Materials among them
  - Bearings & Transmission الرولمان بلي والحركة, 2: Bearings, Couplings & Machine Spares
  - Filtration & Lubrication الفلاتر والتزييت, 7: six kinds of filter and Oil Cups &
    Lubricators

  Flange gaskets are piping's, not here.
- **Shops.** It is no shop's default department. One shop maps into it: the marketplace.
- **Classification.** By crosswalk only (`category_rules=[]`).
- **Identifiers by rule** (`seals_bearings.py:71`). These are designations, identity by
  standard rather than a maker's code:
  - `bearing_designation`: 6205, 6205-ZZ and 6205-2RS are three products, and C3 clearance
    is kept. It is read only when the title says "bearing".
  - `o_ring_size`: "O-Ring 10x2".
  - `oil_seal_size`: the dimensions plus the profile (A, AS, TC).

  The shop-stated fallback is on (`seals_bearings.py:75`), for filters' maker numbers
  (Fleetguard LF667, Donaldson P551808). The marketplace states those in its URL, and they
  are kept as `attributes.mfr_part_number` (CLAUDE.md, "The marketplace states a manufacturer
  part number in its URL"). Keys are `mpn:seals-bearings:<ID>`.
- **Grouping.** In practice **none yet**: with one shop and "the same shop never merges", these
  identifiers create no group. They start working when a second bearings shop arrives. This is
  the "rule identifiers first where a department has them" answer of D13 (`docs/ai/research.md`).
  **AI matching: not applied.**
- **Search.** 8 judged queries. A bearing or O-ring designation is identifier-shaped, so
  "6204-2RS" searches the part-number fields. The Arabic "رولمان بلي" finds bearings through
  the category name (search.md §1).

## 8. Chemicals & Lubricants (`chemicals`)

- **Taxonomy** (`domains/chemicals.py`). It has 3 groups:
  - Adhesives & Sealants المواد اللاصقة ومواد السد, 4 leaves
  - Paints & Coatings الدهانات والطلاءات, 2
  - Lubricants & Maintenance مواد التشحيم والصيانة, 3

  Cleaning *chemicals* belong here; cleaning *machines* belong to cleaning.
- **Shops.** It is no shop's default department, and 7 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** `model_code` (`chemicals.py:47`), the same rule as tools: GP-999, CP-0001,
  MD-50. The shop-stated fallback is on. Brand-plus-number names (Loctite 574) are not read.
  Keys are `mpn:chemicals:<ID>`. The value veto separates WD-40 200 ml from 330 ml.
  **AI matching: not applied.**
- **Search.** 3 judged queries.
- **Site and MCP.** Its own colour.

## 9. Photography & Video (`photography`)

- **Taxonomy** (`domains/photography.py`). It has 2 groups and 3 leaves:
  - Lighting الإضاءة: Photo & Video Lights
  - Camera Gear معدات الكاميرا: Tripods & Stands, Camera Bags & Accessories

  Cameras themselves are `electronics:cameras`.
- **Shops.** It is no shop's default department. One shop maps into it, an electronics shop.
- **Classification.** **By crosswalk only, by construction.** No shop defaults to photography,
  so its keyword rules could never run, and none are written (CLAUDE.md, "Inference only ever
  guesses within the supplier's default domain"). Camera accessories at electronics shops that
  the crosswalk misses are guessed under electronics instead. The camera rules' vetoes keep
  them out of `electronics:cameras`.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** No judged queries.

## 10. Automotive (`automotive`)

- **Taxonomy** (`domains/automotive.py`). It has 2 groups:
  - Workshop & Diagnostics معدات الورش والفحص, 2 leaves: Testers & Diagnostics, Servicing
    Equipment
  - Accessories & Consumables الملحقات والمستهلكات, 3: Car Accessories, Vehicle Filters, Wiper
    Blades

  A car's service filters are Vehicle Filters here. Industrial filters bought by maker's
  number stay in seals-bearings.
- **Shops.** No default shop, and 3 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** No judged queries.

## 11. Cleaning Equipment (`cleaning`)

- **Taxonomy** (`domains/cleaning.py`). It has 2 groups:
  - Cleaning Equipment معدات النظافة, 2 leaves: Pressure Washers & Foam Machines, Vacuums &
    Floor Machines
  - Accessories الملحقات, 1

  These are machines; consumables belong to chemicals.
- **Shops.** No default shop, and 4 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** 3 judged queries.

## 12. Garden & Outdoor (`garden`)

- **Taxonomy** (`domains/garden.py`). It has one group, Garden Equipment معدات الحدائق, with
  3 leaves: Garden Hand Tools; Mowers, Trimmers & Garden Machines; Sprinklers & Watering.

  It was lifted out of tools.
- **Shops.** No default shop, and 3 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** No judged queries.

## 13. Industrial Machinery (`machinery`)

- **Taxonomy** (`domains/machinery.py`). It has 3 groups:
  - Pumps المضخات, 3 leaves
  - Power Equipment معدات الطاقة, 3
  - Site & Handling Equipment معدات المواقع والمناولة, 3: Jacks, Presses & Pallet Trucks;
    Concrete Equipment; Hydraulics & Machine Accessories

  Workshop lifting (jacks, pallet trucks) is here. Load-rated rigging is in rigging.
- **Shops.** No default shop, and 11 shops map into it. Most of them map only one or two
  categories.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** 4 judged queries.

## 14. Industrial Materials (`materials`)

- **Taxonomy** (`domains/materials.py`). It has 2 groups:
  - Resins, Rubber & Casting الراتنجات والمطاط ومستلزمات الصب, 3 leaves
  - Building Materials & Flooring مواد البناء والأرضيات, 3

  Materials are sold by the sheet, the roll or the kilo.
- **Shops.** No default shop, and 4 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None (label "Grade / size", not shown). **AI matching: not applied.**
- **Search.** No judged queries.

## 15. Piping & Fluid Systems (`piping`)

- **Taxonomy** (`domains/piping.py`). It has 3 groups:
  - Valves المحابس, 3 leaves
  - Flange Gaskets جوانات الفلنشات, 2
  - Fittings & Accessories تجهيزات الخطوط, 1

  Flange gaskets are here rather than in seals-bearings: they are bought by whoever builds the
  line.
- **Shops.** No default shop, and 2 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** 1 judged query.

## 16. Lifting & Rigging (`rigging`)

- **Taxonomy** (`domains/rigging.py`). It has one group, Hoists & Rigging Gear الروافع ومعدات
  التحميل, with 2 leaves: Hoists & Trolleys, Slings & Pulley Blocks.

  Slings filed under PPE by the marketplace are mapped here by crosswalk.
- **Shops.** No default shop, and 3 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None (label "Capacity / model", not shown). **AI matching: not applied.**
- **Search.** No judged queries.

## 17. Security & Access (`security`)

- **Taxonomy** (`domains/security.py`). It has 3 groups:
  - Access Control التحكّم في الدخول, 2 leaves
  - Surveillance المراقبة, 1
  - Security Equipment معدات الأمن, 2

  Door Access & Locks takes electric locks, biometric readers and plain padlocks. Lockout
  padlocks are `safety:lockout-tagout` (owner, 2026-12-07).
- **Shops.** No default shop, and 6 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** No judged queries.
- **Site and MCP.** Its own colour.

## 18. Timber & Wood (`timber`)

- **Taxonomy** (`domains/timber.py`). It has 2 groups:
  - Hardwood الأخشاب الصلبة, 8 leaves
  - Wood Finishes دهانات ومعالجة الأخشاب, 1: Stains, Oils & Fillers

  Species are leaves (Oak, Teak, Mahogany…), because the trade shops by species first.
- **Shops.** No default shop. One shop maps into it: the marketplace.
- **Classification.** By crosswalk only.
- **Identifiers.** None. The species-plus-dimension key the original plan proposed was never
  built (`docs/DOMAIN_GENERALIZATION.md`, Phase 3). **AI matching: not applied.**
- **Search.** 1 judged query.

## 19. Welding & Cutting (`welding`)

- **Taxonomy** (`domains/welding.py`). It has 3 groups:
  - Welding & Cutting Machines ماكينات اللحام والقطع, 1 leaf
  - Torches & Consumables الشعلات والمستهلكات, 3
  - Accessories الملحقات, 2

  It was split out of the marketplace's machinery category. Soldering and PPR fusion stay in
  tools.
- **Shops.** No default shop, and 3 shops map into it.
- **Classification.** By crosswalk only.
- **Identifiers.** None. **AI matching: not applied.**
- **Search.** 2 judged queries.

---

## 20. Matrix

"Inference" means keyword rules that can actually run: the profile has rules, *and* some shop
defaults to the department. "Identifiers" means the profile's title rules. Opted-in SKUs work in
any department (1.4).

| Department | Groups / leaves | Default of | Shops mapping in | Inference | `_GENERIC` | Identifier rules | Shop-stated fallback | Form markers / noise | Groups across shops | AI matching | Judged queries | Own colour |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| electronics | 8 / 37 | 9 | 11 | yes, 46 rules | yes (11) | MPN, miniature bearing, hyphen code | yes | yes | yes | **yes** | 103 | yes |
| tools | 5 / 31 | 4 | 15 | no rules | no | model code | yes | no | yes | no | 34 | yes |
| electrical | 9 / 30 | 2 | 9 | no rules | no | none | no | no | opted-in SKUs only | no | 10 | yes |
| computer-hardware | 7 / 32 | 7 | 7 | no rules | no | none | no | no | **AI only** | **yes** (2026-12-15) | 6 | yes |
| safety | 2 / 15 | 2 | 7 | yes, 1 rule | no | none | no | no | opted-in SKUs only | no | 9 | yes |
| seals-bearings | 3 / 14 | 0 | 1 | no rules | no | bearing, O-ring, oil seal | yes | no | not yet (one shop) | no | 8 | no |
| chemicals | 3 / 9 | 0 | 7 | no rules | no | model code | yes | no | yes | no | 3 | yes |
| photography | 2 / 3 | 0 | 1 | no (no default shop) | no | none | no | no | opted-in SKUs only | no | 0 | no |
| automotive | 2 / 5 | 0 | 3 | no | no | none | no | no | opted-in SKUs only | no | 0 | no |
| cleaning | 2 / 3 | 0 | 4 | no | no | none | no | no | opted-in SKUs only | no | 3 | no |
| garden | 1 / 3 | 0 | 3 | no | no | none | no | no | opted-in SKUs only | no | 0 | no |
| machinery | 3 / 9 | 0 | 11 | no | no | none | no | no | opted-in SKUs only | no | 4 | no |
| materials | 2 / 6 | 0 | 4 | no | no | none | no | no | opted-in SKUs only | no | 0 | no |
| piping | 3 / 6 | 0 | 2 | no | no | none | no | no | opted-in SKUs only | no | 1 | no |
| rigging | 1 / 2 | 0 | 3 | no | no | none | no | no | opted-in SKUs only | no | 0 | no |
| security | 3 / 5 | 0 | 6 | no | no | none | no | no | opted-in SKUs only | no | 0 | yes |
| timber | 2 / 9 | 0 | 1 | no | no | none | no | no | opted-in SKUs only | no | 1 | no |
| welding | 3 / 6 | 0 | 3 | no | no | none | no | no | opted-in SKUs only | no | 2 | no |

Every department has the same crawling features (per shop), crosswalk-first classification,
the common grouping vetoes, the same search fields and intent, and the same pages and MCP tools.
None of them has pack-size parsing, unit prices, variant families or AI categorization.

## Discrepancies found

The code is described above; these are the places where a document or a comment says
otherwise.

1. **Department count.** `docs/DOMAIN_GENERALIZATION.md` ("State as of 2026-11-19") says 17
   departments, with "the other 13" lacking identifier rules. `docs/DESIGN.md` line 31 says 17.
   The code registers **18**: computer-hardware was added on 2026-12-07, so 14 lack rules.
   CLAUDE.md and DESIGN.md elsewhere say 18.
2. **Identifier labels are not shown.** `DOMAIN_GENERALIZATION.md` says per-profile UI strings
   are "limited to the identifier label", which implies the label is used. Nothing outside the
   profiles reads `identifier_label_en`/`_ar`; the product page hard-codes "Part number".
3. **Department names differ between the site and the MCP.** The site derives names from the
   slug (`apps/web/lib/departments.ts`), so 14 departments read differently from their profile
   `name_en`, which the MCP uses: "Chemicals" vs "Chemicals & Lubricants", "Electrical" vs
   "Electrical & Control", "Safety" vs "Safety & Protection", "Tools" vs "Tools & Equipment",
   and so on. Only automotive, electronics, seals-bearings and computer-hardware match.
4. **"Only one supplier" comments are out of date.** `domains/electrical.py`'s docstring says
   "only one supplier stocks this domain today"; the same docstring mentions a second
   electrical shop, and several shops now map into it. Electrical listings do group, through
   opted-in SKUs. `domains/chemicals.py` says the same about Loctite-type brands; that may
   still hold, but it was not re-checked.
5. **D13 is only half built.** `docs/ai/research.md` D13 reads "rule identifiers first where a
   domain has them (seals-bearings), embeddings elsewhere", and names thread specs. There are
   no embeddings in matching, and AI matching covers electronics only. Thread sizes (M8) are
   refused as identifiers by principle (`identifiers.py`, `values.SCALE_WORDS`).
6. **Computer hardware's shop count.** CLAUDE.md ("Current state") says four shops sell
   computer hardware; `apps/api/app/home.py` and the configuration have seven.
7. **The OpenCart adapter is in use.** CLAUDE.md ("How ingestion works") says of the OpenCart
   adapter "No shop uses it yet"; the private configuration now uses it for PC shops. The same
   file's short-page paragraph names only the Odoo, WooCommerce and Shopify adapters;
   OpenCart takes `end_on_short_page` too (`opencart.py`).
8. **The facet comment's taxonomy size.** `makhzan_schemas/search.py` (`FACET_MAX_VALUES`) says
   the taxonomy has "about 200 categories and groups". It has 286 (61 groups, 225 leaves).
   That is still under the 500 limit, so nothing is cut off.
9. **Per-profile `search_attributes` are inert.** Each profile sets them, but only the default
   profile's are read (`search.py:129`). The comment there says so; the profile field's own
   docstring in `domains/base.py` does not.
