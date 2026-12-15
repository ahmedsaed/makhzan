"""Product grouping — derive canonical products from listings.

Every active listing maps to exactly one product:
  - a confident identifier   -> shared product  "mpn:<ID>:<signature>"
                                (electronics), "mpn:<domain>:<ID>:<signature>"
                                (any other department)
  - otherwise                 -> singleton       "single:<source>:<external_id>"

Identifiers are compared within one department only, folded so that "DT-830"
and "DT830" are one code (`identifiers.fold_identifier`). Which rules read them
is each department's `DomainProfile`; `assign_identifiers` applies them, plus
the family guard, across the whole catalogue before a regroup.

A shared part number is evidence, not proof, so every group that shares one is
sub-clustered (`_subcluster`): listings merge only when their titles agree, and
any of these vetoes a merge outright —

  - the two listings come from the same supplier (a shop's two SKUs are two
    products);
  - their titles state different values of the same unit (30-pin vs 38-pin,
    40 °C vs 140 °C, 180° vs 360°, a 3-pack vs one) — see `makhzan_schemas.values`;
  - their titles state different forms (a bare chip vs a module, or an
    accessory such as a bracket vs the part it fits) — see
    `DomainProfile.form_markers`;
  - their prices are implausibly far apart.

Listings of different conditions (new, used, refurbished, open box;
`makhzan_schemas.condition`) are never one product, whatever else agrees: a
used listing's price must not become a new product's lowest. Their base keys
differ (`base_key`), and a must_merge ruling or an AI pair across conditions
joins nothing (`_group_with_overrides`), like the same shop, forced or not.

A person's ruling outranks both (`makhzan_schemas.overrides`, the
`grouping_overrides` table): a never_merge pair is one more veto between those
two listings, checked wherever the others are, and a must_merge pair admits its
two listings to one group without title agreement or a shared identifier
(joining their shared-identifier groups for the purpose), every veto still
applying between them unless the ruling is forced. See `_Rulings`.

AI "same" decisions (`makhzan_schemas.ai`) are read only in `live` mode (or a
dry run's preview). They act last: once the rules and the rulings have formed
every cluster, an AI pair may join two whole clusters, every one of today's
vetoes checked between every member, and a first judge's confident no (below its floor,
`policy.JUDGE_FLOORS`) between any two
of them blocks it (P14, `_ai_phase`). So the outcome does not depend on
placement order, and a rules merge is never split. With none read, grouping is
exactly what it was. Each listing's `matched_via` says which put it in its
product (`_attribute`).

A group key says which listings form one product; it is not the product's
identity. `plan_identity` matches each group to the product its listings already
belong to, so a product's id (its URL) survives a second shop selling it, the
listing that named its key going away, and a change to these rules
(docs/decisions/0004-stable-product-ids.md). `rebuild_products` is a full,
idempotent recompute — cheap at this scale; can be made incremental later.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from functools import lru_cache

from makhzan_schemas.ai.decisions import AiSame, load_ai_same, record_effects
from makhzan_schemas.ai.mode import LIVE, ai_mode
from makhzan_schemas.condition import Condition
from makhzan_schemas.domains import DEFAULT_DOMAIN, get_profile
from makhzan_schemas.identifiers import Identifier, fold_identifier, identifier_pattern
from makhzan_schemas.enums import ProductEventKind, StockSignal
from makhzan_schemas.models import (
    GroupingOverride,
    Listing,
    Product,
    ProductEvent,
    ProductRedirect,
)
from makhzan_schemas.overrides import Overrides, Pair, pair
from makhzan_schemas.pricing import summarize_prices
from makhzan_schemas.values import value_tokens, values_conflict, without_values
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

log = logging.getLogger(__name__)

_TOKEN = re.compile(r"[a-z0-9]+")


def identity_key(part_number: str, domain: str | None = None) -> str:
    """The shared-identifier key: folded, and scoped to its department.

    Matching stays within a department (an owner decision): a tools listing and
    an electronics listing that happen to share a code are never candidates.
    Electronics keys stay bare (no domain segment), as they always were; those
    whose identifier has separators do change with the fold ("mpn:HC-SR04" is
    now "mpn:HCSR04"), which product ids survive like any regroup.
    """
    folded = fold_identifier(part_number)
    domain = domain or DEFAULT_DOMAIN
    return f"mpn:{folded}" if domain == DEFAULT_DOMAIN else f"mpn:{domain}:{folded}"


def base_key(
    part_number: str | None,
    source: str,
    external_id: str | None,
    listing_id,
    domain: str | None = None,
    condition: str | None = None,
) -> str:
    """The key a listing is grouped under before sub-clustering.

    A shared identifier's key carries the listing's condition when it is not
    new (`mpn:RTX3060@used`), so used and new listings with one part number
    are never sub-clustered together; a new listing's key is what it always
    was. A singleton's key is the listing's own either way.
    """
    if part_number:
        key = identity_key(part_number, domain)
        return key if condition in (None, Condition.NEW) else f"{key}@{condition}"
    return f"single:{source}:{external_id or listing_id}"


@lru_cache(maxsize=65536)
def _identifier_re(mpn: str) -> re.Pattern[str]:
    return identifier_pattern(mpn)


def _without_identifier(title: str | None, mpn: str | None) -> str:
    """The title, lower-cased, with the identifier taken out however it is
    spelled ("DT-830", "dt830"): what is left is what the listing says about
    itself beyond its code."""
    text = (title or "").lower()
    return _identifier_re(mpn).sub(" ", text) if mpn else text


def _stated_only(listing: Listing) -> bool:
    """Whether the listing's identifier is absent from its title: it came from
    what the shop states beside it, not from what the title says."""
    mpn = listing.part_number
    title = (listing.title_en or listing.title_ar or "").lower()
    return bool(mpn) and _identifier_re(mpn).search(title) is None


def _sig_tokens(title: str | None, mpn: str | None, domain: str | None = None) -> set[str]:
    noise = get_profile(domain).noise_tokens
    text = _without_identifier(title, mpn)
    return {t for t in _TOKEN.findall(text) if t not in noise and len(t) >= 2 and not t.isdigit()}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0  # both "bare" (just the family name) — same product
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _span_ok(prices: list[Decimal], candidate: Decimal | None, max_ratio: float) -> bool:
    """Whether adding `candidate` keeps a cluster's prices within one band.

    A *veto*, not a reason to merge. Price used to be sufficient evidence on its
    own, which is how twenty-two different ESP32 boards became one product: they
    share a family prefix, and within a family everything costs roughly the same,
    so price agreed with everything. It says almost nothing about identity.

    It still says something about non-identity. Identical titles priced 15x apart
    are a pack and a single unit, not one product, and merging them publishes a
    price range that is simply false.

    Measured across the whole cluster rather than against one representative: a
    band centred on one mid-priced member reached from 65 to 1040 EGP and
    swallowed the family.

    A missing price is not evidence either way, so it neither blocks nor widens.
    """
    known = [p for p in [*prices, candidate] if p is not None and p > 0]
    if len(known) < 2:
        return True
    return (max(known) / min(known)) <= Decimal(str(max_ratio))


def _prices_apart(a: Decimal | None, b: Decimal | None, max_ratio: float) -> bool:
    """The price veto between two listings: both priced, and too far apart.

    Under overrides the span is checked pair by pair, which says the same as
    `_span_ok` over a cluster (its span is its widest pair) except that a
    forced must_merge can lift it for its own pair and no other. Lifting it for
    the whole cluster once let a forced pair's far price carry a third listing
    in (110 EGP beside 2,000), refused every later newcomer, and flipped
    between two groupings on each rebuild.
    """
    if a is None or b is None or a <= 0 or b <= 0:
        return False
    return max(a, b) / min(a, b) > Decimal(str(max_ratio))


_FORM_CACHE: dict[str, list[tuple[str, re.Pattern[str]]]] = {}


def _form(title: str | None, mpn: str | None, domain: str | None = None) -> str | None:
    """The physical form a title states ("chip", "module"...), or None if silent.

    Read before noise stripping, because the noise list is exactly where the
    words that say it ("ic", "module", "board") are thrown away.
    """
    profile = get_profile(domain)
    compiled = _FORM_CACHE.get(profile.slug)
    if compiled is None:
        compiled = [(form, re.compile(pattern)) for form, pattern in profile.form_markers]
        _FORM_CACHE[profile.slug] = compiled
    text = _without_identifier(title, mpn)
    return next((form for form, pattern in compiled if pattern.search(text)), None)


def _forms_conflict(a: str | None, b: str | None, strict: frozenset[str]) -> bool:
    """Two stated forms that differ conflict; silence conflicts only with a strict one."""
    if a == b:
        return False
    if a and b:
        return True
    return (a or b) in strict


@dataclass
class _Evidence:
    """What one listing's title says about it, read once."""

    tokens: set[str]
    values: dict[str, frozenset[Decimal]]
    form: str | None


#: What a must_merge pair scores as a match: above any title agreement (a
#: Jaccard is at most 1), so a ruled partner is a candidate's best match.
_RULED = 2.0


