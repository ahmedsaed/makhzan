"""Which pairs AI matching refuses, and where it looks for them: one set per department.

Each department AI matching can serve declares a `VetoSet` (`registry()`, keyed by the
department's slug). A veto is a named check between two listings that says "these are not one
product", whatever a judge would say. A set's checks run twice, from the same code:

- **before the judges**, on every candidate pair (`candidates.filter_pairs`), so no model is
  asked about a pair a veto refuses;
- **after them**, in the regroup's AI phase (`grouping._ai_veto`), between every member of the
  two clusters an AI "same" pair would join, so a chain of "same" decisions cannot carry two
  listings a veto keeps apart into one product.

A check is shared between departments only where a set lists it: electronics' four
(`ELECTRONICS`) are today's vetoes, unchanged, and a department without a set of its own gets
them (`for_domain`), as every department did before sets existed. Computer hardware's set is
in `vetoes_computer_hardware`.

Besides its checks a set says where candidates come from in its department:

- `excluded`: a listing kept out of AI matching altogether (computer hardware: a listing that
  sells several capacities or colours under one page);
- `same_leaf`: a listing's K nearest neighbours are looked for in its own category only;
- `codes`: identifiers two listings must share to be offered as a pair besides their K
  nearest by title (never a merge on their own: the pair still goes through the vetoes and
  the judges).

In the AI phase `same_shop` is not checked pair by pair: two clusters with a shop on both
sides never join (`grouping.AI_SHARED_SHOP`), which covers it. `values`, `form` and `price` are
checked there on the evidence grouping already read (`grouping._Evidence`), exactly as before
sets existed; any other check is called on the two listings.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from makhzan_schemas.domains import get_profile
from makhzan_schemas.values import value_tokens, values_conflict

#: A check: (listing a, listing b, category slugs by category id) -> refused?
Check = Callable[[Any, Any, Mapping], bool]


def _title(listing: Any) -> str:
    return listing.title_en or listing.title_ar or ""


# --- the shared checks (today's vetoes) -------------------------------------------------------


def same_shop(a: Any, b: Any, leaves: Mapping) -> bool:
    """One shop's two listings: a shop lists two SKUs because they differ."""
    return a.supplier_id == b.supplier_id


def _evidence(listing: Any):
    # Imported here: grouping imports this module (the AI phase), so not at the top.
    from makhzan_schemas import grouping as g

    title, mpn = _title(listing), listing.part_number
    return value_tokens(g._without_identifier(title, mpn)), g._form(title, mpn, listing.domain)


def values(a: Any, b: Any, leaves: Mapping) -> bool:
    """Different values of one unit in the titles, identifier taken out (`values`)."""
    return values_conflict(_evidence(a)[0], _evidence(b)[0])


def form(a: Any, b: Any, leaves: Mapping) -> bool:
    """Different stated forms (a bare chip vs a module), or silence against an accessory."""
    from makhzan_schemas import grouping as g

    return g._forms_conflict(
        _evidence(a)[1], _evidence(b)[1], get_profile(a.domain).accessory_forms
    )


def price(a: Any, b: Any, leaves: Mapping) -> bool:
    """Both priced, further apart than the department's ratio."""
    from makhzan_schemas import grouping as g

    return g._prices_apart(a.price, b.price, get_profile(a.domain).merge_price_ratio)


#: The checks the AI phase reads from grouping's own evidence, as it always has.
EVIDENCE_CHECKS = frozenset({"values", "form", "price"})


@dataclass(frozen=True)
class VetoSet:
    """What one department's AI matching refuses, and where it looks for candidates."""

    domain: str
    #: (name, check), in the order they are checked and counted (`veto_<name>`).
    checks: tuple[tuple[str, Check], ...]
    #: A listing kept out of AI matching: never a candidate, and refused in the AI phase.
    excluded: Callable[[Any, Mapping], bool] | None = None
    #: Candidates only within one category (`listings.category_id`).
    same_leaf: bool = False
    #: Strong identifiers (maker codes, EANs) that also make two listings candidates.
    codes: Callable[[Any], frozenset[str]] | None = None
    #: A listing's K nearest titles are chosen among the pairs no check refuses, so a crowded
    #: category's refused variants (a 14700KF, a tray box, a white case) do not fill them.
    neighbours_after_vetoes: bool = False

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(name for name, _ in self.checks)

    def hits(self, a: Any, b: Any, leaves: Mapping | None = None) -> dict[str, bool]:
        """Every check's verdict on the pair, by name, in order."""
        leaves = {} if leaves is None else leaves
        return {name: bool(check(a, b, leaves)) for name, check in self.checks}

    def first(self, a: Any, b: Any, leaves: Mapping | None = None) -> str | None:
        """The first check that refuses the pair, or None."""
        leaves = {} if leaves is None else leaves
        return next((name for name, check in self.checks if check(a, b, leaves)), None)


#: A memo of what the checks read from each listing, by listing object (`remembering`).
_MEMO: ContextVar[dict | None] = ContextVar("veto_listing_memo", default=None)


@contextmanager
def remembering(memo: dict) -> Iterator[None]:
    """Within it, what a check derives from one listing's text (computer hardware's
    `facts`) is read once per listing object and kept in `memo`, which the caller owns and
    may pass again (the candidate catalogue keeps one for its life). Only for listings
    whose fields do not change meanwhile, as a catalogue read once; the verdicts are the
    same as without it."""
    token = _MEMO.set(memo)
    try:
        yield
    finally:
        _MEMO.reset(token)


def remembered(kind: str, listing: Any, derive: Callable[[Any], Any]) -> Any:
    """`derive(listing)`, memoised under `remembering` (else computed every time). The
    memo holds the listing itself, so its id is never reused while the entry lives."""
    memo = _MEMO.get()
    if memo is None:
        return derive(listing)
    key = (kind, id(listing))
    hit = memo.get(key)
    if hit is not None and hit[0] is listing:
        return hit[1]
    value = derive(listing)
    memo[key] = (listing, value)
    return value


#: Today's vetoes, as electronics has always had them (P13 option (a)).
ELECTRONICS = VetoSet(
    "electronics",
    (("same_shop", same_shop), ("values", values), ("form", form), ("price", price)),
)


@lru_cache(maxsize=1)
def registry() -> dict[str, VetoSet]:
    """The departments' veto sets, by department slug. Built on first use: a department's
    module imports `VetoSet` from here."""
    from makhzan_schemas.ai import vetoes_computer_hardware as ch

    return {ELECTRONICS.domain: ELECTRONICS, ch.VETOES.domain: ch.VETOES}


def for_domain(domain: str | None) -> VetoSet:
    """A department's set; one without its own gets today's (electronics') checks."""
    return registry().get(domain or ELECTRONICS.domain, ELECTRONICS)


def between(a: Any, b: Any) -> VetoSet:
    """The set that judges a pair. Candidates never cross departments; a pair that does
    (a must_merge across two, in the AI phase) is judged by the first listing's."""
    return for_domain(a.domain)
