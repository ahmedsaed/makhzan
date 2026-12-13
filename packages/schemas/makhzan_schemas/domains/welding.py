"""Welding and cutting — machines, torches and the consumables that feed them.

Split out of one marketplace's "Machinery & Industrial Equipment", which is nearly half
welding by product count. Welding is its own trade with its own repeat-purchase
pattern: a welder buys nozzles, liners, tips and electrodes continuously, and
would not expect to find them filed beside pallet trucks and concrete mixers.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("welding-equipment", "Welding & Cutting Machines", "ماكينات اللحام والقطع", None),
    ("torch-consumables", "Torches & Consumables", "الشعلات والمستهلكات", None),
    ("welding-accessories", "Accessories", "الملحقات", None),
    (
        "welding-machines",
        "Welding & Cutting Machines",
        "ماكينات اللحام والقطع",
        "welding-equipment",
    ),
    (
        "welding-torches",
        "Welding, Cutting & Heating Torches",
        "شعلات اللحام والقطع والتسخين",
        "torch-consumables",
    ),
    ("torch-parts", "Torch Parts & Lighters", "قطع الشعلات والقداحات", "torch-consumables"),
    (
        "electrodes",
        "Electrodes, Holders & Clamps",
        "الأسياخ والحوامل ومشابك الأرضي",
        "torch-consumables",
    ),
    (
        "gas-regulators",
        "Gas Regulators & Flashback Arrestors",
        "منظّمات الغاز ومانعات الارتداد",
        "welding-accessories",
    ),
    (
        "welding-magnets",
        "Welding Magnets & Hammers",
        "مغناطيس وشواكيش اللحام",
        "welding-accessories",
    ),
]

WELDING = register_profile(
    DomainProfile(
        slug="welding",
        name_en="Welding & Cutting",
        name_ar="اللحام والقطع",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Model",
        identifier_label_ar="الموديل",
    )
)