@dataclass(frozen=True)
class _Rulings:
    """The overrides (and AI decisions) that bear on one group's listings.

    - `never`: a veto between the two listings, like the others: no cluster may
      hold both, and it counts as a conflict when an incumbent's members are
      ordered.
    - `must`: the pair scores `_RULED`, which admits it whatever its titles
      say. The value, form and price vetoes still apply between the two unless
      the ruling is forced; between either of them and every *other* member
      they apply as always, so a forced pair never drags a third listing past
      a veto. The price veto is checked pair by pair here (`_prices_apart`)
      for that reason: a forced pair far apart in price admits only listings
      whose price is near both. The same shop never merges, forced or not: a shop lists two SKUs
      because they differ (see `_Cluster.similarity`), and a product's page
      shows each shop's offer once, so a ruling that two of one shop's listings
      are one product says the shop lists it twice, which is the shop's
      duplicate to show, not ours to fold.
    - `base`: each listing's shared-identifier key, when a must_merge or an AI
      pair joined several groups into one (empty otherwise). Title agreement
      admits only within one key: the ruling joins its own two listings, not
      two codes' worth of similar titles.
    - `ai`: AI "same" pairs (`ai.decisions.AiSame`) inside the group,
      strongest decision first (`AiSame.rank`), then by the pair's listing ids. They take no part in passes 1 to 5: they act only in
      the final AI phase (`_ai_phase`), once the rules and the rulings have
      formed every cluster they would form anyway.
    - `ai_no`: pairs the group-check model scored a confident no (P14),
      checked in the AI phase only, so they never split a rules merge.
    """

    never: dict[uuid.UUID, frozenset[uuid.UUID]]
    must: dict[uuid.UUID, dict[uuid.UUID, bool]]
    base: dict[uuid.UUID, str]
    ai: tuple[tuple[uuid.UUID, uuid.UUID], ...] = ()
    ai_no: frozenset[tuple[uuid.UUID, uuid.UUID]] = frozenset()
    #: Category slugs by category id, for the department vetoes of the AI phase.
    leaves: dict = field(default_factory=dict)

    def never_with(self, listing_id: uuid.UUID, members: list[Listing]) -> bool:
        barred = self.never.get(listing_id)
        return bool(barred) and any(m.id in barred for m in members)

    def forced(self, a: uuid.UUID, b: uuid.UUID) -> bool:
        return self.must.get(a, {}).get(b, False)

    def score(self, a: uuid.UUID, ea: _Evidence, b: uuid.UUID, eb: _Evidence) -> float | None:
        """How well two listings match: a ruling, else their titles (within one key)."""
        if b in self.must.get(a, ()):
            return _RULED
        if self.base and self.base[a] != self.base[b]:
            return None
        return _jaccard(ea.tokens, eb.tokens)


def _index_overrides(
    overrides: Overrides,
) -> dict[uuid.UUID, list[tuple[uuid.UUID, str, bool]]]:
    """Each listing's rulings: (partner, kind, forced)."""
    by_listing: dict[uuid.UUID, list[tuple[uuid.UUID, str, bool]]] = defaultdict(list)
    for kind, pairs in (("never", overrides.never), ("must", overrides.must)):
        for a, b in pairs:
            forced = (a, b) in overrides.forced
            by_listing[a].append((b, kind, forced))
            by_listing[b].append((a, kind, forced))
    return by_listing


def _rulings(
    items: list[Listing],
    by_listing: dict[uuid.UUID, list[tuple[uuid.UUID, str, bool]]],
    base: dict[uuid.UUID, str] | None = None,
    ai: AiSame | None = None,
) -> _Rulings | None:
    """The rulings and AI pairs between these listings, or None when there are
    none (and the group is one key), so a group nothing touches is grouped
    exactly as it would be without the tables. An AI "no" alone does not
    count: with no AI pair in the group it can block nothing."""
    ids = {listing.id for listing in items}
    never: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    must: dict[uuid.UUID, dict[uuid.UUID, bool]] = defaultdict(dict)
    for listing in items:
        for partner, kind, forced in by_listing.get(listing.id, ()):
            if partner not in ids:
                continue
            if kind == "never":
                never[listing.id].add(partner)
            else:
                must[listing.id][partner] = forced
    inside = []
    no: frozenset = frozenset()
    if ai:
        inside = sorted(
            (p for p in ai.pairs if p[0] in ids and p[1] in ids),
            # Strongest decision first, a pair with no known strength last;
            # the pair's own listing ids break a tie, never the decision id,
            # which a re-score renews.
            key=lambda p: (
                p not in ai.rank,
                tuple(-x for x in ai.rank.get(p, ())),
                str(p[0]),
                str(p[1]),
            ),
        )
        if inside:
            no = frozenset(p for p in ai.no if p[0] in ids and p[1] in ids)
    if not never and not must and not inside and not base:
        return None
    return _Rulings(
        never={k: frozenset(v) for k, v in never.items()},
        must=dict(must),
        base=base or {},
        ai=tuple(inside),
        ai_no=no,
        leaves=ai.leaves if ai else {},
    )


@dataclass
class _Cluster:
    """One sub-product being accumulated out of a shared-identifier group."""

    #: Every member's evidence. A candidate is compared against all of them, not
    #: just the seed: the seed can be title-poor ("ESP32 Development Board 30
    #: pin" reduces to {pin} once noise is stripped), and comparing only against
    #: it made the cluster unmatchable by title and so a price-only magnet.
    evidence: list[_Evidence]
    prices: list[Decimal]
    members: list[Listing]
    suppliers: set[uuid.UUID]

    def similarity(
        self,
        listing: Listing,
        ev: _Evidence,
        threshold: float,
        ratio: float,
        strict: frozenset[str] = frozenset(),
        rulings: _Rulings | None = None,
    ) -> float | None:
        """How well a candidate matches, or None if it may not join at all.

        Title similarity admits; everything else can only veto. Each veto is
        checked against *every* member, because a cluster is joined through
        whichever member matches best — checking only that one is how a 30-pin
        board chained a 38-pin one in through a third, vaguer title.
        """
        # A shop lists two SKUs because they differ. Two of its own listings in
        # one product were, in practice, always variants collapsed together:
        # KSD301 switches from 40 to 140 °C, thirteen trimpot values, 180° and
        # 360° servos. A shop's genuine duplicate stays a separate product, which
        # is the honest under-merge.
        if listing.supplier_id in self.suppliers:
            return None
        if rulings is not None:
            return self._ruled_similarity(listing, ev, threshold, ratio, strict, rulings)
        if any(values_conflict(ev.values, known.values) for known in self.evidence):
            return None
        if any(_forms_conflict(ev.form, known.form, strict) for known in self.evidence):
            return None
        best = max(_jaccard(ev.tokens, known.tokens) for known in self.evidence)
        if best < threshold or not _span_ok(self.prices, listing.price, ratio):
            return None
        return best

    def _ruled_similarity(
        self,
        listing: Listing,
        ev: _Evidence,
        threshold: float,
        ratio: float,
        strict: frozenset[str],
        rulings: _Rulings,
    ) -> float | None:
        """`similarity` under overrides (`_Rulings`); the same shop is already refused."""
        if rulings.never_with(listing.id, self.members):
            return None
        for member, known in zip(self.members, self.evidence, strict=True):
            if rulings.forced(listing.id, member.id):
                continue
            if values_conflict(ev.values, known.values):
                return None
            if _forms_conflict(ev.form, known.form, strict):
                return None
            if _prices_apart(listing.price, member.price, ratio):
                return None
        scores = [
            score
            for member, known in zip(self.members, self.evidence, strict=True)
            if (score := rulings.score(listing.id, ev, member.id, known)) is not None
        ]
        if not scores or max(scores) < threshold:
            return None
        return max(scores)

    def add(self, listing: Listing, ev: _Evidence) -> None:
        self.members.append(listing)
        self.evidence.append(ev)
        self.suppliers.add(listing.supplier_id)
        if listing.price is not None:
            self.prices.append(listing.price)

    def accepts(
        self,
        other: _Cluster,
        threshold: float,
        ratio: float,
        strict: frozenset[str],
        rulings: _Rulings | None = None,
    ) -> float | None:
        """How well a whole cluster matches this one, or None if they may not
        merge: every veto between every pair of members, as for one listing."""
        if self.suppliers & other.suppliers:
            return None
        if rulings is not None:
            return self._ruled_accepts(other, threshold, ratio, strict, rulings)
        for ev in other.evidence:
            if any(values_conflict(ev.values, known.values) for known in self.evidence):
                return None
            if any(_forms_conflict(ev.form, known.form, strict) for known in self.evidence):
                return None
        known = [p for p in [*self.prices, *other.prices] if p is not None and p > 0]
        if len(known) >= 2 and max(known) / min(known) > Decimal(str(ratio)):
            return None
        best = max(_jaccard(a.tokens, b.tokens) for a in self.evidence for b in other.evidence)
        return best if best >= threshold else None

    def _ruled_accepts(
        self,
        other: _Cluster,
        threshold: float,
        ratio: float,
        strict: frozenset[str],
        rulings: _Rulings,
    ) -> float | None:
        """`accepts` under overrides (`_Rulings`); shared shops are already refused."""
        best: float | None = None
        for member, ev in zip(other.members, other.evidence, strict=True):
            if rulings.never_with(member.id, self.members):
                return None
            for known_member, known in zip(self.members, self.evidence, strict=True):
                score = rulings.score(member.id, ev, known_member.id, known)
                if score is not None and (best is None or score > best):
                    best = score
                if rulings.forced(member.id, known_member.id):
                    continue
                if values_conflict(ev.values, known.values):
                    return None
                if _forms_conflict(ev.form, known.form, strict):
                    return None
                if _prices_apart(member.price, known_member.price, ratio):
                    return None
        return best if best is not None and best >= threshold else None

    def absorb(self, other: _Cluster) -> None:
        for listing, ev in zip(other.members, other.evidence, strict=True):
            self.add(listing, ev)


def _new_cluster(listing: Listing, ev: _Evidence) -> _Cluster:
    return _Cluster(
        evidence=[ev],
        prices=[listing.price] if listing.price is not None else [],
        members=[listing],
        suppliers={listing.supplier_id},
    )


