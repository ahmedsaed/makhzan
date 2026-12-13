"""Automotive — vehicle diagnostics, servicing and accessories.

Its own domain rather than a corner of `tools`. A garage buys by vehicle system —
battery, fuel, alignment — and its equipment does not generalise: an oil drain
machine is useful nowhere else.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("vehicle-diagnostics", "Workshop & Diagnostics", "معدات الورش والفحص", None),
    ("vehicle-accessories", "Accessories & Consumables", "الملحقات والمستهلكات", None),
    ("battery-testers", "Testers & Diagnostics", "أجهزة الفحص والاختبار", "vehicle-diagnostics"),
    ("oil-service", "Servicing Equipment", "معدات الصيانة", "vehicle-diagnostics"),
    ("booster-cables", "Car Accessories", "إكسسوارات السيارات", "vehicle-accessories"),
    # A car's service filters: oil, fuel, engine-air and cabin-air. Industrial
    # and heavy-engine filters bought by maker's number (Donaldson, Fleetguard)
    # stay in seals-bearings' filtration.
    ("vehicle-filters", "Vehicle Filters", "فلاتر السيارات", "vehicle-accessories"),
    ("wiper-blades", "Wiper Blades", "مساحات الزجاج", "vehicle-accessories"),
]

AUTOMOTIVE = register_profile(
    DomainProfile(
        slug="automotive",
        name_en="Automotive",
        name_ar="السيارات",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Model",
        identifier_label_ar="الموديل",
    )
)
