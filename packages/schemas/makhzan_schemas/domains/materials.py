"""Industrial materials — rubber, resins, flooring and building stock.

What remains of the source's "Industrial & Construction Materials" once timber is
separated out: sheet rubber, casting resins and pigments, safety and sports
flooring, insulation. Sold by the sheet, the roll or the kilo rather than as a
finished article.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("resins-casting", "Resins, Rubber & Casting", "الراتنجات والمطاط ومستلزمات الصب", None),
    ("building-materials", "Building Materials & Flooring", "مواد البناء والأرضيات", None),
    ("rubber-sheet", "Rubber Sheet & Membranes", "ألواح المطاط والأغشية", "resins-casting"),
    ("epoxy-resins", "Resins & Decorative Stone", "الراتنجات والأحجار الملوّنة", "resins-casting"),
    ("casting-pigments", "Pigments & Colourants", "الأصباغ", "resins-casting"),
    ("safety-flooring", "Flooring & Mats", "الأرضيات والدعاسات", "building-materials"),
    (
        "insulation",
        "Insulation & Metal Stock",
        "مواد العزل والخامات المعدنية",
        "building-materials",
    ),
    ("parking-supplies", "Parking & Traffic", "مستلزمات المواقف", "building-materials"),
]

MATERIALS = register_profile(
    DomainProfile(
        slug="materials",
        name_en="Industrial Materials",
        name_ar="الخامات الصناعية",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Grade / size",
        identifier_label_ar="النوع والمقاس",
    )
)