def _subcluster(
    mpn_key: str,
    items: list[Listing],
    domain: str | None = None,
    current: dict[uuid.UUID, uuid.UUID | None] | None = None,
    rulings: _Rulings | None = None,
    refused: dict[Pair, str] | None = None,
) -> dict[str, list[Listing]]:
    """Split a shared-identifier group into sub-products by corroborating evidence.

    An extracted identifier is evidence, not proof. It is pulled from a title, so
    it also matches titles that merely *reference* the part — "bracket for SG90",
    "robot arm kit with 4x SG90" — and merging those produces a product page with
    a mounting bracket inside a servo.

    So two listings sharing an identifier are only treated as the same product
    when their **titles** agree that they are the same thing. Price is not
    evidence of identity: an extracted identifier is often a family prefix
    ("ESP32", "ESP8266", "CR2025") rather than a part, and within a family
    everything costs about the same, so price agreed with everything. Letting it
    merge on its own put an MP3 player, a battery shield and a SIM800L module
    inside one ESP32 board — 22 offers spanning 99 to 850 EGP.

    Price still gets a veto. Identical titles priced 15x apart are a pack and a
    single unit, and merging them publishes a price range that is false.

    **Incumbency.** Clustering is greedy, so the order listings are placed in
    decides which of two incompatible listings seeds a cluster and captures the
    members silent on their difference. Placed in plain (source, external id)
    order, one newcomer whose title contradicts a settled product — the
    marketplace's "1N5817 1A 30V" against a four-shop 1N5817 (a 20 V part) —
    sorted ahead of it and broke it in three. So listings are placed in passes,
    each in a fixed order:

    1. **Incumbents**: every product that already holds two or more of these
       listings, not counting stated-only ones (pass 5), is rebuilt as a
       cluster from its own members, largest first (`current` gives each
       listing's product, followed through any merge; its stored `product_id`
       when not given). Members are placed fewest conflicts first (the seed
       is the one that contradicts the fewest others; on a tie, the natural
       key decides), so a wrong product keeps its consistent majority,
       and each must still pass every veto against those placed: a wrong merge
       from before still splits, and what will not fit becomes a newcomer.
       Conflicts are counted, not weighed: when the wrong side of a product
       has more listings than the right one, the right one is evicted. That is
       bounded — evicted listings are placed again as newcomers and re-form
       their own product — but it can move an id to the wrong side.
    2. Those clusters merge with one another where every veto allows it (how a
       rule change joins two existing products).
    3. **Newcomers** — no product yet, alone in theirs (stated-only members
       aside), or evicted in pass 1 —
       join the cluster they best match without contradicting it, or start one.
       Only those whose title names the identifier, here.
    4. The merge of pass 2 once more, over everything, largest first.
    5. **Stated-only listings** — whose identifier is absent from the title,
       read from a slug code or a "Model" row — whether or not they have a
       product, placed as in pass 3, then the merge once more. Placed earlier,
       one sitting in a cluster silent on a value (a 30 V diode among titles
       that state no voltage) kept that cluster from merging with the rest of
       its product.

    One rebuild converges: the next changes nothing. A rebuild from scratch
    gives the same groups as one from stored product ids when those ids came
    from these rules over these listings; otherwise incumbency deliberately
    lets history win (a contradicting newcomer loses to a settled product). A
    product whose only corroboration is a stated-only member is not settled:
    a newcomer whose title names the part can take its titled member.

    On a first build nobody has a product, so passes 3 to 5 only.

    6. **AI pairs** (`rulings.ai`), only when an AI "same" decision falls in
       the group: `_ai_phase` joins whole clusters, with every veto against
       every member and the P14 group check. Passes 1 to 5 never see them, so
       a product an AI pair joined is rebuilt by the rules alone first (its
       AI-joined members evicted) and joined again here if still allowed.

    **Overrides** (`rulings`, see `_Rulings`) act in every pass: a never_merge
    pair is a veto like the others (and a conflict when an incumbent's members
    are ordered), a must_merge pair a match that needs no title agreement.
    When a must_merge joined several keys' groups into this one, `rulings.base`
    holds each listing's own key, title agreement admits only within a key,
    and each result is keyed after its first member's own key (bare when that
    listing is alone, as it would be without the ruling).

    A group's key depends only on its membership (it is named after the member
    first in natural order), so reaching the same groups another way gives the
    same keys. Ids are matched by membership (`plan_identity`) in any case; only
    undoing a merge reads an absorbed product's stored key.
    """
    profile = get_profile(domain)
    threshold = profile.cluster_threshold
    max_ratio = profile.merge_price_ratio
    # Deterministic order so cluster assignment (and keys) are stable across runs.
    # External ids are only unique within a source, so two shops' "1234" would
    # otherwise fall back to whatever order the query happened to return.
    ordered = sorted(items, key=_natural_order)
    strict = profile.accessory_forms

    base_of = rulings.base if rulings is not None else {}

    evidence: dict[uuid.UUID, _Evidence] = {}
    for listing in ordered:
        title = listing.title_en or listing.title_ar
        # Each listing's own spelling of the identifier is taken out of its own
        # title: the key is folded, so "HC-SR04" and "HCSR04" share a group.
        mpn = listing.part_number
        # Groups joined by a ruling may span departments: each listing is read
        # by its own.
        own = listing.domain if base_of else domain
        evidence[listing.id] = _Evidence(
            tokens=_sig_tokens(title, mpn, own),
            values=value_tokens(_without_identifier(title, mpn)),
            form=_form(title, mpn, own),
        )

    # Pass 1: incumbents, each existing product rebuilt from its own members.
    by_product: dict[uuid.UUID, list[Listing]] = defaultdict(list)
    for listing in ordered:
        product_id = current.get(listing.id) if current is not None else listing.product_id
        # A stated-only listing gets no incumbency: it always waits for pass 5,
        # or a product it joined early would keep it against titles that
        # name the part outright. Nor does a listing an AI pair put in its
        # product (`matched_via == "ai"`, as the last regroup wrote it): the
        # rules rebuild the product without it and only the AI phase places
        # it again. Otherwise it could seed the incumbent (it contradicts
        # nobody), evict the rules core, and flip the product every regroup.
        if (
            product_id is not None
            and not _stated_only(listing)
            and getattr(listing, "matched_via", None) != "ai"
        ):
            by_product[product_id].append(listing)
    incumbents = sorted(
        (members for members in by_product.values() if len(members) > 1),
        key=lambda members: (-len(members), _natural_order(members[0])),
    )
    clusters: list[_Cluster] = []
    newcomers: list[Listing] = []
    placed: set[uuid.UUID] = set()
    for members in incumbents:
        # The members that contradict the fewest others go first, the seed
        # among them, so a misfit is what fails, not the majority it sorts
        # ahead of; the natural key breaks ties.
        members = sorted(
            members,
            key=lambda m: (
                sum(
                    _vetoed(m, other, evidence, strict, rulings)
                    for other in members
                    if other is not m
                ),
                _natural_order(m),
            ),
        )
        cluster = _new_cluster(members[0], evidence[members[0].id])
        pending = members[1:]
        # Repeat until nothing more fits: a member may only match the product
        # through one placed after it.
        while pending:
            rest = []
            # One at a time: each is checked against every member already in,
            # including those added earlier in this sweep.
            for listing in pending:
                ev = evidence[listing.id]
                if cluster.similarity(listing, ev, threshold, max_ratio, strict, rulings) is None:
                    rest.append(listing)
                else:
                    cluster.add(listing, ev)
            if len(rest) == len(pending):
                break
            pending = rest
        newcomers += pending  # evicted: placed again in pass 3
        placed.update(listing.id for listing in members)
        clusters.append(cluster)

    # Pass 2: existing products that the current rules say are one.
    clusters = _merge_clusters(clusters, threshold, max_ratio, strict, rulings)

    # Pass 3: newcomers, in the plain order. Those whose title names the
    # identifier are placed and merged first (pass 4); those that have it only
    # as a stated fallback (a "Model" row, a slug code) say less about which part
    # they are, so they come after (pass 5), or one could sit in a cluster silent
    # on a value and keep it from merging with the rest of its product.
    newcomers += [listing for listing in ordered if listing.id not in placed]
    titled = [m for m in newcomers if not _stated_only(m)]
    stated = [m for m in newcomers if _stated_only(m)]
    _place(clusters, titled, evidence, threshold, max_ratio, strict, rulings)

    # Pass 4: the same merge over everything, so one rebuild converges.
    clusters = _merge_clusters(clusters, threshold, max_ratio, strict, rulings)

    # Pass 5: every stated-only listing, with a product or not, then the merge
    # once more.
    if stated:
        _place(clusters, stated, evidence, threshold, max_ratio, strict, rulings)
        clusters = _merge_clusters(clusters, threshold, max_ratio, strict, rulings)

    # The AI phase: only now, with every cluster the rules and the rulings
    # make, may an AI "same" pair join two of them.
    if rulings is not None and rulings.ai:
        clusters = _ai_phase(clusters, max_ratio, strict, rulings, refused)

    # Keys depend on membership alone: named after the member first in natural
    # order, whichever member happened to seed the cluster, and assigned in that
    # order too. So the same groups get the same keys however they were reached
    # (from scratch, by incumbency, after a merge), and a rebuild that changes
    # no membership changes no key.
    named = sorted(
        ((min(cluster.members, key=_natural_order), cluster.members) for cluster in clusters),
        key=lambda pair: _natural_order(pair[0]),
    )
    sizes = Counter(base_of.values())
    result: dict[str, list[Listing]] = {}
    for first, members in named:
        own_key = base_of.get(first.id, mpn_key)
        if base_of and len(members) == 1 and sizes[own_key] == 1:
            # Alone, as it would be without the ruling that joined its group
            # to another: its key is the one it would have had.
            result[own_key] = members
            continue
        sig = "-".join(sorted(evidence[first.id].tokens)) or "base"
        key = f"{own_key}:{sig}"
        if key in result:
            # Variants of one shop often word their titles identically apart from
            # the value ("Thermal Switch NC 40°C" / "… 90°C"), so signatures
            # collide. Disambiguate by that member's own natural key, which
            # survives a re-scrape, rather than by position, which shifts whenever
            # a sibling appears or disappears.
            natural = f"{first.source}:{first.external_id or first.id}"
            key += "~" + hashlib.sha1(natural.encode()).hexdigest()[:10]
        result[key] = members
    return result


