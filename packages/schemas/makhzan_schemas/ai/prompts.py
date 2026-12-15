"""Which prompt a department's judges read: the prompts by department, and every variant.

Each department AI matching can serve has its own prompt: its rules (`RULES`), its question
(`QUESTION`) and its record of a listing (what the field renderer is given), in the two
layouts a pipeline stage can name (`K2-150` and `K1-full`):

- **electronics**: the owner-approved prompt, `prompt`, byte for byte, its variants named as
  they always were (`K2-150`, `K1-full`) and its versions unchanged
  (`apps/ingestion/tests/test_ai_prompt.py` pins them);
- **computer hardware**: `prompt_computer_hardware`, variants `computer-hardware/K2-150` and
  `computer-hardware/K1-full`. **Not approved yet**; nothing renders it while the department
  is not in `policy.DOMAINS`.

A department's variants are a new prompt version each (P8), with the department in its name,
so adding one never moves another department's versions and never re-scores its pairs.

`VARIANTS` and `PROMPT_VERSIONS` are every department's together: a pipeline stage names one
(`pipelines.Stage.prompt`), and `requests` renders it. `shown_record` is how a stored listing
is read for its department (`render.shown`, `hashing.listing_hash`); a department without a
prompt of its own is read as electronics reads it, as every listing was before.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from makhzan_schemas.ai import prompt
from makhzan_schemas.ai import prompt_computer_hardware as computer_hardware

ELECTRONICS = "electronics"


@dataclass(frozen=True)
class DepartmentPrompt:
    """One department's prompt: its variant per layout, and how it reads a stored listing."""

    domain: str
    #: Layout ("K2-150", "K1-full") -> the variant a stage names.
    variants: dict[str, str]
    #: (listing, its category's English name) -> the fields the renderer reads.
    record: Callable[[Any, str | None], dict]
    rules: str
    question: str


PROMPTS: dict[str, DepartmentPrompt] = {
    ELECTRONICS: DepartmentPrompt(
        ELECTRONICS,
        {layout: layout for layout in prompt.VARIANTS},
        lambda listing, category: prompt.record(prompt.listing_row(listing, category)),
        prompt.RULES,
        prompt.QUESTION,
    ),
    computer_hardware.DOMAIN: DepartmentPrompt(
        computer_hardware.DOMAIN,
        {layout: f"{computer_hardware.DOMAIN}/{layout}" for layout in computer_hardware.LAYOUTS},
        lambda listing, category: computer_hardware.record(
            computer_hardware.listing_row(listing, category)
        ),
        computer_hardware.RULES,
        computer_hardware.QUESTION,
    ),
}

#: Every department's variants and versions (`pipelines.Stage.prompt` names one).
VARIANTS: dict[str, Callable[[dict], dict]] = {**prompt.VARIANTS, **computer_hardware.VARIANTS}
PROMPT_VERSIONS: dict[str, str] = {
    **prompt.PROMPT_VERSIONS,
    **computer_hardware.PROMPT_VERSIONS,
}


def for_domain(domain: str | None) -> DepartmentPrompt:
    """A department's prompt; one without its own reads as electronics."""
    return PROMPTS.get(domain or ELECTRONICS, PROMPTS[ELECTRONICS])


def shown_record(listing: Any, category: str | None) -> dict:
    """The fields a judge is shown of a stored listing, as its department reads it."""
    return for_domain(getattr(listing, "domain", None)).record(listing, category)


def payload(variant: str, record_a: dict, record_b: dict) -> dict:
    """One request in prompt `variant`, `record_a` shown as LISTING A."""
    if variant not in VARIANTS:
        raise ValueError(f"no prompt variant {variant!r} (known: {sorted(VARIANTS)})")
    return VARIANTS[variant]({"listing_a": record_a, "listing_b": record_b})


def requests(variant: str, record_a: dict, record_b: dict) -> dict[str, dict]:
    """Both reading orders of one pair, as `prompt.requests` renders electronics'."""
    if variant in prompt.VARIANTS:
        return prompt.requests(variant, record_a, record_b)
    return {
        "ab": payload(variant, record_a, record_b),
        "ba": payload(variant, record_b, record_a),
    }
