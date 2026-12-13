"""Industrial machinery — pumps, power equipment, lifting gear and site plant.

What remains of the largest marketplace's "Machinery & Industrial Equipment" once welding is
split out into its own domain. These are capital items and site plant rather than
consumables: a pump, a generator, a pallet truck, a concrete mixer.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("pumps", "Pumps", "المضخات", None),
    ("power-equipment", "Power Equipment", "معدات الطاقة", None),
    ("lifting-handling", "Site & Handling Equipment", "معدات المواقع والمناولة", None),
    ("surface-pumps", "Surface Pumps", "مضخات سطحية", "pumps"),
    ("submersible-pumps", "Submersible Pumps", "مضخات غاطسة", "pumps"),
    ("general-pumps", "Other Pumps & Pump Controllers", "مضخات أخرى ولوحات تحكّم المضخات", "pumps"),
    ("generators", "Generators & Engines", "المولدات والمواتير", "power-equipment"),
    ("air-compressors", "Air Compressors", "ضواغط الهواء", "power-equipment"),
    ("machine-tools", "Machine Tools & CNC", "مكن ومراكز تشغيل", "power-equipment"),
    (
        "jacks",
        "Jacks, Presses & Pallet Trucks",
        "الكوريك والمكابس وعربات الباليت",
        "lifting-handling",
    ),
    ("concrete-vibrators", "Concrete Equipment", "معدات الخرسانة", "lifting-handling"),
    (
        "hydraulic-components",
        "Hydraulics & Machine Accessories",
        "الهيدروليك وملحقات المعدات",
        "lifting-handling",
    ),
]

MACHINERY = register_profile(
    DomainProfile(
        slug="machinery",
        name_en="Industrial Machinery",
        name_ar="المعدات الصناعية",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Model",
        identifier_label_ar="الموديل",
    )
)