def _ai_phase(
    clusters: list[_Cluster],
    ratio: float,
    strict: frozenset[str],
    rulings: _Rulings,
    refused: dict[Pair, str] | None = None,
) -> list[_Cluster]:
    """Join clusters on AI "same" pairs, after the rules have done all they would.

    Each pair, strongest decision first (then by its listing ids, so a
    re-score that renews a decision's id changes nothing), joins its two
    listings' clusters when
    every veto allows it between **every** member of one and every member of
    the other (the same shop, a never_merge, and the department's own vetoes,
    `ai.vetoes`: electronics' values, form and price; a forced must_merge lifts
    the department's for its own pair), and when no confident AI no (P14,
    `rulings.ai_no`) stands between any two of them.

    Run last and against whole clusters, so the outcome does not depend on the
    order listings were placed in, nor on whether the product existed before:
    a first judge's no blocks the join whichever side sorts first, and arriving after an
    AI merge it undoes that merge at the next regroup. The rules' own clusters
    are never split here: the phase only joins. When two pairs compete for one
    listing (X same as M, and as N, M and N apart), the stronger wins; a late
    first judge's no that blocks the winner can let the losing pair merge instead.

    `refused`, when given, receives each pair the phase declined and the veto
    that declined it (`_ai_veto`), for `ai_decisions.effect`; it changes nothing
    here. A pair refused early may still end up together through a later join.
    """
    of: dict[uuid.UUID, int] = {}
    live: dict[int, _Cluster] = {}
    for i, cluster in enumerate(clusters):
        live[i] = cluster
        for member in cluster.members:
            of[member.id] = i
    for a, b in rulings.ai:
        ia, ib = of.get(a), of.get(b)
        if ia is None or ib is None or ia == ib:
            continue
        x, y = live[ia], live[ib]
        veto = _ai_veto(x, y, ratio, strict, rulings)
        if veto is not None:
            if refused is not None:
                refused[(a, b)] = veto
            continue
        keep, gone = (ia, ib) if ia < ib else (ib, ia)
        live[keep].absorb(live[gone])
        for member in live[gone].members:
            of[member.id] = keep
        del live[gone]
    return [live[i] for i in sorted(live)]


#: The vetoes `_ai_veto` names, in the order it checks them. "clusters share a
#: shop" is a shop with a listing on both sides, distinct from `load_ai_same`'s
#: "same shop" (the pair's own two listings are one shop's).
AI_SHARED_SHOP, AI_NEVER_MERGE, AI_FLOOR = "clusters share a shop", "never merge", "judge floor"
AI_VALUES, AI_FORM, AI_PRICE = "values", "form", "price"
#: A pair whose listings' conditions differ (new and used), refused before any
#: cluster is formed (`_group_with_overrides`).
AI_CONDITION = "condition"


def _condition(listing: Listing) -> str:
    return listing.condition or Condition.NEW


def _ai_veto(
    x: _Cluster, y: _Cluster, ratio: float, strict: frozenset[str], rulings: _Rulings
) -> str | None:
    """The first veto or the P14 group check that keeps two whole clusters from
    becoming one product on an AI pair, or None when none does."""
    if x.suppliers & y.suppliers:
        return AI_SHARED_SHOP
    for mx, ex in zip(x.members, x.evidence, strict=True):
        if rulings.never_with(mx.id, y.members):
            return AI_NEVER_MERGE
        for my, ey in zip(y.members, y.evidence, strict=True):
            if pair(mx.id, my.id) in rulings.ai_no:
                return AI_FLOOR
            if rulings.forced(mx.id, my.id):
                continue
            veto = _department_veto(mx, ex, my, ey, ratio, strict, rulings.leaves)
            if veto is not None:
                return veto
    return None


def _department_veto(
    mx: Listing,
    ex: _Evidence,
    my: Listing,
    ey: _Evidence,
    ratio: float,
    strict: frozenset[str],
    leaves: dict,
) -> str | None:
    """The first of the pair's department's vetoes (`ai.vetoes`) that refuses it, by name.

    The shared values, form and price checks read the evidence this module already holds,
    as they always have (so electronics' AI phase is unchanged); the same shop is the
    clusters' check above; any other check is called on the two listings."""
    from makhzan_schemas.ai import vetoes as department_vetoes

    for name, check in department_vetoes.between(mx, my).checks:
        if check is department_vetoes.same_shop:
            continue
        if check is department_vetoes.values:
            hit = values_conflict(ex.values, ey.values)
        elif check is department_vetoes.form:
            hit = _forms_conflict(ex.form, ey.form, strict)
        elif check is department_vetoes.price:
            hit = _prices_apart(mx.price, my.price, ratio)
        else:
            hit = check(mx, my, leaves)
        if hit:
            return name
    return None


def _vetoed(
    a: Listing,
    b: Listing,
    evidence: dict,
    strict: frozenset[str],
    rulings: _Rulings | None = None,
) -> bool:
    """Whether a veto keeps two listings apart (same shop, values, form, or a
    never_merge ruling; a forced must_merge leaves only the same shop)."""
    ea, eb = evidence[a.id], evidence[b.id]
    if rulings is not None:
        if a.supplier_id == b.supplier_id or b.id in rulings.never.get(a.id, ()):
            return True
        if rulings.forced(a.id, b.id):
            return False
    return (
        a.supplier_id == b.supplier_id
        or values_conflict(ea.values, eb.values)
        or _forms_conflict(ea.form, eb.form, strict)
    )


def _merge_clusters(
    clusters: list[_Cluster],
    threshold: float,
    ratio: float,
    strict: frozenset[str],
    rulings: _Rulings | None = None,
) -> list[_Cluster]:
    """Merge clusters every veto allows to merge, largest first, then by their
    seed's natural key; each joins the earlier cluster it best matches."""
    merged: list[_Cluster] = []
    ordered = sorted(clusters, key=lambda c: (-len(c.members), _natural_order(c.members[0])))
    for cluster in ordered:
        best: tuple[float, _Cluster] | None = None
        for target in merged:
            score = target.accepts(cluster, threshold, ratio, strict, rulings)
            if score is not None and (best is None or score > best[0]):
                best = (score, target)
        if best is not None:
            best[1].absorb(cluster)
        else:
            merged.append(cluster)
    return merged


def _place(clusters, listings, evidence, threshold, max_ratio, strict, rulings=None) -> None:
    """Each listing, in the plain order, joins the cluster it best matches
    without contradicting it, or starts one."""
    for listing in sorted(listings, key=_natural_order):
        ev = evidence[listing.id]
        # The best-matching cluster, not the first that will have it: with a
        # shop's variants now kept apart, a listing can be admissible to several
        # sibling clusters and should join the one it most resembles.
        best = None
        for cluster in clusters:
            score = cluster.similarity(listing, ev, threshold, max_ratio, strict, rulings)
            if score is not None and (best is None or score > best[0]):
                best = (score, cluster)
        if best is not None:
            best[1].add(listing, ev)
        else:
            clusters.append(_new_cluster(listing, ev))


def _natural_order(listing: Listing) -> tuple[str, str]:
    return (listing.source, listing.external_id or str(listing.id))


def representative_key(listing: Listing) -> tuple:
    """How `representative` ranks a listing, lowest first: in stock, then has an
    English title, then has a photo, then cheapest.

    Exposed so that anything which must agree with the ranking (the API's
    fallback breaking a tie) reads this key rather than a second copy of it.
    """
    return (
        0 if listing.stock_signal == StockSignal.IN_STOCK else 1,
        0 if listing.title_en else 1,
        0 if listing.images else 1,
        listing.price if listing.price is not None else Decimal("Infinity"),
    )


def representative(items: Sequence[Listing]) -> Listing:
    """Pick the best listing to represent the product (`representative_key`):
    in stock, then has an English title, then has a photo, then cheapest.

    The product's title, brand, category and domain are all copied from it, and
    the product page's shop view picks it on a plain load
    (`representative_listing_id`, and the API's fallback for a product not
    rebuilt since that column came). The one place this ranking lives: nothing
    else re-implements it. The product's photo is chosen by the same key among
    the listings that have one (`_pictured`): the pick's own when it has one.

    Owner decisions (November 2026). Stock first: with the photo first, an
    out-of-stock listing that was the only one with a photo became the plain
    load's pick, so the page's default buttons opened a shop that had none
    while another had it in stock. Then the English title, ahead of the photo,
    so a pictured listing titled only in Arabic does not name the product while
    an English one is in stock. Stock still outranks the title: when the only
    in-stock listing is titled only in Arabic, it names the product.

    A min() with no tie-break: on a tied key the first in `items` wins, so the
    result depends on their order.
    """
    return min(items, key=representative_key)


def _pictured(items: list[Listing]) -> Listing | None:
    """The listing whose first photo is the product's: of the listings that
    have a photo, the best by the representative's ranking
    (`representative_key`), so an in-stock shop's photo wins over an
    out-of-stock one's. The representative's own when it has one (it ranks
    first); null when no listing has a photo.

    Owner decision (November 2026). With the English title ranked ahead of the
    photo, the representative can be an in-stock English listing with no
    photo; this used to fall back to the first pictured listing in group
    order, even one out of stock.
    """
    return min((i for i in items if i.images), key=representative_key, default=None)


def _group_listings(
    listings: list[Listing],
    current: dict[uuid.UUID, uuid.UUID | None] | None = None,
    overrides: Overrides | None = None,
    ai: AiSame | None = None,
    refused: dict[Pair, str] | None = None,
) -> dict[str, list[Listing]]:
    """Two-phase grouping: base key, then sub-cluster ambiguous family groups.

    `overrides` are a person's rulings (`_Rulings`). A must_merge between two
    listings of different keys joins their groups into one, sub-clustered
    together, so the ruling can admit the pair; title agreement still admits
    only within a key. `ai` are AI "same" pairs, joined and admitted the same
    way at a lower rank, with the P14 group check. With neither, grouping is
    exactly what it was before either existed. `refused` collects the AI
    pairs the AI phase declined, with the veto (`_ai_phase`).
    """
    base: dict[str, list[Listing]] = defaultdict(list)
    for listing in listings:
        key = base_key(
            listing.part_number,
            listing.source,
            listing.external_id,
            listing.id,
            listing.domain,
            listing.condition,
        )
        base[key].append(listing)

    if overrides or ai:
        return _group_with_overrides(
            base, current, overrides or Overrides(), ai or AiSame(), refused
        )

    groups: dict[str, list[Listing]] = {}
    for key, items in base.items():
        # A shared-identifier key is scoped to one domain, so a group's listings
        # share it; take it from the first and let the profile decide.
        domain = items[0].domain if items else None
        # Every shared-identifier group is corroborated, not just a hardcoded
        # list of "ambiguous" families. That list was unmaintainable by
        # construction — SG90 and CR10 were never on it, and there is no reason
        # to expect the next one to be either.
        if key.startswith("mpn:") and len(items) > 1:
            groups.update(_subcluster(key, items, domain, current))
        else:
            groups[key] = items
    return groups


