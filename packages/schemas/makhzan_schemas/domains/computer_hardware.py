"""Computer hardware — PC components, computers, monitors, peripherals, networking.

The specialist PC shops (owner, 2026-12-07): a buyer pricing a graphics card or
a kit of RAM compares the same part across Egypt's computer shops, which is a
different trade from the electronics shops' components and modules. So it is a
department of its own rather than a corner of `electronics`.

Drafted from the four first shops' own categories (2026-12-07 catalogues:
25,009 products). Left out on purpose, as the owner ruled: consoles, gaming
chairs, phone accessories, software licences and furniture, which the
crosswalks leave unmapped. A UPS is filed under `electrical:ups`, where the
electrical shops' are. Pre-built PCs and shop-assembled builds go to
Desktops, a case sold with its power supply to PC Cases.

Filled by crosswalk only for now, as tools is: a shop's own category is the
evidence, and keyword rules over PC titles would guess ("RGB fan" in a case's
title is not a case fan). Nor are there identifier rules yet: matching across
shops is the owner's to design (2026-12-07), so these listings do not group.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("pc-components", "PC Components", "مكونات الكمبيوتر", None),
    ("storage", "Storage", "وحدات التخزين", None),
    ("computers", "Computers", "أجهزة الكمبيوتر", None),
    ("displays", "Monitors & Displays", "الشاشات", None),
    ("peripherals", "Peripherals", "الملحقات الطرفية", None),
    ("networking", "Networking", "الشبكات", None),
    ("pc-accessories", "Accessories", "الإكسسوارات", None),
    # PC components
    ("processors", "Processors", "المعالجات", "pc-components"),
    ("motherboards", "Motherboards", "اللوحات الأم", "pc-components"),
    ("memory", "Memory (RAM)", "الذاكرة العشوائية", "pc-components"),
    ("graphics-cards", "Graphics Cards", "كروت الشاشة", "pc-components"),
    ("power-supplies", "Power Supplies", "مزودات الطاقة", "pc-components"),
    ("pc-cases", "PC Cases", "صناديق الكمبيوتر", "pc-components"),
    ("cpu-coolers", "CPU Coolers", "مبردات المعالج", "pc-components"),
    ("case-fans", "Case Fans", "مراوح الصندوق", "pc-components"),
    ("thermal-compound", "Thermal Paste & Pads", "معجون ووسادات حرارية", "pc-components"),
    # Storage
    ("ssds", "SSDs", "أقراص SSD", "storage"),
    ("hard-drives", "Hard Drives", "الأقراص الصلبة", "storage"),
    ("external-storage", "External Storage", "التخزين الخارجي", "storage"),
    ("flash-memory", "Flash Drives & Memory Cards", "الفلاشات وكروت الذاكرة", "storage"),
    # Computers
    ("laptops", "Laptops", "اللابتوب", "computers"),
    ("desktops", "Desktops", "أجهزة الكمبيوتر المكتبية", "computers"),
    # Monitors & displays
    ("monitors", "Monitors", "الشاشات", "displays"),
    ("monitor-accessories", "Monitor Arms & Accessories", "حوامل وإكسسوارات الشاشات", "displays"),
    # Peripherals
    ("keyboards", "Keyboards", "لوحات المفاتيح", "peripherals"),
    # Keycaps, switches, stabilizers, pullers and wrist rests (owner, 2026-12-16).
    (
        "keyboard-parts",
        "Keyboard Parts & Accessories",
        "قطع وإكسسوارات لوحات المفاتيح",
        "peripherals",
    ),
    ("mice", "Mice", "الماوس", "peripherals"),
    ("mouse-pads", "Mouse Pads", "ماوس باد", "peripherals"),
    ("headsets", "Headsets & Earphones", "السماعات", "peripherals"),
    ("speakers", "Speakers", "مكبرات الصوت", "peripherals"),
    ("microphones", "Microphones", "الميكروفونات", "peripherals"),
    ("webcams-streaming", "Webcams & Streaming", "الكاميرات ومعدات البث", "peripherals"),
    ("gamepads", "Gamepads & Controllers", "أذرع التحكم", "peripherals"),
    ("graphic-tablets", "Graphic Tablets", "ألواح الرسم", "peripherals"),
    # Networking
    ("routers", "Routers & Access Points", "الراوترات ونقاط الوصول", "networking"),
    ("network-switches", "Switches", "السويتشات", "networking"),
    ("network-adapters", "Network Adapters", "كروت الشبكة", "networking"),
    ("network-cables", "Network Cables", "كابلات الشبكة", "networking"),
    # Accessories
    (
        "cables-adapters",
        "Cables, Adapters & Hubs",
        "الكابلات والمحولات والموزعات",
        "pc-accessories",
    ),
    ("laptop-accessories", "Laptop Accessories", "إكسسوارات اللابتوب", "pc-accessories"),
]

COMPUTER_HARDWARE = register_profile(
    DomainProfile(
        slug="computer-hardware",
        name_en="Computer Hardware",
        name_ar="مكونات وأجهزة الكمبيوتر",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Model",
        identifier_label_ar="الموديل",
    )
)
