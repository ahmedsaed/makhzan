"""tidy categories: merge thin leaves into a sibling, dissolve one-leaf groups

The basic tidy-up of the category tree (December 2026): 74 thin leaves merge
into a sibling in their own department, and 14 groups the merges left with one
leaf fold into another group. Survivors keep their slug, so their URLs stay;
the retired ones answer a 308 to the survivor (apps/web/lib/redirects.ts).

`seed_categories` (worker/categorize.py) only ever upserts what the profiles
list: it never deletes a row a profile dropped. So this moves every listing
and product filed under a retired leaf to its survivor, gives the survivors
their new names and groups, and deletes the retired rows. The names and groups
are written here too, not left to the next run's seed, so the site never shows
a leaf whose group is gone. The next seed writes the same values.

Order on a deploy: `migrate` runs this before the new worker starts, so a run
of the old worker can still be in flight. The retired rows are locked first
(`FOR UPDATE` waits for a page it is writing to commit), so no listing can be
filed under one between the move and the delete. A page the old worker writes
after this commits fails on the foreign key and is crawled again next run.

The search index still holds the old categories until the next
`rebuild_and_reindex` (after the next crawl, or `python -m worker.regroup`).

Not reversible: a downgrade cannot tell which listings came from which leaf.
It changes nothing, and the old code's seed would recreate the empty leaves.

Revision ID: 4c2d7a542167
Revises: 9c4e2a7b1f60
Create Date: 2026-12-13 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4c2d7a542167"
down_revision: str | Sequence[str] | None = "9c4e2a7b1f60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (department, retired leaf, the leaf its listings and products move to)
MERGED_LEAVES: list[tuple[str, str, str]] = [
    ("automotive", "alignment", "battery-testers"),
    ("automotive", "electrical-testers", "battery-testers"),
    ("automotive", "body-shop", "oil-service"),
    ("automotive", "vehicle-cleaning", "oil-service"),
    ("automotive", "belts", "booster-cables"),
    ("automotive", "car-care", "booster-cables"),
    ("automotive", "tie-downs", "booster-cables"),
    ("chemicals", "oils-fluids", "greases"),
    ("chemicals", "construction-adhesives", "industrial-adhesives"),
    ("chemicals", "foams", "silicone-sealants"),
    ("chemicals", "sealants", "silicone-sealants"),
    ("cleaning", "floor-machines", "vacuum-cleaners"),
    ("cleaning", "foam-machines", "pressure-washers"),
    ("electrical", "cable-management", "cables-wires"),
    ("electrical", "motor-starters", "contactors"),
    ("electrical", "capacitive-sensors", "inductive-sensors"),
    ("electrical", "motion-sensors", "inductive-sensors"),
    ("electrical", "photoelectric-sensors", "inductive-sensors"),
    ("electrical", "process-sensors", "inductive-sensors"),
    ("electrical", "sensor-accessories", "inductive-sensors"),
    ("electrical", "terminal-blocks", "junctions"),
    ("electrical", "process-switches", "limit-switches"),
    ("electrical", "controllers", "plc"),
    ("electrical", "signal-conditioning", "plc"),
    ("electrical", "floor-boxes", "sockets-plugs"),
    ("garden", "cutting-garden", "digging-tools"),
    ("garden", "garden-power-other", "mowers-trimmers"),
    ("machinery", "concrete-mixers", "concrete-vibrators"),
    ("machinery", "concrete-saws", "concrete-vibrators"),
    ("machinery", "concrete-tools", "concrete-vibrators"),
    ("machinery", "pump-controllers", "general-pumps"),
    ("machinery", "engines-motors", "generators"),
    ("machinery", "hydraulic-presses", "jacks"),
    ("machinery", "pallet-trucks", "jacks"),
    ("machinery", "lubrication-equipment", "hydraulic-components"),
    ("machinery", "machine-connectors", "hydraulic-components"),
    ("materials", "decorative-aggregates", "epoxy-resins"),
    ("materials", "polyester-resins", "epoxy-resins"),
    ("materials", "metal-stock", "insulation"),
    ("materials", "anti-vibration-pads", "rubber-sheet"),
    ("materials", "membranes", "rubber-sheet"),
    ("materials", "floor-mats", "safety-flooring"),
    ("materials", "sports-flooring", "safety-flooring"),
    ("photography", "camera-bags", "camera-accessories"),
    ("piping", "strainers", "flexible-joints"),
    ("piping", "check-valves", "globe-valves"),
    ("piping", "gate-valves", "globe-valves"),
    ("rigging", "lever-hoists", "chain-hoists"),
    ("rigging", "rack-jacks", "chain-hoists"),
    ("rigging", "rope-hoists", "chain-hoists"),
    ("rigging", "trolleys", "chain-hoists"),
    ("rigging", "pulleys-blocks", "slings"),
    ("safety", "fire-cabinets", "fire-extinguishers"),
    ("safety", "fire-hoses", "fire-extinguishers"),
    ("safety", "knee-protection", "workwear"),
    ("seals-bearings", "couplings", "machine-spares"),
    ("seals-bearings", "sight-glasses", "machine-spares"),
    ("seals-bearings", "auto-lubricators", "oil-cups"),
    ("seals-bearings", "gaskets", "ptfe-stock"),
    ("seals-bearings", "graphite-mica", "ptfe-stock"),
    ("seals-bearings", "sealing-tape", "ptfe-stock"),
    ("security", "biometrics", "door-access"),
    ("security", "locks", "door-access"),
    ("timber", "wood-fillers", "wood-stains"),
    ("timber", "wood-oils-waxes", "wood-stains"),
    ("welding", "cutting-machines", "welding-machines"),
    ("welding", "cutting-torches", "welding-torches"),
    ("welding", "torch-heaters", "welding-torches"),
    ("welding", "torch-lighters", "torch-parts"),
    ("welding", "earth-clamps", "electrodes"),
    ("welding", "electrode-holders", "electrodes"),
    ("welding", "rod-heaters", "electrodes"),
    ("welding", "flashback-arrestors", "gas-regulators"),
    ("welding", "chipping-hammers", "welding-magnets"),
]

#: (department, retired group, the group its remaining leaves move to)
RETIRED_GROUPS: list[tuple[str, str, str]] = [
    ("automotive", "vehicle-service", "vehicle-diagnostics"),
    ("chemicals", "lubricants", "maintenance-chemicals"),
    ("chemicals", "sealants-fillers", "adhesives"),
    ("electrical", "industrial-sensors", "automation"),
    ("garden", "garden-hand-tools", "garden-power-equipment"),
    ("garden", "irrigation", "garden-power-equipment"),
    ("machinery", "concrete-equipment", "lifting-handling"),
    ("machinery", "machinery-accessories", "lifting-handling"),
    ("materials", "rubber-plastics", "resins-casting"),
    ("materials", "flooring", "building-materials"),
    ("rigging", "rigging-gear", "hoists"),
    ("seals-bearings", "lubrication", "filtration"),
    ("seals-bearings", "sealing-materials", "sealing"),
    ("seals-bearings", "machine-fittings", "bearings-transmission"),
]

#: Every survivor whose name or group changes: (department, slug, name_en,
#: name_ar, parent slug or None), as the profiles now say.
SURVIVORS: list[tuple[str, str, str, str, str | None]] = [
    (
        "automotive",
        "battery-testers",
        "Testers & Diagnostics",
        "أجهزة الفحص والاختبار",
        "vehicle-diagnostics",
    ),
    (
        "automotive",
        "booster-cables",
        "Car Accessories",
        "إكسسوارات السيارات",
        "vehicle-accessories",
    ),
    ("automotive", "oil-service", "Servicing Equipment", "معدات الصيانة", "vehicle-diagnostics"),
    ("automotive", "vehicle-diagnostics", "Workshop & Diagnostics", "معدات الورش والفحص", None),
    ("chemicals", "adhesives", "Adhesives & Sealants", "المواد اللاصقة ومواد السد", None),
    ("chemicals", "greases", "Oils & Greases", "الزيوت والشحوم", "maintenance-chemicals"),
    (
        "chemicals",
        "industrial-adhesives",
        "Industrial & Construction Adhesives",
        "لواصق صناعية ولواصق البناء",
        "adhesives",
    ),
    (
        "chemicals",
        "maintenance-chemicals",
        "Lubricants & Maintenance",
        "مواد التشحيم والصيانة",
        None,
    ),
    (
        "chemicals",
        "silicone-sealants",
        "Sealants, Silicone & Foam",
        "مواد السد والسيليكون والفوم",
        "adhesives",
    ),
    (
        "cleaning",
        "pressure-washers",
        "Pressure Washers & Foam Machines",
        "ماكينات ضغط الماء والرغوة",
        "cleaning-equipment",
    ),
    (
        "cleaning",
        "vacuum-cleaners",
        "Vacuums & Floor Machines",
        "المكانس وماكينات الأرضيات",
        "cleaning-equipment",
    ),
    ("electrical", "automation", "Automation & Sensors", "الأتمتة والحسّاسات", None),
    (
        "electrical",
        "cables-wires",
        "Cables, Wires & Cable Management",
        "الكابلات والأسلاك وتنظيمها",
        "wiring-distribution",
    ),
    (
        "electrical",
        "contactors",
        "Contactors & Motor Starters",
        "الكونتاكتورات وبادئات التشغيل",
        "motor-control",
    ),
    ("electrical", "inductive-sensors", "Industrial Sensors", "الحسّاسات الصناعية", "automation"),
    (
        "electrical",
        "junctions",
        "Terminals, Junctions & Connectors",
        "قواعد ووصلات التوصيل",
        "wiring-distribution",
    ),
    (
        "electrical",
        "limit-switches",
        "Limit, Pressure & Float Switches",
        "مفاتيح الحد والضغط والعوامة",
        "switching",
    ),
    (
        "electrical",
        "plc",
        "PLCs & Controllers",
        "المتحكّمات المنطقية ومتحكّمات العمليات",
        "automation",
    ),
    (
        "electrical",
        "sockets-plugs",
        "Sockets, Plugs & Floor Boxes",
        "المقابس والقوابس وعلب الأرضيات",
        "wiring-distribution",
    ),
    (
        "garden",
        "digging-tools",
        "Garden Hand Tools",
        "أدوات الحدائق اليدوية",
        "garden-power-equipment",
    ),
    ("garden", "garden-power-equipment", "Garden Equipment", "معدات الحدائق", None),
    (
        "garden",
        "mowers-trimmers",
        "Mowers, Trimmers & Garden Machines",
        "ماكينات القص والتشذيب ومعدات الحدائق",
        "garden-power-equipment",
    ),
    ("garden", "sprinklers", "Sprinklers & Watering", "الرشاشات والري", "garden-power-equipment"),
    ("machinery", "concrete-vibrators", "Concrete Equipment", "معدات الخرسانة", "lifting-handling"),
    (
        "machinery",
        "general-pumps",
        "Other Pumps & Pump Controllers",
        "مضخات أخرى ولوحات تحكّم المضخات",
        "pumps",
    ),
    ("machinery", "generators", "Generators & Engines", "المولدات والمواتير", "power-equipment"),
    (
        "machinery",
        "hydraulic-components",
        "Hydraulics & Machine Accessories",
        "الهيدروليك وملحقات المعدات",
        "lifting-handling",
    ),
    (
        "machinery",
        "jacks",
        "Jacks, Presses & Pallet Trucks",
        "الكوريك والمكابس وعربات الباليت",
        "lifting-handling",
    ),
    ("machinery", "lifting-handling", "Site & Handling Equipment", "معدات المواقع والمناولة", None),
    (
        "materials",
        "building-materials",
        "Building Materials & Flooring",
        "مواد البناء والأرضيات",
        None,
    ),
    (
        "materials",
        "epoxy-resins",
        "Resins & Decorative Stone",
        "الراتنجات والأحجار الملوّنة",
        "resins-casting",
    ),
    (
        "materials",
        "insulation",
        "Insulation & Metal Stock",
        "مواد العزل والخامات المعدنية",
        "building-materials",
    ),
    (
        "materials",
        "resins-casting",
        "Resins, Rubber & Casting",
        "الراتنجات والمطاط ومستلزمات الصب",
        None,
    ),
    (
        "materials",
        "rubber-sheet",
        "Rubber Sheet & Membranes",
        "ألواح المطاط والأغشية",
        "resins-casting",
    ),
    ("materials", "safety-flooring", "Flooring & Mats", "الأرضيات والدعاسات", "building-materials"),
    (
        "photography",
        "camera-accessories",
        "Camera Bags & Accessories",
        "حقائب وإكسسوارات الكاميرات",
        "camera-gear",
    ),
    (
        "piping",
        "flexible-joints",
        "Flexible Joints & Strainers",
        "الوصلات المرنة والمصافي",
        "line-fittings",
    ),
    (
        "piping",
        "globe-valves",
        "Gate, Globe & Check Valves",
        "محابس البوابة والجلوب وعدم الرجوع",
        "valves",
    ),
    ("rigging", "chain-hoists", "Hoists & Trolleys", "الروافع والعربات", "hoists"),
    ("rigging", "hoists", "Hoists & Rigging Gear", "الروافع ومعدات التحميل", None),
    ("rigging", "slings", "Slings & Pulley Blocks", "الأحزمة والسلاسل والبكرات", "hoists"),
    (
        "safety",
        "fire-extinguishers",
        "Fire Extinguishers & Firefighting Gear",
        "طفايات الحريق ومعدات الإطفاء",
        "fire-protection",
    ),
    (
        "safety",
        "workwear",
        "Workwear, Hi-Vis & Knee Pads",
        "ملابس العمل وواقيات الركبة",
        "personal-protection",
    ),
    ("seals-bearings", "filtration", "Filtration & Lubrication", "الفلاتر والتزييت", None),
    (
        "seals-bearings",
        "machine-spares",
        "Couplings & Machine Spares",
        "الوصلات المرنة وقطع غيار المعدات",
        "bearings-transmission",
    ),
    ("seals-bearings", "oil-cups", "Oil Cups & Lubricators", "كؤوس التزييت", "filtration"),
    (
        "seals-bearings",
        "ptfe-stock",
        "Gaskets & Sealing Materials",
        "الجوانات وخامات الإحكام",
        "sealing",
    ),
    ("security", "door-access", "Door Access & Locks", "أنظمة الأبواب والأقفال", "access-control"),
    (
        "timber",
        "wood-stains",
        "Stains, Oils & Fillers",
        "الصبغات والزيوت والمعاجين",
        "wood-finishes",
    ),
    (
        "welding",
        "electrodes",
        "Electrodes, Holders & Clamps",
        "الأسياخ والحوامل ومشابك الأرضي",
        "torch-consumables",
    ),
    (
        "welding",
        "gas-regulators",
        "Gas Regulators & Flashback Arrestors",
        "منظّمات الغاز ومانعات الارتداد",
        "welding-accessories",
    ),
    (
        "welding",
        "torch-parts",
        "Torch Parts & Lighters",
        "قطع الشعلات والقداحات",
        "torch-consumables",
    ),
    (
        "welding",
        "welding-machines",
        "Welding & Cutting Machines",
        "ماكينات اللحام والقطع",
        "welding-equipment",
    ),
    (
        "welding",
        "welding-magnets",
        "Welding Magnets & Hammers",
        "مغناطيس وشواكيش اللحام",
        "welding-accessories",
    ),
    (
        "welding",
        "welding-torches",
        "Welding, Cutting & Heating Torches",
        "شعلات اللحام والقطع والتسخين",
        "torch-consumables",
    ),
]


def _ids(conn, domain: str, slugs: list[str]) -> dict[str, object]:
    rows = conn.execute(
        sa.text("SELECT slug, id FROM categories WHERE domain = :d AND slug = ANY(:s)"),
        {"d": domain, "s": slugs},
    )
    return {slug: id_ for slug, id_ in rows}


def upgrade() -> None:
    """Move listings and products off the retired leaves, rename and regroup the
    survivors, delete the retired rows."""
    conn = op.get_bind()
    retired = [(d, old) for d, old, _ in MERGED_LEAVES] + [(d, g) for d, g, _ in RETIRED_GROUPS]
    # Lock them before reading anything: waits for any write naming one to commit,
    # and holds every new one off until this commits (then it fails on the key).
    for domain in sorted({d for d, _ in retired}):
        conn.execute(
            sa.text(
                "SELECT id FROM categories WHERE domain = :d AND slug = ANY(:s) "
                "ORDER BY id FOR UPDATE"
            ),
            {"d": domain, "s": [s for d, s in retired if d == domain]},
        )

    moved_listings = moved_products = 0
    for domain, old, new in MERGED_LEAVES:
        ids = _ids(conn, domain, [old, new])
        if old not in ids:
            continue  # never seeded here (a fresh database): nothing to move
        if new not in ids:
            # The survivor was never seeded but the leaf was: keep the row as the
            # survivor, its listings with it.
            conn.execute(
                sa.text("UPDATE categories SET slug = :new WHERE id = :id"),
                {"new": new, "id": ids[old]},
            )
            continue
        for table in ("listings", "products"):
            result = conn.execute(
                sa.text(f"UPDATE {table} SET category_id = :new WHERE category_id = :old"),
                {"new": ids[new], "old": ids[old]},
            )
            if table == "listings":
                moved_listings += result.rowcount
            else:
                moved_products += result.rowcount

    for domain, slug, name_en, name_ar, parent in SURVIVORS:
        conn.execute(
            sa.text(
                "UPDATE categories SET name_en = :en, name_ar = :ar, updated_at = now(), "
                "parent_id = (SELECT id FROM categories WHERE domain = :d AND slug = :p), "
                "path = :path WHERE domain = :d AND slug = :s"
            ),
            {
                "en": name_en,
                "ar": name_ar,
                "d": domain,
                "s": slug,
                "p": parent,
                "path": f"/{parent}/{slug}" if parent else f"/{slug}",
            },
        )

    for domain, group, into in RETIRED_GROUPS:
        ids = _ids(conn, domain, [group, into])
        if group not in ids:
            continue
        # A leaf no profile lists any more but a row still has (seeding never
        # deletes) stays under a group: the one the group's leaves went to.
        conn.execute(
            sa.text(
                "UPDATE categories SET parent_id = :into, path = :prefix || slug "
                "WHERE parent_id = :group"
            ),
            {"into": ids.get(into), "prefix": f"/{into}/", "group": ids[group]},
        )

    deleted = 0
    for domain in sorted({d for d, _ in retired}):
        slugs = [s for d, s in retired if d == domain]
        # Nothing may still point at a retired row: the moves above took every
        # listing and product off a leaf, and a group holds none.
        left = conn.execute(
            sa.text(
                "SELECT c.slug, "
                "(SELECT count(*) FROM listings l WHERE l.category_id = c.id) "
                "+ (SELECT count(*) FROM products p WHERE p.category_id = c.id) "
                "+ (SELECT count(*) FROM categories k WHERE k.parent_id = c.id) "
                "FROM categories c WHERE c.domain = :d AND c.slug = ANY(:s)"
            ),
            {"d": domain, "s": slugs},
        ).all()
        still = [f"{domain}:{slug} ({n})" for slug, n in left if n]
        if still:
            raise RuntimeError(f"retired categories still referenced: {still}")
        deleted += conn.execute(
            sa.text("DELETE FROM categories WHERE domain = :d AND slug = ANY(:s)"),
            {"d": domain, "s": slugs},
        ).rowcount
    print(
        f"tidy categories: moved {moved_listings} listings and {moved_products} products, "
        f"deleted {deleted} categories"
    )


def downgrade() -> None:
    """Nothing: which leaf a moved listing came from is not kept. The old code's
    seed recreates the retired categories, empty, and its crosswalks refile
    listings into them as each shop is crawled."""