def _group_with_overrides(
    base: dict[str, list[Listing]],
    current: dict[uuid.UUID, uuid.UUID | None] | None,
    overrides: Overrides,
    ai: AiSame | None = None,
    refused: dict[Pair, str] | None = None,
) -> dict[str, list[Listing]]:
    """`_group_listings` under rulings and AI pairs: keys joined by a
    must_merge or an AI "same" are sub-clustered as one group; every other
    group as before, with whatever never_merge rulings fall inside it."""
    ai = ai or AiSame()
    by_listing = _index_overrides(overrides)
    key_of = {listing.id: key for key, items in base.items() for listing in items}
    # Every key's listings share one condition (`base_key`).
    condition_of = {key: _condition(items[0]) for key, items in base.items()}
    parent: dict[str, str] = {}

    def find(key: str) -> str:
        while parent.get(key, key) != key:
            key = parent[key]
        return key

    for a, b in sorted(overrides.must | ai.pairs, key=lambda p: (str(p[0]), str(p[1]))):
        ka, kb = key_of.get(a), key_of.get(b)
        if ka is None or kb is None or ka == kb:
            continue  # a listing not active, or one key already
        if condition_of[ka] != condition_of[kb]:
            # A used listing never joins a new product, ruled or matched by AI.
            if refused is not None and (a, b) in ai.pairs:
                refused[(a, b)] = AI_CONDITION
            continue
        ra, rb = find(ka), find(kb)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    joined: dict[str, set[str]] = defaultdict(set)
    for key in parent:
        joined[find(key)].add(key)

    groups: dict[str, list[Listing]] = {}
    for key, items in base.items():
        root = find(key)
        if root in joined:
            keys = sorted(joined[root] | {root})
            if key != keys[0]:
                continue  # sub-clustered with the first of its keys
            items = [listing for k in keys for listing in base[k]]
            first = min(items, key=_natural_order)
            # Known limit: a must_merge may join listings of two departments,
            # and the group then takes its threshold, price ratio and strict
            # (accessory) forms from the first listing's profile. Each
            # listing's evidence is still read by its own department.
            own = {listing.id: key_of[listing.id] for listing in items}
            rulings = _rulings(items, by_listing, own, ai)
            groups.update(
                _subcluster(key_of[first.id], items, first.domain, current, rulings, refused)
            )
        elif key.startswith("mpn:") and len(items) > 1:
            domain = items[0].domain if items else None
            groups.update(
                _subcluster(
                    key, items, domain, current, _rulings(items, by_listing, None, ai), refused
                )
            )
        else:
            groups[key] = items
    return groups


def _attribute(
    groups: dict[str, list[Listing]],
    rules_groups: dict[str, list[Listing]],
    ai: AiSame,
) -> dict[uuid.UUID, tuple[str, int | None]]:
    """How each listing came to its group: ("rules", None) or ("ai", decision id).

    "An AI decision the rules alone would not have made" (`matching`): each
    final group's members are partitioned by the group the rules alone
    (`rules_groups`, the same regroup without AI pairs) put them in. The
    **core** is the largest part, a tie going to the part holding the
    earliest-seen listing (as `plan_identity` breaks ties); its members are
    "rules". Every other part is "ai", with the decision of the AI pair by
    which it is reached from the core, walking AI pairs between parts in
    decision-id order. A part no AI pair reaches (moved by AI's influence on
    the greedy clustering rather than by a pair of its own) is "ai" with no
    decision.
    """
    rule_of = {listing.id: key for key, items in rules_groups.items() for listing in items}
    out: dict[uuid.UUID, tuple[str, int | None]] = {}
    for items in groups.values():
        parts: dict[str, list[Listing]] = defaultdict(list)
        for listing in items:
            parts[rule_of.get(listing.id, f"~{listing.id}")].append(listing)
        if len(parts) == 1:
            for listing in items:
                out[listing.id] = ("rules", None)
            continue
        core = min(
            parts,
            key=lambda k: (-len(parts[k]), min(_listing_order(m) for m in parts[k]), k),
        )
        part_of = {listing.id: k for k, members in parts.items() for listing in members}
        edges = sorted(
            (decision_id, part_of[a], part_of[b])
            for (a, b), decision_id in ai.ids.items()
            if a in part_of and b in part_of and part_of[a] != part_of[b]
        )
        reached: dict[str, int | None] = {core: None}
        grew = True
        while grew:
            grew = False
            for decision_id, pa, pb in edges:
                for here, there in ((pa, pb), (pb, pa)):
                    if here in reached and there not in reached:
                        reached[there] = decision_id
                        grew = True
        for key, members in parts.items():
            via = ("rules", None) if key == core else ("ai", reached.get(key))
            for listing in members:
                out[listing.id] = via
    return out


#: What a shop's title under a code says once the code is taken out: its other
#: words, and its values (as sorted pairs, so it can sit in a set).
_TitleEvidence = tuple[frozenset[str], tuple]


def _different_products(titles: set[_TitleEvidence]) -> bool:
    """Whether a shop's titles under one code name more than one product.

    - Different words, apart from the code and the values: always. Even one
      title that only *adds* words is another product as often as not — the
      printer and "the printer hotend", a drill and "+ 2 core bits", J47TK and
      J47TK-S — so a title is the same product only when it says exactly the
      same thing. The single exemption is a title that is nothing but the code
      (and values): it says nothing another could contradict.
    - The same words and values that differ without conflicting: the value veto
      cannot keep those apart across shops (SCT-013 "100A/1V" against
      "100A/50mA" states volts on one side and nothing on the other), so the
      code cannot be trusted either. Values that do conflict ("200ml" against
      "330ml") are one product in two sizes, which the value veto separates.
    """
    entries = sorted(titles, key=lambda e: (sorted(e[0]), repr(e[1])))
    words = {w for w, _ in entries if w}
    if len(words) > 1:
        return True
    for i, (wa, va) in enumerate(entries):
        for wb, vb in entries[i + 1 :]:
            if wa == wb and va != vb and not values_conflict(dict(va), dict(vb)):
                return True
    return False


def assign_identifiers(listings: list[Listing]) -> int:
    """Set every listing's `part_number` from its department's rules; returns how
    many changed.

    Each listing offers its candidates, best first
    (`DomainProfile.identifier_candidates`): what its title names, then what its
    shop states. It takes the first one the **family guard** does not refuse.

    The guard is evidence, not a list. A model code is a family, not a product,
    when one shop's own catalogue lists several different products under it:
    FC-40 male, female and angled; RL-601S Plus, Mini and Universal; the parts a
    3D-printer shop names after the CR-10 they fit. A shop lists two SKUs because
    they differ, so two of its listings carrying one code under different titles
    prove the code covers more than one product, and no shop may then group on
    it. Titles are compared with their values and the code taken out
    (`values.without_values`): "WD-40 Spray 200ml" and "WD-40 Spray 330ml" are
    one product in two sizes, which the value veto keeps apart, not a family.
    Any other difference in wording does make a family, including a title that
    only adds words ("CR-10 3D Printer" and "CR-10 3D Printer Hotend"); see
    `_different_products`. Only model codes are checked
    (`Identifier.family_checked`): a bearing designation or an O-ring size names
    one product by a published standard.

    A part number the adapter itself supplied (`attributes.adapter_part_number`)
    is used ahead of every rule, and family-checked like any model code: a shop
    reusing one SKU under different titles makes it no identity, and the
    listing then has none.

    This is the only writer of `part_number` on a stored listing (a sweep keeps
    the stored value), so on an unchanged catalogue it changes nothing.
    """
    candidates: dict[uuid.UUID, tuple[str, list]] = {}
    titles: dict[tuple[str, str, uuid.UUID], set[_TitleEvidence]] = defaultdict(set)
    for listing in listings:
        domain = listing.domain or DEFAULT_DOMAIN
        title = listing.title_en or listing.title_ar
        attributes = listing.attributes if isinstance(listing.attributes, dict) else {}
        given = attributes.get("adapter_part_number")
        if isinstance(given, str) and given.strip():
            # The adapter's own code, instead of every rule, but family-checked
            # like a title's: a shop SKU reused under different titles (one
            # bulb and a 10-pack) names no one product, and is dropped. The
            # title's codes are not offered beside it: a shop whose SKU tells
            # the B500 tool from its kit "Kit-B500-1" would otherwise make
            # "B500" a family by the kit's title.
            found = [Identifier(given.strip(), family_checked=True)]
        else:
            found = get_profile(domain).identifier_candidates(title, attributes)
        candidates[listing.id] = (domain, found)
        # Every listing naming the code is evidence, whichever rule read it;
        # only a family-checked identifier is ever refused on that evidence.
        for identifier in found:
            rest = _without_identifier(title, identifier.value)
            words = frozenset(_TOKEN.findall(without_values(rest)))
            values = tuple(sorted(value_tokens(rest).items()))
            titles[(domain, identifier.key, listing.supplier_id)].add((words, values))
    families = {
        (domain, key) for (domain, key, _), seen in titles.items() if _different_products(seen)
    }

    changed = 0
    for listing in listings:
        domain, found = candidates[listing.id]
        chosen = next(
            (
                identifier
                for identifier in found
                if not (identifier.family_checked and (domain, identifier.key) in families)
            ),
            None,
        )
        value = chosen.value if chosen else None
        if listing.part_number != value:
            listing.part_number = value
            changed += 1
    return changed


# ---------------------------------------------------------------------------
# Identity: which existing product each group is
# ---------------------------------------------------------------------------


