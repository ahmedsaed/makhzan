"""Computer hardware's judge prompt: electronics' approved text, versioned for this department.

**Not approved for this department yet.** Computer hardware is not a department AI matching
serves (`policy.DOMAINS`); nothing renders this in production until the owner approves it and
the department is enabled.

The text, fields and layouts are electronics' (`prompt`), unchanged: on the computer-hardware
reference pairs (2026-12-15), three drafts carrying the PC rules (colour, packaging, bundles,
laptop SKUs, a maker code in the part-number field) made the judges stricter without making a
single merge more correct, because this department's vetoes (`vetoes_computer_hardware`)
already refuse every stated difference those rules named; they cost a sixth to a third of the
true matches. The rules live in the vetoes, where they are exact and tested, and the judges
answer the question they answer well: whether two listings describe one product.

So: the same labelled fields (title, category, brand, part number, pack size, specifications,
description), "not stated" for a missing one, **price never shown**, and the same two layouts
(`K2-150`: the rules in the instructions, the description capped at 150 words; `K1-full`: the
rules in the state, the full description). A pair renders byte for byte as electronics' prompt
would render it.

Its versions are `computer-hardware/K2-150@<hash>` and `computer-hardware/K1-full@<hash>`: a hash
of the text and the renderer, under this department's name. The name is in the version, so
this department's prompt can change on its own without moving an electronics version or
re-scoring anything electronics has scored (P8); and no electronics change can silently move
it either, as electronics' renderer is part of the hash.
"""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Mapping
from typing import Any

from makhzan_schemas.ai import prompt as base

DOMAIN = "computer-hardware"

#: Electronics' approved rules and question (see the module's docstring for why).
RULES = base.RULES
QUESTION = base.QUESTION


def listing_row(listing: Any, category: str | None) -> dict:
    """`record`'s input: electronics' (`prompt.listing_row`)."""
    return base.listing_row(listing, category)


def record(row: Mapping[str, Any]) -> dict:
    """The fields the renderer reads: electronics' record."""
    return base.record(row)


def k2_payload(pair: dict, cap: int | None = base.KEV_CAP) -> dict:
    """Layout K2: the listings in the state, the rules and the question in the instructions."""
    return {
        "state": base.listings(pair, cap),
        "questions": {"same": {"type": "noul", "instructions": f"{RULES}\n\n{QUESTION}"}},
    }


def k1_payload(pair: dict, cap: int | None = base.PPLX_CAP) -> dict:
    """Layout K1: the rules and the listings in the state, the question in the instructions."""
    return {
        "state": f"[RULES]\n{RULES}\n\n{base.listings(pair, cap)}",
        "questions": {"same": {"type": "noul", "instructions": QUESTION}},
    }


#: This department's prompt variants, by the electronics layout each mirrors.
LAYOUTS = {f"K2-{base.KEV_CAP}": k2_payload, "K1-full": k1_payload}
VARIANTS = {f"{DOMAIN}/{layout}": render for layout, render in LAYOUTS.items()}


def _sha8() -> str:
    """A hash of the text, this module's layouts and the electronics renderer they reuse."""
    parts = [RULES, QUESTION, base._renderer_sha8()]
    parts += [inspect.getsource(f) for f in (listing_row, record, k2_payload, k1_payload)]
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()[:8]


PROMPT_VERSIONS = {variant: f"{variant}@{_sha8()}" for variant in VARIANTS}
