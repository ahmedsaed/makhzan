"""Safety — personal protective equipment and fire protection.

One domain covering both, deliberately. They are bought by the same person for
the same reason: a site or facility meeting its safety obligations. Splitting a
131-product fire catalogue into a vertical of its own would leave both halves too
thin to browse, and an HSE buyer looking for helmets and extinguishers in one
visit would have to know which domain to be in.

Note what is *not* here. The largest marketplace files flashlights (110 products) and webbing
slings under PPE; a torch is a work light and a sling is rigging gear. Both are
corrected in the crosswalk — that is what a curated mapping is for.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("personal-protection", "Personal Protection", "الوقاية الشخصية", None),
    ("fire-protection", "Fire Protection", "مكافحة الحريق", None),
    ("gloves", "Gloves", "القفازات", "personal-protection"),
    ("safety-footwear", "Safety Footwear", "أحذية السلامة", "personal-protection"),
    ("eye-protection", "Eye Protection", "حماية العين", "personal-protection"),
    ("head-protection", "Head Protection", "الخوذات", "personal-protection"),
    ("welding-protection", "Welding Protection", "أقنعة اللحام", "personal-protection"),
    ("hearing-protection", "Hearing Protection", "حماية السمع", "personal-protection"),
    ("respiratory", "Respiratory Protection", "أقنعة التنفس", "personal-protection"),
    ("workwear", "Workwear & Hi-Vis", "ملابس العمل", "personal-protection"),
    ("knee-protection", "Knee Protection", "واقيات الركبة", "personal-protection"),
    # Work at height: harnesses, lanyards and energy absorbers, retractable fall
    # arresters, anchors, lifelines and rope grabs. Rescue tripods and stretchers
    # stay in rescue-equipment; ladders and scaffolding are not protection.
    ("fall-protection", "Fall Protection", "الحماية من السقوط", "personal-protection"),
    ("first-aid", "First Aid", "الإسعافات الأولية", "personal-protection"),
    ("safety-signage", "Safety Signage", "لافتات التحذير", "personal-protection"),
    # Isolating a machine's energy before work on it: safety padlocks, hasps that
    # take several locks, breaker, valve and plug lockouts, danger tags, and the
    # stations and kits they come in. A plain door or gate padlock is
    # security:locks.
    ("lockout-tagout", "Lockout / Tagout", "العزل والإقفال", "personal-protection"),
    ("fire-extinguishers", "Fire Extinguishers", "طفايات الحريق", "fire-protection"),
    ("fire-alarms", "Fire Alarms & Evacuation", "إنذار وإخلاء", "fire-protection"),
    ("fire-cabinets", "Cabinets, Reels & Racks", "خزائن وبكرات الحريق", "fire-protection"),
    # What carries water and foam to a fire: hoses and their couplings, branch
    # pipes and nozzles, hydrant landing valves, foam concentrate, eductors and
    # foam trolleys. Extinguishers keep their own leaf, and the cabinet or reel a
    # hose is stored on stays in fire-cabinets.
    ("fire-hoses", "Hoses, Nozzles & Foam", "خراطيم وفوهات ورغوة الإطفاء", "fire-protection"),
    ("rescue-equipment", "Rescue Equipment", "معدات الإنقاذ", "fire-protection"),
]

SAFETY = register_profile(
    DomainProfile(
        slug="safety",
        name_en="Safety & Protection",
        name_ar="السلامة والوقاية",
        taxonomy=TAXONOMY,
        # Guesses only for a safety shop whose crosswalk missed (inference runs
        # under the supplier's default domain). Safety Masr files its lockout
        # padlocks and cable lockouts under "work site safety" beside window film
        # and gas detectors, so only the title can say (owner, 2026-12-07). Bare
        # "padlock" and "hasp" are not here: a plain padlock is security:locks.
        # A keyword's end is free, so "lock out" also reads "Door Lock Outdoor":
        # the vetoes refuse that spelling only.
        category_rules=[
            (
                "lockout-tagout",
                ["lockout", "lock out", "tagout", "tag out", "!lock outdoor", "!tag outdoor"],
            )
        ],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Standard / size",
        identifier_label_ar="المواصفة والمقاس",
    )
)