@dataclass
class IdentityPlan:
    """What a regroup does to product ids, decided before anything is written.

    `_group_listings` says which listings form one product; this says which
    existing product each of those groups *is*, so that ids survive the regroup
    (docs/decisions/0004-stable-product-ids.md).
    """

    #: Group key → the existing product it keeps, or None for a new product.
    assigned: dict[str, uuid.UUID | None]
    #: Absorbed product → survivor. The absorbed id now redirects.
    merges: dict[uuid.UUID, uuid.UUID]
    #: (product, group key) for each part of a product's offers that left it for
    #: another group. The product itself keeps its core.
    splits: list[tuple[uuid.UUID, str]]
    #: Products none of whose offers is active any more.
    emptied: list[uuid.UUID]
    #: Emptied products that have an active offer again, and keep their id.
    revived: list[uuid.UUID]
    #: Merged-away product → the survivor it is taken back from: the group it
    #: last was has formed again, so the merge is undone and the id is live.
    unmerged: dict[uuid.UUID, uuid.UUID]
    #: Active offers each existing product carried into the regroup.
    offers_before: dict[uuid.UUID, int]


def _listing_order(listing: Listing) -> tuple:
    """Earliest-seen first; the natural key breaks ties, so the order is total."""
    seen = listing.first_seen_at
    return (seen.timestamp() if seen else float("inf"), *_natural_order(listing), str(listing.id))


def plan_identity(
    groups: dict[str, list[Listing]],
    current: dict[uuid.UUID, uuid.UUID | None],
    created: dict[uuid.UUID, datetime],
    delisted: set[uuid.UUID],
    dormant: dict[str, list[tuple[uuid.UUID, uuid.UUID, datetime | None]]] | None = None,
) -> IdentityPlan:
    """Match target groups to the products their listings already belong to.

    `current` is each listing's product before the regroup, already followed
    through any merge; `created` is every product that can still be matched
    (listed or emptied, not merged away), with when it was created; `delisted`
    is the emptied ones among them; `dormant` is the merged-away products by
    the group key they last had, as (id, merged into, created).

    - **Undo** comes first: a group formed only of one product's offers that is
      exactly the group a product merged into it last was gets that merged-away
      id back, provided the product keeps another part.
    - A product's **core** is, of what is left, the group holding most of its
      active offers; ties go to the group holding its earliest-seen listing.
      The product keeps its id there.
    - A group that is the core of several products is a **merge**. The survivor
      is the one that carried more active offers into the regroup, then the
      older; the rest redirect to it.
    - A product's offers that fall into groups other than its core are a
      **split**: they go to whatever product that group is, a new one if it is
      no one's core.
    - A group that is no one's core is a new product.
    - A product with no active offer left is **emptied**, never deleted.

    Pure and deterministic: the same inputs give the same plan, whatever order
    a query returned rows in.
    """
    tally: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    earliest: dict[uuid.UUID, dict[str, tuple]] = defaultdict(dict)
    for key, items in groups.items():
        for listing in items:
            product_id = current.get(listing.id)
            if product_id is None or product_id not in created:
                continue
            tally[product_id][key] += 1
            order = _listing_order(listing)
            if key not in earliest[product_id] or order < earliest[product_id][key]:
                earliest[product_id][key] = order

    offers_before = {product_id: sum(keys.values()) for product_id, keys in tally.items()}

    # Undo first. A part of a product's offers that forms exactly the group a
    # product merged into it last was goes back to that id: a rule tried and
    # reverted, or an offer gone for a while and back, then leaves every id
    # where it was instead of minting new ones beside redirects. Only while the
    # product keeps another part, so a product people were sent to never turns
    # into "no longer listed" because its offers moved back.
    assigned: dict[str, uuid.UUID | None] = {}
    unmerged: dict[uuid.UUID, uuid.UUID] = {}
    remaining = {product_id: set(keys) for product_id, keys in tally.items()}
    for key in sorted(groups):
        sources = {current.get(listing.id) for listing in groups[key]} - {None}
        if len(sources) != 1:
            continue
        (into,) = sources
        if into not in remaining or len(remaining[into]) < 2:
            continue
        candidates = sorted(
            (_when(when), str(product_id), product_id)
            for product_id, merged_into, when in (dormant or {}).get(key, ())
            if merged_into == into
        )
        if candidates:
            product_id = candidates[0][2]
            assigned[key] = product_id
            unmerged[product_id] = into
            remaining[into].discard(key)

    core: dict[uuid.UUID, str] = {
        product_id: min(
            remaining[product_id],
            key=lambda k, p=product_id, n=keys: (-n[k], earliest[p][k], k),
        )
        for product_id, keys in tally.items()
    }

    claimants: dict[str, list[uuid.UUID]] = defaultdict(list)
    for product_id, key in core.items():
        claimants[key].append(product_id)

    merges: dict[uuid.UUID, uuid.UUID] = {}
    for key in groups:
        if key in assigned:
            continue
        claims = claimants.get(key)
        if not claims:
            assigned[key] = None
            continue
        survivor = min(claims, key=lambda p: (-offers_before[p], _when(created[p]), str(p)))
        assigned[key] = survivor
        for product_id in sorted(claims, key=str):
            if product_id != survivor:
                merges[product_id] = survivor

    splits = sorted(
        (
            (product_id, key)
            for product_id, keys in tally.items()
            for key in keys
            if key != core[product_id]
        ),
        key=lambda pair: (str(pair[0]), pair[1]),
    )
    emptied = sorted((p for p in created if p not in tally and p not in delisted), key=str)
    revived = sorted((p for p in assigned.values() if p is not None and p in delisted), key=str)
    return IdentityPlan(
        assigned=assigned,
        merges=merges,
        splits=splits,
        emptied=emptied,
        revived=revived,
        unmerged=unmerged,
        offers_before=offers_before,
    )


def _when(moment: datetime | None) -> float:
    """A sortable creation time; one not yet known sorts last (newest)."""
    return moment.timestamp() if moment else float("inf")


def _resolve(
    product_id: uuid.UUID | None, merged_into: dict[uuid.UUID, uuid.UUID]
) -> uuid.UUID | None:
    """Follow a merged-away product to the one it became.

    Normally one hop, since every merge repoints what led to the absorbed
    product; bounded so that a corrupt chain cannot loop.
    """
    for _ in range(8):
        if product_id is None or product_id not in merged_into:
            return product_id
        product_id = merged_into[product_id]
    return product_id


#: Postgres advisory lock key held, for the rest of the transaction, by anything
#: that rewrites which products exist: a regroup and redirect retirement.
PRODUCTS_LOCK_KEY = 0x6D616B687A616E  # "makhzan"


async def lock_products(session: AsyncSession) -> None:
    """Wait for, then hold until commit or rollback, the products lock.

    Two regroups at once would each mint a product for the same new group, and
    with permanent ids neither would ever go away. The worker's `_REBUILD_LOCK`
    only covers its own jobs; `worker.regroup` and `./makhzan retire` run in
    processes of their own, so the lock is the database's.
    """
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": PRODUCTS_LOCK_KEY})


