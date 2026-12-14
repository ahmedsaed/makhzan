"""Keep what a source's listings show today when its adapter moves to one whose cards carry less.

A source switched from an adapter that read everything off its list pages (the
WooCommerce Store API: description, specs, gallery, brand) to one whose list
pages carry only title, price, stock and a photo (`woocommerce_html`) would
lose all of that at its first sweep: the upsert rebuilds a listing from the
card, and keeps only what the details stage stored (`attributes.details`,
worker/details.py). Reading every product page again to put it back costs a
request per product, a few a run, for months.

So, once, before the switch, this moves what each listing shows into
`attributes.details`, dated when the old adapter last read it
(`details_fetched_at` = `last_verified_at`). The sweep then lays it back on
top as it does for any product page read (`apply_details`), and the details
stage refreshes it by age (`max_age_days`), new listings first. Nothing is
fetched. Not moved: stock counts and variants, whose prices and stock would go
stale beside the card's; and what the card itself carries (price, SKU, the
shop's categories and breadcrumb).

    python -m worker.details_seed SOURCE            # what it would do
    python -m worker.details_seed SOURCE --apply    # do it

Idempotent: a listing that already has details is left alone.
"""

from __future__ import annotations

import asyncio
import sys
from collections import Counter

from makhzan_schemas.db import SessionLocal
from makhzan_schemas.models import Listing
from sqlalchemy import select

#: Attributes kept as details: what a product page would give again. The card
#: gives the rest (price, SKU, categories), or it is stale (variants, counts).
CARRIED_ATTRIBUTES = (
    "specs",
    "documents",
    "videos",
    "mfr_part_number",
    "options",
    "variant_count",
    "weight",
    "dimensions",
    "min_quantity",
    "multiple_of",
    "tags",
    "compatible_with",
)


def details_of(listing: Listing) -> dict:
    """What `listing` shows beyond a card, as `attributes.details`.

    The photos after the first: the card brings its own first photo, so the
    gallery follows it, as a product page's does.
    """
    attributes = listing.attributes if isinstance(listing.attributes, dict) else {}
    out: dict = {}
    description = listing.description_en or listing.description_ar
    if description:
        out["description"] = description
    images = [url for url in (listing.images or [])[1:] if isinstance(url, str) and url]
    if images:
        out["images"] = images
    if listing.brand:
        out["brand"] = listing.brand
    for key in CARRIED_ATTRIBUTES:
        value = attributes.get(key)
        if value not in (None, "", [], {}):
            out[key] = value
    return out


def seed(listing: Listing) -> str:
    """Move one listing's details under `attributes.details`; say what happened."""
    attributes = listing.attributes if isinstance(listing.attributes, dict) else {}
    if attributes.get("details") or attributes.get("details_fetched_at"):
        return "already had details"
    details = details_of(listing)
    if not details:
        return "nothing to keep"
    listing.attributes = {
        **attributes,
        "details": details,
        # When the old adapter last read them: the age the details stage reads.
        "details_fetched_at": listing.last_verified_at.isoformat(),
    }
    return "seeded"


async def main(source_id: str, apply: bool) -> Counter:
    async with SessionLocal() as session:
        rows = (
            (await session.execute(select(Listing).where(Listing.source == source_id)))
            .scalars()
            .all()
        )
        tally = Counter(seed(row) for row in rows)
        if apply:
            await session.commit()
        else:
            await session.rollback()
    return tally


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit("usage: python -m worker.details_seed SOURCE [--apply]")
    do_it = "--apply" in sys.argv[1:]
    result = asyncio.run(main(args[0], do_it))
    print(("applied: " if do_it else "dry run (pass --apply): ") + dict(result).__repr__())
