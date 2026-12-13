"""Electrical installation and industrial control gear.

Its own domain, deliberately not folded into `electronics`. The overlap is
superficial: both involve current, but a panel builder sourcing a contactor and
a hobbyist sourcing an op-amp are different trades with different vocabularies,
suppliers and price points. Putting a 205-product circuit-breaker catalogue
inside a taxonomy built around resistors and dev boards would serve neither.

The catalogue is dominated by switchgear (breakers, contactors, overload relays)
and control devices (push buttons, pilot lamps, PLCs), which is what an
industrial panel is made of. Building installation (wire, wall plates, light
fixtures) came with a second electrical shop, which sells to contractors too,
and with it floor boxes and the drivers and ballasts lighting is run from.

No identifier extraction. Manufacturers do use catalogue references here
(Schneider LC1D09, Siemens 3RT), and they are genuine cross-supplier identifiers,
but only one supplier stocks this domain today — an extractor could only produce
false merges. Revisit with a second electrical source.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    # Groups
    ("protection", "Protection & Switchgear", "الحماية ولوحات التوزيع", None),
    ("motor-control", "Motor Control", "التحكّم في المحركات", None),
    ("switching", "Switches", "المفاتيح", None),
    ("control-signalling", "Control & Signalling", "التحكّم والإشارة", None),
    ("relays-timers", "Relays & Timers", "الريليهات والمؤقتات", None),
    ("automation", "Automation & Sensors", "الأتمتة والحسّاسات", None),
    ("wiring-distribution", "Wiring & Distribution", "التوصيل والتوزيع", None),
    ("lighting", "Lighting", "الإضاءة", None),
    ("power-quality", "Power Supply & Quality", "مصادر وجودة الطاقة", None),
    # Protection
    ("circuit-breakers", "Circuit Breakers", "قواطع كهربائية", "protection"),
    ("rcd-elcb", "Earth Leakage Protection", "قواطع التسريب الأرضي", "protection"),
    ("overload-relays", "Overload Relays", "ريليه الحمل الزائد", "protection"),
    ("disconnectors", "Disconnectors & Isolators", "مفاتيح الفصل", "protection"),
    # Motor control
    ("contactors", "Contactors & Motor Starters", "الكونتاكتورات وبادئات التشغيل", "motor-control"),
    ("vfd-soft-start", "VFDs & Soft Starters", "الإنفرتر والبادئ اللين", "motor-control"),
    # Switching
    ("general-switches", "Switches", "مفاتيح", "switching"),
    (
        "limit-switches",
        "Limit, Pressure & Float Switches",
        "مفاتيح الحد والضغط والعوامة",
        "switching",
    ),
    # Control & signalling
    ("push-buttons", "Push Buttons", "أزرار الضغط", "control-signalling"),
    ("selector-switches", "Selector Switches", "مفاتيح الاختيار", "control-signalling"),
    ("pilot-lamps", "Pilot Lamps & Indicators", "لمبات البيان", "control-signalling"),
    ("control-stations", "Control Stations", "صناديق التحكّم", "control-signalling"),
    # Relays & timers
    ("relays", "Relays", "الريليهات", "relays-timers"),
    ("timers", "Timers", "المؤقتات", "relays-timers"),
    # Automation & sensors. PLCs with process controllers and signal conditioners;
    # every industrial sensor (proximity, photoelectric, capacitive, motion,
    # pressure and process) and its accessories in one leaf.
    ("plc", "PLCs & Controllers", "المتحكّمات المنطقية ومتحكّمات العمليات", "automation"),
    ("inductive-sensors", "Industrial Sensors", "الحسّاسات الصناعية", "automation"),
    # Wiring & distribution
    # Sockets and plugs, with the boxes set into the floor that hold sockets and
    # data outlets (their lids and inserts too): neither a wall socket's plate nor
    # a panel enclosure.
    (
        "sockets-plugs",
        "Sockets, Plugs & Floor Boxes",
        "المقابس والقوابس وعلب الأرضيات",
        "wiring-distribution",
    ),
    (
        "junctions",
        "Terminals, Junctions & Connectors",
        "قواعد ووصلات التوصيل",
        "wiring-distribution",
    ),
    ("enclosures", "Panels & Enclosures", "اللوحات والصناديق", "wiring-distribution"),
    # Building wire and installation cable (power, data, telephone, bus), sold by
    # the metre or the coil, and what routes and protects it: trunking, conduit,
    # ties and glands. Device leads (USB, HDMI) are not installation cable.
    (
        "cables-wires",
        "Cables, Wires & Cable Management",
        "الكابلات والأسلاك وتنظيمها",
        "wiring-distribution",
    ),
    # The cover frames and plates a wall switch or socket is finished with: a
    # separate purchase from the device behind it, so neither leaf can hold them.
    ("wall-plates", "Cover Plates & Frames", "إطارات وأغطية المفاتيح", "wiring-distribution"),
    # Lighting
    ("lamps", "Lamps & Bulbs", "لمبات", "lighting"),
    ("floodlights", "Floodlights", "كشافات", "lighting"),
    ("emergency-lighting", "Emergency Lighting", "إضاءة الطوارئ", "lighting"),
    # Luminaires: ceiling, pendant, wall, outdoor, track and strip lighting, and
    # their shades and fittings. `lamps` is the bulb that goes in one.
    ("light-fixtures", "Light Fixtures", "وحدات الإضاءة", "lighting"),
    # What a luminaire or lamp is run from rather than what gives the light: LED
    # drivers, ballasts and ignitors for discharge lamps, and dimming modules.
    (
        "lighting-control-gear",
        "Drivers, Ballasts & Control Gear",
        "محولات وبلاستات الإضاءة",
        "lighting",
    ),
    # Power supply & quality
    ("ups", "UPS", "مصادر طاقة غير منقطعة", "power-quality"),
    ("power-supplies", "Power Supplies", "مصادر التغذية", "power-quality"),
    ("stabilizers", "Stabilizers & PF Correction", "منظّمات الجهد وتحسين المعامل", "power-quality"),
    ("energy-meters", "Energy Meters", "عدادات الطاقة", "power-quality"),
]

ELECTRICAL = register_profile(
    DomainProfile(
        slug="electrical",
        name_en="Electrical & Control",
        name_ar="الكهرباء والتحكّم",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Catalogue reference",
        identifier_label_ar="رقم الكتالوج",
    )
)