async def rebuild_products(
    session: AsyncSession,
    *,
    dry_run: bool = False,
    reidentify: bool = False,
    ai_preview: bool = False,
) -> dict:
    """Regroup active listings into products, keeping every product's id.

    Only listings of listed sources (`Listing.is_public`): a hidden source is
    crawled but grouped into nothing, as though its listings were archived.

    Groups are computed exactly as before (`_group_listings`, every veto
    intact); `plan_identity` then decides which existing product each group is.
    Nothing is deleted: a product whose offers joined another is marked
    `merged_into` it, and one whose offers are all gone is marked `delisted_at`.
    Each merge, split, emptying and revival is recorded in `product_events`;
    one a person's ruling bears on (`grouping_overrides`) cites the ruling's id
    under `overrides` in its detail, and one that undoes a removed ruling's
    effect cites it under `removed_overrides` (`_cite_overrides`). Each
    ruling's `status` is then written (`override_status`), and, in a live
    regroup that is not a dry run, each standing "same" decision's `effect`
    (`ai.decisions.record_effects`), in its own transaction after the
    rebuild has committed (`_record_ai_effects`), so it can never cost it.

    `reidentify` first re-reads every active listing's identifier with the
    current rules and the family guard (`assign_identifiers`): what makes a rule
    change, or a second shop selling a code, take effect without a re-crawl.

    **AI decisions** (`makhzan_schemas.ai`) are read only when the AI matching
    mode is `live` (`ai.mode`): standing "same" pairs (`load_ai_same`), joined
    in a final phase after the rules and the rulings (`_ai_phase`), every one
    of today's vetoes intact, plus the P14 group check. Each listing's
    `matched_via` and `matched_ai_decision_id` are written here and only here
    (`_attribute`); merges and splits an AI pair carries out cite its decision
    under `ai_decisions`. With no AI pair read, groups are exactly what they
    would be without AI matching. `ai_preview` (dry runs only) reads standing
    decisions whatever the mode: what going live would do, which is how the
    backlog's groupings are reviewed on a local copy (owner decision P4).

    `dry_run` applies everything inside the transaction and then rolls it back:
    the counts returned are what a real run would do, and nothing is kept.
    """
    if ai_preview and not dry_run:
        raise ValueError("ai_preview reads decisions whatever the mode: a dry run only")
    await lock_products(session)
    listings = (
        (
            await session.execute(
                select(Listing)
                # A hidden source's listings (`listed = false`) are not grouped:
                # they make, join and change no product. One that belonged to a
                # product leaves it as an archived one does, keeping its
                # `product_id`, so its product is emptied if nothing else
                # offers it and revives if the source is listed again.
                .where(Listing.is_public())
                .options(selectinload(Listing.supplier))
                # Group order follows query order (the first listing names a
                # group's domain); a fixed order keeps a rebuild reproducible.
                .order_by(Listing.source, Listing.external_id, Listing.id)
            )
        )
        .scalars()
        .all()
    )
    reidentified = assign_identifiers(listings) if reidentify else 0
    products = {p.id: p for p in (await session.execute(select(Product))).scalars().all()}
    merged_into = {p.id: p.merged_into for p in products.values() if p.merged_into is not None}
    matchable = {p.id: p.created_at for p in products.values() if p.merged_into is None}
    delisted = {p.id for p in products.values() if p.merged_into is None and p.delisted_at}
    current = {listing.id: _resolve(listing.product_id, merged_into) for listing in listings}
    # Grouping reads the products listings belong to now (incumbency).
    # Standing rulings, and removed ones whose removal no regroup has yet
    # carried out (cited on the change that undoes them, then marked removed).
    ruling_rows = list(
        await session.scalars(
            select(GroupingOverride)
            .where(
                GroupingOverride.removed_at.is_(None)
                | GroupingOverride.status.is_distinct_from("removed")
            )
            .order_by(GroupingOverride.id)
        )
    )
    standing = [row for row in ruling_rows if row.removed_at is None]
    removed = [row for row in ruling_rows if row.removed_at is not None]
    overrides = Overrides.of(standing)
    mode = await ai_mode(session)
    ai = await load_ai_same(session, overrides) if ai_preview or mode == LIVE else AiSame()
    # With no AI pair, the very call grouping always made.
    refused: dict[Pair, str] = {}
    groups = (
        _group_listings(listings, current, overrides, ai, refused)
        if ai
        else _group_listings(listings, current, overrides)
    )
    # Who put each listing in its group: the rules alone, or an AI pair. Only
    # worth a second, rules-only grouping when an AI pair was read.
    attribution = (
        _attribute(groups, _group_listings(listings, current, overrides), ai) if ai else {}
    )
    for listing in listings:
        via, decision_id = attribution.get(listing.id, ("rules", None))
        # NULL already reads as "rules" (`matching.matched_by`): no need to
        # write tens of thousands of rows to say so.
        if listing.matched_via is None and via == "rules" and decision_id is None:
            continue
        if listing.matched_via != via:
            listing.matched_via = via
        if listing.matched_ai_decision_id != decision_id:
            listing.matched_ai_decision_id = decision_id
    dormant: dict[str, list[tuple[uuid.UUID, uuid.UUID, datetime | None]]] = defaultdict(list)
    for p in products.values():
        if p.merged_into is not None:
            dormant[p.group_key].append((p.id, p.merged_into, p.created_at))

    plan = plan_identity(groups, current, matchable, delisted, dormant)
    cited = _Cited()
    _cite_overrides(
        cited,
        "overrides",
        _by_kind(standing, "never_merge"),
        _by_kind(standing, "must_merge"),
        groups,
        current,
        plan,
    )
    _cite_overrides(
        cited,
        "removed_overrides",
        _by_kind(removed, "must_merge"),
        _by_kind(removed, "never_merge"),
        groups,
        current,
        plan,
    )
    if ai:
        _cite_overrides(cited, "ai_decisions", {}, ai.ids, groups, current, plan)

    now = datetime.now(UTC)
    changed = created = 0
    group_product: dict[str, Product] = {}
    for key, items in groups.items():
        existing = plan.assigned[key]
        if existing is None:
            # The id is set here rather than on flush, so the listings and the
            # events below can point at it straight away.
            product = Product(id=uuid.uuid4(), group_key=key)
            session.add(product)
            before = None
            created += 1
        else:
            product = products[existing]
            # A revived or un-merged product's page comes back, whatever its
            # aggregates say.
            hidden = product.delisted_at is not None or product.merged_into is not None
            before = None if hidden else _visible(product)
            product.delisted_at = None
            product.merged_into = None
            product.merged_at = None
        group_product[key] = product

        rep = representative(items)
        product.representative_listing_id = rep.id
        product.group_key = key
        product.part_number = items[0].part_number if key.startswith("mpn:") else None
        product.domain = rep.domain
        # One condition per group (`base_key`, `_group_with_overrides`).
        product.condition = _condition(rep)
        product.title_en = rep.title_en
        product.title_ar = rep.title_ar
        product.brand = rep.brand
        product.category_id = rep.category_id
        product.supplier_name = rep.supplier.name if rep.supplier else None
        pictured = _pictured(items)
        product.image = pictured.images[0] if pictured else None
        # The photo's own shop, read off the listing it was taken from: the
        # badge on it names whose photo it is, which is not always the shop
        # `supplier_name` names.
        product.image_supplier_id = pictured.supplier_id if pictured else None
        product.offer_count = len(items)
        product.supplier_count = len({i.supplier_id for i in items})
        # The price a result card shows, sorts and filters by, and what the
        # page says about its low end: one pass, makhzan_schemas.pricing. Fresh
        # in-stock offers by their price of one (cheapest in-stock option
        # included, on request left out); out-of-date ones only when no offer
        # is fresh, so a card never quotes a stale shop's cheaper price while
        # the product page leads with the fresh one.
        priced = summarize_prices(items, now)
        product.min_price = priced.min_price
        product.max_price = priced.max_price
        product.min_price_listing_id = priced.listing_id
        product.min_price_supplier_id = priced.supplier_id
        product.min_price_option = priced.option
        product.min_price_quantity = priced.quantity
        product.price_each = priced.each
        product.on_request_count = priced.on_request
        product.in_stock = any(i.stock_signal == StockSignal.IN_STOCK for i in items)
        verified = [i.last_verified_at for i in items if i.last_verified_at]
        product.last_verified_at = max(verified) if verified else None
        if before is None or _visible(product) != before:
            product.content_changed_at = now
            changed += 1
        for listing in items:
            listing.product_id = product.id

    events = [
        ProductEvent(
            product_id=product_id,
            kind=ProductEventKind.REVIVED,
            detail={"group_key": products[product_id].group_key},
        )
        for product_id in plan.revived
    ]
    # Un-merged: the id was a redirect and is a product again.
    events += [
        ProductEvent(
            product_id=product_id,
            kind=ProductEventKind.REVIVED,
            other_id=survivor_id,
            detail=cited.on(
                ("unmerged", product_id),
                {"group_key": products[product_id].group_key, "unmerged": True},
            ),
        )
        for product_id, survivor_id in sorted(plan.unmerged.items(), key=lambda kv: str(kv[0]))
    ]
    events += [
        ProductEvent(
            product_id=product_id,
            kind=ProductEventKind.SPLIT,
            other_id=group_product[key].id,
            detail=cited.on(
                ("split", product_id, key), {"group_key": key, "offers": len(groups[key])}
            ),
        )
        for product_id, key in plan.splits
    ]

    for absorbed_id, survivor_id in plan.merges.items():
        absorbed = products[absorbed_id]
        absorbed.merged_into = survivor_id
        absorbed.merged_at = now
        _withdraw(absorbed)
        events.append(
            ProductEvent(
                product_id=absorbed_id,
                kind=ProductEventKind.MERGE,
                other_id=survivor_id,
                detail=cited.on(
                    ("merge", absorbed_id),
                    {
                        "group_key": products[survivor_id].group_key,
                        "offers_before": plan.offers_before.get(absorbed_id, 0),
                        "survivor_offers_before": plan.offers_before.get(survivor_id, 0),
                    },
                ),
            )
        )
    if plan.merges:
        # One hop: whatever led to an absorbed product now leads to its survivor.
        for product in products.values():
            if product.merged_into in plan.merges:
                product.merged_into = plan.merges[product.merged_into]
        for absorbed_id, survivor_id in plan.merges.items():
            await session.execute(
                update(ProductRedirect)
                .where(ProductRedirect.new_id == absorbed_id)
                .values(new_id=survivor_id)
            )

    for product_id in plan.emptied:
        product = products[product_id]
        product.delisted_at = now
        product.content_changed_at = now
        _withdraw(product)
        events.append(
            ProductEvent(
                product_id=product_id,
                kind=ProductEventKind.EMPTIED,
                detail={"group_key": product.group_key},
            )
        )

    session.add_all(events)
    _record_statuses(ruling_rows, listings, groups, overrides, now)
    # What became of each standing "same" decision is recorded only in a real,
    # live regroup (a dry run, the preview included, records none), after the
    # rebuild has committed (below). Read the groups now, before the commit
    # expires the listings.
    record = mode == LIVE and not dry_run
    group_of = (
        {listing.id: key for key, items in groups.items() for listing in items} if record else {}
    )
    await session.flush()
    stats = {
        "products": len(groups),
        "multi_supplier": sum(
            1 for items in groups.values() if len({i.supplier_id for i in items}) > 1
        ),
        "kept": len(groups) - created,
        "created": created,
        "merged": len(plan.merges),
        "split": len({product_id for product_id, _ in plan.splits}),
        "emptied": len(plan.emptied),
        "revived": len(plan.revived),
        "unmerged": len(plan.unmerged),
        "changed": changed,
        "reidentified": reidentified,
        "ai_mode": "preview" if ai_preview else mode,
    }

    if ai or ai_preview:
        group_of = {listing.id: key for key, items in groups.items() for listing in items}
        stats["ai_pairs"] = len(ai.pairs)
        stats["ai_in_effect"] = sum(1 for a, b in ai.pairs if group_of.get(a) == group_of.get(b))
        stats["ai_admitted"] = sum(1 for via, _ in attribution.values() if via == "ai")
        stats["ai_largest"] = max(
            (
                len(items)
                for items in groups.values()
                if any(attribution.get(i.id, ("rules", None))[0] == "ai" for i in items)
            ),
            default=0,
        )
    if dry_run:
        await session.rollback()
    else:
        await session.commit()
    if record:
        stats.update(await _record_ai_effects(session, ai, refused, group_of, now))
    return stats


#: How long recording the effects waits on a row the broker holds.
EFFECTS_LOCK_TIMEOUT = "5s"


async def _record_ai_effects(
    session: AsyncSession,
    ai: AiSame,
    refused: dict[Pair, str],
    group_of: dict[uuid.UUID, str],
    now: datetime,
) -> dict:
    """`ai.decisions.record_effects` in its own short transaction, after the
    regroup has committed: a diagnostic, so a lock conflict with the broker
    (which writes `ai_decisions` meanwhile) or any other failure costs the
    rebuild nothing. It is logged and reported as `ai_effects_error`, and the
    next live regroup records them again."""
    try:
        await session.execute(text(f"SET LOCAL lock_timeout = '{EFFECTS_LOCK_TIMEOUT}'"))
        effects = await record_effects(session, ai, refused, group_of, now)
        await session.commit()
    except Exception as exc:  # noqa: BLE001 - the rebuild is committed; this must not fail it
        await session.rollback()
        log.warning("AI decision effects not recorded: %s", exc)
        return {"ai_effects_error": f"{type(exc).__name__}: {exc}"}
    return {"ai_effects": effects}


