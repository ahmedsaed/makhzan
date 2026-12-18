"""Security and access control — installed systems, not components.

Distinct from `electronics`: an intercom panel or a fingerprint reader is
specified and installed as a system by a security contractor, not assembled from
parts. Small today, but it is a real trade with its own suppliers.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile

TAXONOMY: list[tuple[str, str, str, str | None]] = [
    ("access-control", "Access Control", "التحكّم في الدخول", None),
    ("surveillance", "Surveillance", "المراقبة", None),
    ("security-equipment", "Security Equipment", "معدات الأمن", None),
    # Door access and locks: electric and fingerprint door locks, biometric
    # readers, and mechanical locks (padlocks keyed and combination, hasps and
    # staples, door locks and cylinders, cable and bike locks). Safety lockout
    # padlocks are safety's lockout-tagout (owner, 2026-12-07).
    ("door-access", "Door Access & Locks", "أنظمة الأبواب والأقفال", "access-control"),
    ("intercoms", "Intercoms", "الإنتركم", "access-control"),
    # Security cameras: CCTV, IP, dome and bullet cameras and their kits (owner,
    # 2026-12-18). Webcams are computer hardware's; camera modules electronics'.
    ("security-cameras", "Security Cameras", "كاميرات المراقبة", "surveillance"),
    ("recorders", "Recorders", "أجهزة التسجيل", "surveillance"),
    ("remote-controls", "Remote Controls", "أجهزة التحكّم", "security-equipment"),
    ("cash-handling", "Cash Handling", "أجهزة عدّ النقود", "security-equipment"),
]

SECURITY = register_profile(
    DomainProfile(
        slug="security",
        name_en="Security & Access",
        name_ar="الأمن والتحكّم في الدخول",
        taxonomy=TAXONOMY,
        category_rules=[],
        search_attributes=("title_en", "title_ar", "brand"),
        identifier_label_en="Model",
        identifier_label_ar="الموديل",
    )
)
