"""A listing's condition: new, used, refurbished or open box.

Some shops sell second-hand stock beside new, and the two must never be one
product: a used graphics card at half the price would otherwise become the
"lowest price" of the new one. So every listing carries a `condition` from the
small, fixed vocabulary below (`new` unless something says otherwise), the
regroup never puts listings of different conditions in one product
(`grouping`), and search shows new products unless asked for the others
(docs/decisions/0007-listing-condition.md).

How a listing's condition is read, per shop (`ConditionRules`, the
crosswalk's `[condition]` table), first answer wins:

1. a product attribute the shop sets ("Condition: Pre-Owned"), its values
   mapped (`attributes`);
2. a shop category whose products are all of one condition ("Used Laptops"),
   mapped (`categories`);
3. the shop's own title rules (`title_rules`), in the profiles' keyword grammar;
4. the built-in title words (`TITLE_WORDS`: "used", "pre-owned", "refurbished",
   "open box", "مستعمل" …), only where the shop opts in (`title_words = true`):
   a shop's condition is marked only where the shop itself states it, and a
   title is read only at a shop seen to state it there (owner, 2026-12-15);
5. the shop's default (`default`, "new" when omitted): a shop that sells only
   used stock says so here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from makhzan_schemas.domains.base import compile_keywords, keywords_match


class Condition(StrEnum):
    """The vocabulary. Small and fixed: a value added here is a migration (the
    columns' check constraint), an API value and a label on the site."""

    NEW = "new"
    USED = "used"
    REFURBISHED = "refurbished"
    OPEN_BOX = "open_box"


CONDITIONS: tuple[str, ...] = tuple(c.value for c in Condition)

#: Every condition but new, in the order a listing that states several takes
#: one (a variable product offered both new and used is filed as used: its
#: lowest price is most likely the used one, which must not set a new
#: product's price).
NOT_NEW: tuple[Condition, ...] = (Condition.USED, Condition.REFURBISHED, Condition.OPEN_BOX)

#: What the site and the MCP server call each condition. The site's interface
#: is English (docs/DESIGN.md, C4); the Arabic names are for a shop's own words
#: and for the day that rule changes.
LABELS: dict[Condition, tuple[str, str]] = {
    Condition.NEW: ("New", "جديد"),
    Condition.USED: ("Used", "مستعمل"),
    Condition.REFURBISHED: ("Refurbished", "مجدد"),
    Condition.OPEN_BOX: ("Open box", "مفتوح العلبة"),
}

#: The search filter's "every condition": the API's and the MCP tool's
#: `condition=all`. Its default, `new`, shows new products only.
ALL = "all"

#: The built-in title words, by condition, in the profiles' keyword grammar
#: (`domains.base.compile_keywords`: a left word boundary, "\\b" closes the
#: right, "!word" vetoes). Tried in this order: a title reading "open box" is
#: not "used" too. Measured on the catalogue of 2026-11-25 (65,324 active
#: listings): "used" matched 536 titles, two of them not about condition ("used
#: for BMW", "used to lubricate"), which the vetoes exclude; "(USED LIKE NEW)"
#: is used. "refurbishing tool" is not refurbished, hence the closing "\\b".
TITLE_WORDS: tuple[tuple[Condition, tuple[str, ...]], ...] = (
    (Condition.REFURBISHED, ("refurbished\\b", "renewed\\b", "مجدد\\b", "مجددة\\b")),
    (Condition.OPEN_BOX, ("open box\\b", "open-box\\b", "openbox\\b")),
    (
        Condition.USED,
        (
            "used\\b",
            "pre-owned\\b",
            "pre owned\\b",
            "preowned\\b",
            "second hand\\b",
            "second-hand\\b",
            "مستعمل",
            "!used for",
            "!used to",
            "!used in",
            "!used with",
            "!used on",
            "!used as",
            "!used by",
        ),
    ),
)


def parse_condition(value: object, where: str) -> Condition:
    """A condition named in configuration, or a ValueError naming `where`."""
    try:
        return Condition(value)
    except ValueError:
        raise ValueError(f"{where} must be one of {list(CONDITIONS)}, got {value!r}") from None


@dataclass(frozen=True)
class ConditionRule:
    """One title rule: titles it matches are `condition`."""

    condition: Condition
    keywords: tuple[str, ...]
    _compiled: tuple = field(default=(), compare=False, repr=False)

    def __post_init__(self) -> None:
        where = f"condition title rule to {self.condition.value}"
        object.__setattr__(self, "_compiled", compile_keywords(list(self.keywords), where))

    def matches(self, title: str) -> bool:
        return keywords_match(self._compiled, title)


BUILT_IN_RULES: tuple[ConditionRule, ...] = tuple(
    ConditionRule(condition, words) for condition, words in TITLE_WORDS
)


def _fold(name: str) -> str:
    # Imported here: the crosswalk module imports this one for its parser.
    from makhzan_schemas.domains.crosswalks import normalize_category_name

    return normalize_category_name(name)


@dataclass(frozen=True)
class ConditionRules:
    """How one shop's listings get their condition (the module docstring's order).

    `categories` and `attributes` are keyed by folded names
    (`crosswalks.normalize_category_name`), attribute values too, so a shop
    re-typing "Pre-Owned" as "Pre‑owned" keeps its mapping.
    """

    default: Condition = Condition.NEW
    categories: dict[str, Condition] = field(default_factory=dict)
    attributes: dict[str, dict[str, Condition]] = field(default_factory=dict)
    title_rules: tuple[ConditionRule, ...] = ()
    title_words: bool = False

    def resolve(
        self,
        *,
        title: str | None,
        categories: list[str] | tuple[str, ...] = (),
        attributes: dict[str, list[str]] | None = None,
    ) -> tuple[Condition, str]:
        """The listing's condition and what decided it: "attribute",
        "category", "title" or "default".

        `categories` are the shop's own category names for the listing;
        `attributes` its product attributes, each name with its values (a
        variable product's option lists every value it is offered in).
        """
        if self.attributes and attributes:
            found = [
                self.attributes[key][value]
                for name, values in attributes.items()
                if (key := _fold(name)) in self.attributes
                for value in map(_fold, values)
                if value in self.attributes[key]
            ]
            if found:
                return _least_new(found), "attribute"
        if self.categories:
            found = [self.categories[k] for k in map(_fold, categories) if k in self.categories]
            if found:
                return _least_new(found), "category"
        if title:
            rules = self.title_rules + (BUILT_IN_RULES if self.title_words else ())
            for rule in rules:
                if rule.matches(title):
                    return rule.condition, "title"
        return self.default, "default"

    @property
    def reads_categories(self) -> bool:
        """Whether a listing's categories can change its condition: a sweep that
        carries none (a whole-shop pass) must then leave a stored one alone."""
        return bool(self.categories)


#: A shop with no `[condition]` table: every listing new.
DEFAULT_RULES = ConditionRules()


def _least_new(found: list[Condition]) -> Condition:
    """Of several conditions a listing states, the one `NOT_NEW` ranks first;
    new only when every one says new."""
    for condition in NOT_NEW:
        if condition in found:
            return condition
    return Condition.NEW


def parse_condition_table(data: object, where: str) -> ConditionRules:
    """A crosswalk's `[condition]` table, validated (`ConditionRules`).

    [condition]
    default = "new"                          # the whole shop; "new" when omitted
    categories = { "Used Laptops" = "used" } # a shop category, mapped or not
    attributes = { "Condition" = { "Pre-Owned" = "used" } }
    title_rules = [ { to = "refurbished", match = ["reconditioned"] } ]
    title_words = true                       # the built-in words; off by default
    """
    if not isinstance(data, dict):
        raise ValueError(f"{where}: condition must be a table")
    unknown = set(data) - {"default", "categories", "attributes", "title_rules", "title_words"}
    if unknown:
        raise ValueError(f"{where}: unknown condition keys {sorted(unknown)}")
    default = parse_condition(data.get("default", "new"), f"{where}: condition.default")

    categories: dict[str, Condition] = {}
    raw_categories = data.get("categories", {})
    if not isinstance(raw_categories, dict):
        raise ValueError(f"{where}: condition.categories must be a table of names")
    for name, value in raw_categories.items():
        key = _fold(name)
        condition = parse_condition(value, f"{where}: condition.categories[{name!r}]")
        if key in categories and categories[key] != condition:
            raise ValueError(f"{where}: condition.categories names {name!r} twice")
        categories[key] = condition

    attributes: dict[str, dict[str, Condition]] = {}
    raw_attributes = data.get("attributes", {})
    if not isinstance(raw_attributes, dict):
        raise ValueError(f"{where}: condition.attributes must be a table of attribute names")
    for name, values in raw_attributes.items():
        if not isinstance(values, dict) or not values:
            raise ValueError(
                f"{where}: condition.attributes[{name!r}] must map its values to conditions"
            )
        attributes[_fold(name)] = {
            _fold(value): parse_condition(c, f"{where}: condition.attributes[{name!r}][{value!r}]")
            for value, c in values.items()
        }

    rules: list[ConditionRule] = []
    raw_rules = data.get("title_rules", [])
    if not isinstance(raw_rules, list):
        raise ValueError(f"{where}: condition.title_rules must be a list")
    for rule in raw_rules:
        if not isinstance(rule, dict) or set(rule) != {"to", "match"}:
            raise ValueError(
                f"{where}: each condition title rule must be {{ to = ..., match = [...] }},"
                f" got {rule!r}"
            )
        match = rule["match"]
        if not isinstance(match, list) or not all(isinstance(k, str) for k in match):
            raise ValueError(f"{where}: condition title rule match must be a list of strings")
        condition = parse_condition(rule["to"], f"{where}: condition title rule's to")
        try:
            rules.append(ConditionRule(condition, tuple(match)))
        except ValueError as exc:
            raise ValueError(f"{where}: {exc}") from None

    title_words = data.get("title_words", False)
    if not isinstance(title_words, bool):
        raise ValueError(f"{where}: condition.title_words must be true or false")
    return ConditionRules(
        default=default,
        categories=categories,
        attributes=attributes,
        title_rules=tuple(rules),
        title_words=title_words,
    )
