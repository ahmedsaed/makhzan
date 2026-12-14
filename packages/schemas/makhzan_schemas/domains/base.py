"""Per-vertical strategy objects.

makhzan aggregates more than electronics, but almost every enrichment decision —
which category tree applies, what counts as a product identifier, when two
listings are "the same product", how search should rank — is vertical-specific.
A `DomainProfile` bundles those decisions behind one interface so electronics
becomes the *first* profile rather than *the* logic.

Domain is resolved **per listing**, from its category, falling back to the
supplier's default. It is deliberately not a supplier-level property: a
marketplace can span many verticals at once, so keying off the supplier would put
gaskets and microcontrollers in the same taxonomy.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from makhzan_schemas.identifiers import Identifier, IdentifierRule, stated_identifiers

#: (slug, name_en, name_ar, parent_slug) — parents are browse groups, leaves are
#: what the resolver assigns.
TaxonomyNode = tuple[str, str, str, str | None]
#: (leaf_slug, keywords) — ORDER IS PRIORITY, most specific first. A keyword
#: written "!word" is a veto: the rule does not fire on a text containing it,
#: and the text falls through to the rules below. A keyword written "a ... b"
#: matches "a", then up to `MAX_GAP_WORDS` words, then "b" ("for ... camera"
#: is "for camera", "for Canon camera", "for smartphones and mirrorless
#: cameras"), for either kind.
CategoryRule = tuple[str, list[str]]

#: Fallback domain for anything that predates the domain column.
DEFAULT_DOMAIN = "electronics"


@dataclass(frozen=True)
class DomainProfile:
    """Everything makhzan needs to know about one vertical."""

    slug: str
    name_en: str
    name_ar: str

    #: The category tree seeded into the Category table for this domain.
    taxonomy: list[TaxonomyNode] = field(default_factory=list)
    #: Keyword rules used when a source's own categories are not trustworthy.
    category_rules: list[CategoryRule] = field(default_factory=list)
    #: Supplier category strings too vague to resolve on (skipped before matching).
    generic_categories: frozenset[str] = frozenset()

    #: Title rules that read a product identifier (`makhzan_schemas.identifiers`),
    #: tried in order; the first that answers wins. A department with none —
    #: because its codes are family-level or absent (electrical, piping, timber
    #: today) — simply groups less; adding one is adding its rules here.
    identifier_rules: tuple[IdentifierRule, ...] = ()
    #: Whether a shop's stated manufacturer part number or "Model" spec may stand
    #: in for an identifier when no title rule answers.
    shop_stated_identifiers: bool = False
    #: Title tokens that do not distinguish products, dropped from signatures.
    noise_tokens: frozenset[str] = frozenset()
    #: Jaccard similarity above which two listings sharing an identifier are
    #: taken to be the same product.
    cluster_threshold: float = 0.34
    #: Price ratio within which two listings sharing an identifier corroborate
    #: each other even when their wording differs. Suppliers describe the same
    #: part very differently, so price is the second opinion.
    merge_price_ratio: float = 4.0
    #: (form, pattern) pairs, highest priority first: what physical *form* a
    #: title says it is, when the noise list has stripped the words that say it.
    #: Two listings sharing an identifier but stating different forms are not
    #: merged — a bare TP4056 chip is not a TP4056 charger module. A title
    #: matching several patterns takes the first. Empty means no form check.
    form_markers: tuple[tuple[str, str], ...] = ()
    #: Forms that a title stating *no* form can never be. Ordinarily silence is
    #: not a conflict ("TP4056 Lithium Battery Charger" may well be the module),
    #: but a bracket, holder or case names the part it fits, so a title that does
    #: not say "holder" is not the holder.
    accessory_forms: frozenset[str] = frozenset()

    #: Meilisearch searchable attributes, highest-ranked first.
    search_attributes: tuple[str, ...] = ("title_en", "title_ar", "brand")
    #: What this vertical calls its identifier in the UI ("Part number", ...).
    identifier_label_en: str = "Identifier"
    identifier_label_ar: str = "المعرّف"

    def title_identifier(self, title: str | None) -> Identifier | None:
        """The identifier the title names, by the first rule that answers."""
        if not title:
            return None
        for rule in self.identifier_rules:
            found = rule(title)
            if found:
                return found
        return None

    def extract_identifier(self, title: str | None) -> str | None:
        """The identifier the title names, as shown, or None."""
        found = self.title_identifier(title)
        return found.value if found else None

    def identifier_candidates(
        self, title: str | None, attributes: Mapping | None = None
    ) -> list[Identifier]:
        """Every identifier a listing offers, best first: the title's, then (where
        the department allows it) what the shop states. Grouping takes the first
        one its family guard does not refuse."""
        found = self.title_identifier(title)
        candidates = [found] if found else []
        if self.shop_stated_identifiers:
            candidates += [
                c for c in stated_identifiers(attributes) if all(c.key != k.key for k in candidates)
            ]
        return candidates

    def leaf_slugs(self) -> set[str]:
        return {slug for slug, *_ in self.category_rules}

    def resolve_category_slug(
        self, category_strings: list[str] | None, title: str | None
    ) -> str | None:
        """Map a listing's supplier categories / title onto a taxonomy leaf slug.

        Tries supplier category strings first (most reliable), then the title.
        Returns None when nothing matches — an explicit miss is better than a
        confident wrong answer, because a wrong category is invisible downstream.

        Only for sources whose own categories are messy. When a source is browsed
        *by* category its category is already known exactly, and it should be
        mapped through a crosswalk instead of re-inferred from words.
        """
        cats = [_normalize(c) for c in (category_strings or [])]
        meaningful = [c for c in cats if c and c not in self.generic_categories]

        for slug, pattern, veto in _compiled_rules(self):
            if any(_fires(pattern, veto, cat) for cat in meaningful):
                return slug

        if title:
            normalized_title = _normalize(title)
            for slug, pattern, veto in _compiled_rules(self):
                if _fires(pattern, veto, normalized_title):
                    return slug
        return None


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip().lower()


# Compiled per profile and cached: keyword at a left word boundary (not preceded
# by a letter/digit), trailing text free. Kills matches like "led" inside
# "assembled" while still catching plurals ("resistors").
_RULE_CACHE: dict[str, list[tuple[str, re.Pattern[str], re.Pattern[str] | None]]] = {}


def _fires(pattern: re.Pattern[str], veto: re.Pattern[str] | None, text: str) -> bool:
    return bool(pattern.search(text)) and not (veto and veto.search(text))


def _compiled_rules(
    profile: DomainProfile,
) -> list[tuple[str, re.Pattern[str], re.Pattern[str] | None]]:
    cached = _RULE_CACHE.get(profile.slug)
    if cached is None:
        cached = [
            (slug, *compile_keywords(kws, f"{profile.slug} rule for {slug!r}"))
            for slug, kws in profile.category_rules
        ]
        _RULE_CACHE[profile.slug] = cached
    return cached


def compile_keywords(
    keywords: list[str] | tuple[str, ...], where: str
) -> tuple[re.Pattern[str], re.Pattern[str] | None]:
    """One rule's keywords as (pattern, veto), the grammar `CategoryRule` describes.

    Shared by the profiles' rules and a crosswalk's per-category title rules
    (`crosswalks.TitleRule`), so both read a keyword the same way. `where`
    names the rule in the error a malformed one raises.
    """
    wanted = [kw for kw in keywords if not kw.startswith("!")]
    vetoes = [kw[1:] for kw in keywords if kw.startswith("!")]
    if any(not kw.strip() for kw in wanted + vetoes):
        # "" or a bare "!" is an empty pattern: as a keyword it matches
        # every text, as a veto it refuses every one.
        raise ValueError(f"{where} has an empty keyword")
    if not wanted:
        # An empty pattern matches every text: the rule would take the
        # whole catalogue.
        raise ValueError(
            f"{where} has no keyword to match, only vetoes"
            if vetoes
            else f"{where} has no keywords"
        )
    return (
        re.compile("|".join(_keyword_pattern(kw) for kw in wanted)),
        re.compile("|".join(_keyword_pattern(kw) for kw in vetoes)) if vetoes else None,
    )


def keywords_match(compiled: tuple[re.Pattern[str], re.Pattern[str] | None], text: str) -> bool:
    """Whether a text (a title, say) fires a rule `compile_keywords` built.

    Normalized as the profiles' rules see a title: HTML-unescaped, whitespace
    collapsed, lowercased.
    """
    return _fires(*compiled, _normalize(text))


#: How many words a "a ... b" keyword lets stand between its parts.
MAX_GAP_WORDS = 4
_GAP = rf"(?:\s+\S+){{0,{MAX_GAP_WORDS}}}\s+"


def _keyword_pattern(keyword: str) -> str:
    """A rule keyword as a regex: left word boundary always; right only for "\\b".

    "a ... b" joins its parts with up to `MAX_GAP_WORDS` words between them;
    the left boundary applies to the first part, a "\\b" to the last.
    """
    parts = keyword.split(" ... ")
    if any(part.endswith("\\b") for part in parts[:-1]):
        # Only the last part can be closed on the right; elsewhere "\\b" would
        # be matched as two literal characters.
        raise ValueError(f"keyword {keyword!r}: only its last part may end in \\b")
    last = parts[-1]
    closed = last.endswith("\\b")
    if closed:
        parts[-1] = last[:-2]
    body = _GAP.join(re.escape(part) for part in parts)
    return rf"(?<![a-z0-9]){body}" + (r"(?![a-z0-9])" if closed else "")


PROFILES: dict[str, DomainProfile] = {}


def register_profile(profile: DomainProfile) -> DomainProfile:
    if profile.slug in PROFILES:
        raise ValueError(f"duplicate domain profile: {profile.slug}")
    PROFILES[profile.slug] = profile
    return profile


def get_profile(domain: str | None) -> DomainProfile:
    """Profile for a domain slug, falling back to the default vertical."""
    return PROFILES.get(domain or DEFAULT_DOMAIN) or PROFILES[DEFAULT_DOMAIN]