@dataclass
class _Cited:
    """Override ids per event and per detail key ("overrides" for standing
    rulings, "removed_overrides" for withdrawn ones whose effect is undone).
    Events are keyed ("split", product, group key), ("merge", absorbed
    product) or ("unmerged", product)."""

    by_event: dict[tuple, dict[str, set[int]]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(set))
    )

    def on(self, event: tuple, detail: dict) -> dict:
        """The event's detail, with the rulings behind it, if any."""
        cited = self.by_event.get(event)
        if not cited:
            return detail
        return {**detail, **{label: sorted(ids) for label, ids in sorted(cited.items())}}


def _cite_overrides(
    cited: _Cited,
    label: str,
    apart: dict[tuple[uuid.UUID, uuid.UUID], int],
    together: dict[tuple[uuid.UUID, uuid.UUID], int],
    groups: dict[str, list[Listing]],
    current: dict[uuid.UUID, uuid.UUID | None],
    plan: IdentityPlan,
) -> None:
    """Which rulings each membership change carries out, under `label`.

    - A pair to keep `apart` whose two listings shared a product and now sit
      in different groups: cited on the split (or un-merge) that took one
      away. That is a standing never_merge, or a removed must_merge undone.
    - A pair to put `together` whose two listings came from different products
      (or one from none) and now share a group: cited on the merge that joined
      the products, or on the split that took a listing from its old product.
      That is a standing must_merge, or a removed never_merge undone.

    This says the change carries the ruling (or its removal) out, not that
    nothing else would have made it: a split the vetoes would have made anyway
    cites a never_merge pair it separates too. A ruling that changes nothing
    about an existing product (two newcomers kept apart) is cited nowhere,
    since no event is written.
    """
    group_of = {listing.id: key for key, items in groups.items() for listing in items}
    splits = set(plan.splits)
    unmerged_key = {
        key: product_id
        for key, product_id in plan.assigned.items()
        if product_id is not None and product_id in plan.unmerged
    }
    for (a, b), override_id in sorted(apart.items(), key=lambda kv: kv[1]):
        ka, kb = group_of.get(a), group_of.get(b)
        pa, pb = current.get(a), current.get(b)
        if ka is None or kb is None or pa is None or pa != pb or ka == kb:
            continue  # a listing not active, or nothing separated
        for key in (ka, kb):
            if (pa, key) in splits:
                cited.by_event[("split", pa, key)][label].add(override_id)
            if key in unmerged_key and plan.unmerged[unmerged_key[key]] == pa:
                cited.by_event[("unmerged", unmerged_key[key])][label].add(override_id)
    for (a, b), override_id in sorted(together.items(), key=lambda kv: kv[1]):
        ka, kb = group_of.get(a), group_of.get(b)
        pa, pb = current.get(a), current.get(b)
        if ka is None or ka != kb or pa == pb:
            continue  # a listing not active, or nothing joined
        survivor = plan.assigned.get(ka)
        for product_id in (pa, pb):
            if product_id is None:
                continue
            if (product_id, ka) in splits:
                cited.by_event[("split", product_id, ka)][label].add(override_id)
            if plan.merges.get(product_id) == survivor and survivor is not None:
                cited.by_event[("merge", product_id)][label].add(override_id)


def _by_kind(rows: list[GroupingOverride], kind: str) -> dict[tuple[uuid.UUID, uuid.UUID], int]:
    return {(row.listing_a, row.listing_b): row.id for row in rows if row.kind == kind}


def _listing_name(listing: Listing) -> str:
    title = (listing.title_en or listing.title_ar or "(untitled)")[:60]
    return f"{listing.id} ({listing.source}: {title})"


def _pair_veto(a: Listing, b: Listing) -> str | None:
    """Which veto keeps two listings apart, in words, or None (same shop
    aside): value, form or price, read as the regroup reads them."""
    domain = a.domain or b.domain
    profile = get_profile(domain)
    ta, tb = a.title_en or a.title_ar, b.title_en or b.title_ar
    if values_conflict(
        value_tokens(_without_identifier(ta, a.part_number)),
        value_tokens(_without_identifier(tb, b.part_number)),
    ):
        return "value veto (their titles state different values)"
    fa, fb = _form(ta, a.part_number, domain), _form(tb, b.part_number, domain)
    if _forms_conflict(fa, fb, profile.accessory_forms):
        return f"form veto ({fa or 'unstated'} vs {fb or 'unstated'})"
    if _prices_apart(a.price, b.price, profile.merge_price_ratio):
        return f"price veto ({a.price} vs {b.price})"
    return None


def override_status(
    row: GroupingOverride,
    listings: dict[uuid.UUID, Listing],
    group_of: dict[uuid.UUID, str],
    groups: dict[str, list[Listing]],
    overrides: Overrides,
) -> tuple[str, uuid.UUID | None, str | None]:
    """Whether a standing ruling holds after a regroup: (status, blocked_by,
    reason). Diagnostic only: nothing here changes a group.

    - `inactive`: a listing is not active, so the ruling acts on nothing.
    - `in_effect`: never_merge listings in different products, must_merge in one.
    - `blocked`: a must_merge whose listings ended apart, with the first
      reason found: the same shop; a veto between the two (unless forced);
      else, between a member of one's product and a member of the other's
      (pairs involving the two first), the same shop, a never_merge, or a
      value, form or price veto. `blocked_by` is the listing on the far side
      of that veto. An existing product wins over a forced ruling it
      contradicts (the owner's decision), and this is how that shows.
    """
    a, b = row.listing_a, row.listing_b
    for listing_id in (a, b):
        if listing_id not in group_of:
            return "inactive", None, f"listing {listing_id} is not active (archived or gone)"
    together = group_of[a] == group_of[b]
    if row.kind == "never_merge":
        if together:
            return "blocked", None, "both listings are in one product despite the ruling"
        return "in_effect", None, None
    if together:
        return "in_effect", None, None
    la, lb = listings[a], listings[b]
    if la.supplier_id == lb.supplier_id:
        return "blocked", None, "same shop: one shop's two listings never merge"
    if _condition(la) != _condition(lb):
        return (
            "blocked",
            b,
            f"condition: {_condition(la)} and {_condition(lb)} listings are never one product",
        )
    if not row.forced and (veto := _pair_veto(la, lb)):
        return "blocked", b, f"{veto} between the two listings"
    pairs = [(x, y) for x in groups[group_of[a]] for y in groups[group_of[b]]]
    pairs.sort(key=lambda p: (p[0].id not in (a, b)) + (p[1].id not in (a, b)))
    for x, y in pairs:
        if {x.id, y.id} == {a, b}:
            continue
        far = y if x.id in (a, b) else x
        if x.supplier_id == y.supplier_id:
            return (
                "blocked",
                far.id,
                f"same shop: {_listing_name(x)} and {_listing_name(y)} are in the two products",
            )
        if overrides.kind(x.id, y.id) == "never_merge":
            ruling = overrides.ids.get(pair(x.id, y.id))
            return (
                "blocked",
                far.id,
                f"never_merge #{ruling} between {_listing_name(x)} and {_listing_name(y)}",
            )
        if overrides.is_forced(x.id, y.id):
            continue
        if veto := _pair_veto(x, y):
            return "blocked", far.id, f"{veto} with {_listing_name(far)}"
    return "blocked", None, "not joined, and no veto found between the two products"


def _record_statuses(
    rows: list[GroupingOverride],
    listings: list[Listing],
    groups: dict[str, list[Listing]],
    overrides: Overrides,
    now: datetime,
) -> None:
    """Write each ruling's status (`override_status`); a removed one, whose
    undoing this regroup has just cited, is marked `removed`."""
    by_id = {listing.id: listing for listing in listings}
    group_of = {listing.id: key for key, items in groups.items() for listing in items}
    for row in rows:
        if row.removed_at is not None:
            status, blocked_by, reason = "removed", None, None
        else:
            status, blocked_by, reason = override_status(row, by_id, group_of, groups, overrides)
        row.status, row.blocked_by, row.blocked_reason = status, blocked_by, reason
        row.checked_at = now


def describe(stats: dict) -> str:
    """One line for a command's output: what a regroup did to products."""
    return (
        f"products: {stats['products']} listed ({stats['multi_supplier']} multi-supplier); "
        f"ids kept {stats['kept']}, new {stats['created']}, merged {stats['merged']}, "
        f"split {stats['split']}, emptied {stats['emptied']}, revived {stats['revived']}, "
        f"un-merged {stats['unmerged']}"
        + (f"; identifiers re-read on {n} listings" if (n := stats.get("reidentified")) else "")
        + (
            f"; AI ({stats['ai_mode']}): {stats['ai_pairs']} same pairs read, "
            f"{stats['ai_in_effect']} in effect, {stats['ai_admitted']} listings admitted, "
            f"largest product {stats['ai_largest']} offers"
            if "ai_pairs" in stats
            else ""
        )
    )


def _withdraw(product: Product) -> None:
    """Zero what counts a product's live offers.

    The title, photo, category and last price range stay: they are what the
    "no longer listed" page shows, and what similar products are found from.
    What named a live offer about that range goes: there is no offer left to
    be the cheapest, carry a minimum or be on request.
    """
    product.offer_count = 0
    product.supplier_count = 0
    product.in_stock = False
    product.min_price_listing_id = None
    product.representative_listing_id = None
    product.min_price_supplier_id = None
    product.min_price_option = None
    product.min_price_quantity = None
    product.price_each = False
    product.on_request_count = 0


def _visible(product: Product) -> tuple:
    """What a reader sees of a product, as far as `content_changed_at` goes.

    Deliberately not `last_verified_at`: a recheck that found everything as it
    was is not a change, and the sitemap's lastmod is only worth anything to a
    search engine while it is accurate.
    """
    return (
        product.title_en,
        product.min_price,
        product.max_price,
        product.min_price_supplier_id,
        product.min_price_option,
        product.min_price_quantity,
        product.price_each,
        product.on_request_count,
        product.in_stock,
        product.offer_count,
        product.supplier_count,
        product.image,
        product.condition,
    )
