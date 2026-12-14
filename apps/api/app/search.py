"""Search reader side — queries the Meilisearch product index.

Uses the shared index name/attribute config from makhzan_schemas.search so the
reader and writer stay in agreement.
"""

from __future__ import annotations

import os

import meilisearch
from makhzan_schemas.freshness import fresh_since
from makhzan_schemas.search import (
    condition_filter,
    DISPLAYED_ATTRIBUTES,
    FACET_ATTRIBUTES,
    INDEX_NAME,
    SEARCHABLE_ATTRIBUTES,
    TEXT_SEARCH_ATTRIBUTES,
    looks_like_identifier,
)
from makhzan_schemas.spec_norm import normalize_query

_client: meilisearch.Client | None = None

# --- Category intent -------------------------------------------------------------------
#
# "lipo battery" ranked "Lipo Battery Charging Cable" above every battery: the
# cable's title holds both words, close together, and Meilisearch's rules know
# nothing about what the query is asking for. The strong matches do: most of
# the products matching every word of "lipo battery" are batteries. So a word
# query under "Best match" also asks Meilisearch for the category spread of its
# strong matches (every word matched: `matchingStrategy: "all"`), in the same
# request, and when one category clearly dominates, its best strong matches are
# listed first. A boost, never a filter: the same products, the same total and
# the same facets, only the head of the order changes.

#: The share of a query's strong matches one category (or group) must hold,
#: more than, to be its intent. Tuned with `make search-quality` (docs/DEV.md
#: §5) on the 2026-11-26 catalogue: at a half and at 0.6, "propeller" (64% of
#: its in-stock matches filed under Motors, propellers and motors alike) put
#: "Coreless Motor 720 with Propeller" in the top three; from 0.65 to 0.7 the
#: scores were the same.
INTENT_SHARE = 2 / 3
#: Fewer strong matches than this and no category "dominates": a handful of
#: products in one category is a coincidence, not a pattern. On the 2026-12-09
#: catalogue, 5 of the 7 matching both words of "flight controller" were flight
#: simulator joysticks (Gamepads), and at 3 they passed the Pixhawk; from 8 no
#: other query changed, on that catalogue or on 2026-11-26's.
INTENT_MIN_MATCHES = 8
#: How many of the intended category's strong matches move up. On the live
#: site (2026-12-09) "lipo battery"'s charging cable led the in-stock results
#: with batteries straight after it, so fewer than three would leave it in the
#: top three; ten scored the same top-3 results as five, with fuller first pages.
INTENT_BOOST = 10
#: Boosted products come from the first this-many results of the normal order,
#: so the order changes only within them and every later page is untouched.
INTENT_WINDOW = 40


def get_client() -> meilisearch.Client:
    global _client
    if _client is None:
        _client = meilisearch.Client(
            os.getenv("MEILI_URL", "http://localhost:7700"),
            os.getenv("MEILI_MASTER_KEY") or None,
        )
    return _client


def _quoted(value: str) -> str:
    """A Meilisearch filter string literal. The category arrives straight from a
    URL, and an unescaped quote in it would turn a bad link into an API error."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def search_products(
    query: str,
    *,
    category: str | None = None,
    domain: str | None = None,
    in_stock: bool = False,
    fresh: bool = False,
    condition: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    min_suppliers: int | None = None,
    shop: str | None = None,
    sort: str | None = None,
    limit: int = 24,
    offset: int = 0,
    facets: bool = False,
    intent: bool = True,
) -> dict:
    """Search products. Sync (Meilisearch client is sync) — call via run_in_threadpool.

    The result is Meilisearch's, plus `category_intent`: the category whose best
    matches were listed first, or None (see `_search_with_intent`). `intent=False`
    skips it, for a caller that wants only a count.
    """
    filters: list[str] = []
    if category:
        # A ref ("tools:measurement") names one category exactly, and matches it
        # or anything filed beneath it: `category_refs` holds the product's leaf
        # and all its ancestors, so a group narrows to its children's products.
        # A bare slug is accepted for older links, but matches that leaf slug in
        # every domain — ambiguous, because slugs are only unique per domain.
        field = "category_refs" if ":" in category else "category_slug"
        filters.append(f"{field} = {_quoted(category)}")
    if domain:
        # Scopes results to one vertical. Deliberately opt-in: search is
        # cross-domain by default, because someone searching "multimeter" should
        # see electronics and tools together and let ranking decide the order.
        # Only browse — which names a vertical explicitly — passes this.
        filters.append(f"domain = {_quoted(domain)}")
    if in_stock:
        filters.append("in_stock = true")
    # "new" shows new products only, so a used offer's price never reads as a
    # new product's (makhzan_schemas.condition): the endpoint's and the MCP
    # tool's default. Unset, or "all", filters nothing.
    if condition is not None and (by_condition := condition_filter(condition)) is not None:
        filters.append(by_condition)
    if fresh:
        # Hides stale products (rule C2b): a product is fresh when any of its
        # offers was checked within STALE_AFTER_DAYS, and the document's
        # last_verified_at is the newest of them. The cutoff moves with the
        # clock, so it is computed per request rather than stored as a flag.
        filters.append(f"last_verified_at > {fresh_since()}")
    # Price filters/sort act on the product's cheapest offer (min_price).
    if min_price is not None:
        filters.append(f"min_price >= {min_price}")
    if max_price is not None:
        filters.append(f"min_price <= {max_price}")
    if min_suppliers is not None:
        # "Sold by more than one supplier" is makhzan's whole proposition, and a
        # supplier's own site cannot show it. Filtered in the index rather than
        # over a page of results, so paging stays correct.
        filters.append(f"supplier_count >= {min_suppliers}")
    if shop:
        # Search within one shop. supplier_slugs is an array, and `=` on an array
        # matches when any element equals — so a product several shops sell is
        # found from each of their pages, with its cross-shop aggregates intact.
        filters.append(f'supplier_slugs = "{shop}"')

    # The member arrays are searched, never shown: Meilisearch leaves them out
    # of the hits itself, so responses stay the size they were.
    opts: dict = {
        "limit": limit,
        "offset": offset,
        "attributesToRetrieve": DISPLAYED_ATTRIBUTES,
    }
    # part_number ranks first index-wide, which is what you want for "LM358" and
    # wrong for "digital caliper" — and now that a whole vertical (tools) carries
    # no part numbers at all, letting it rank first for word queries would be
    # actively unhelpful. Meilisearch cannot reorder attributes per query, so
    # narrow which ones are searched instead. The members' part numbers follow
    # the same rule (IDENTIFIER_ATTRIBUTES); their titles and brands are always
    # searched, so every active listing's wording finds its product.
    identifier = looks_like_identifier(query)
    opts["attributesToSearchOn"] = (
        list(SEARCHABLE_ATTRIBUTES) if identifier else TEXT_SEARCH_ATTRIBUTES
    )
    # Spec normalisation: a word query's quantities are written the way the index
    # writes them ("100µF" is "100u farad", "10kΩ" is "10k ohm"; see
    # makhzan_schemas.spec_norm). A part number is searched as typed: "3V3" in
    # "TTL-232R-3V3" is a code, not a voltage.
    q = query if identifier else normalize_query(query)
    if filters:
        opts["filter"] = filters
    if facets:
        # Counts for the browse rail. Meilisearch computes these over the whole
        # matching set, not the returned page, which is what makes them useful.
        opts["facets"] = list(FACET_ATTRIBUTES)
    if sort:
        opts["sort"] = [sort.replace("price:", "min_price:")]

    if intent and offset < INTENT_WINDOW and _intent_applies(query, category, domain, sort):
        result = _search_with_intent(q, opts, offset=offset, limit=limit)
    else:
        result = get_client().index(INDEX_NAME).search(q, opts)
        result["category_intent"] = None
    return result


def _multi_search(queries: list[dict]) -> list[dict]:
    """Several searches in one request (`POST /multi-search`), their results in order.

    Not the client's `multi_search`: it always sends `"federation": null`, a key
    Meilisearch 1.9 rejects (federated search arrived in 1.10).
    """
    return get_client().http.post("multi-search", body={"queries": queries})["results"]


def _intent_applies(query: str, category: str | None, domain: str | None, sort: str | None) -> bool:
    """Whether a search may carry a category intent at all (the hold-back rules).

    Not without words to read one from; not for a part number, whose match is
    the product itself, whatever its category; not when the visitor already
    narrowed to a category or a department, which is an intent stated outright;
    and only under "Best match": an explicit sort is an order the visitor chose,
    and moving products ahead of it would break the order it promises.
    """
    return bool(query.strip()) and not (looks_like_identifier(query) or category or domain or sort)


def infer_intent(facets: dict, strong_total: int | None) -> str | None:
    """The category a query's strong matches clearly fall in, or None.

    `facets` is the strong matches' facet distribution: `category_ref` counts
    leaves, `category_refs` every leaf and group. The intent is the most
    specific category or group holding more than `INTENT_SHARE` of the strong
    matches: a leaf when one dominates ("lipo battery": Batteries & Chargers),
    else a group when its leaves together do.
    """
    if not strong_total or strong_total < INTENT_MIN_MATCHES:
        return None
    leaves = facets.get("category_ref") or {}
    candidates = [
        # Fewest products first: a leaf holds no more than its group, and when
        # they tie (every match on one leaf) the leaf is the more specific.
        (count, ref not in leaves, ref)
        for ref, count in (facets.get("category_refs") or {}).items()
        if count / strong_total > INTENT_SHARE
    ]
    return min(candidates)[2] if candidates else None


def _bucket(hit: dict) -> tuple[int, int]:
    """Where Meilisearch's first rules put a hit: matched words (more first),
    then typos (fewer first), from `_rankingScoreDetails`."""
    details = hit.get("_rankingScoreDetails") or {}
    words = details.get("words") or {}
    typo = details.get("typo") or {}
    return (-words.get("matchingWords", 0), typo.get("typoCount", 0))


def _strong(hit: dict) -> bool:
    """Whether a hit matched every word of the query."""
    words = (hit.get("_rankingScoreDetails") or {}).get("words") or {}
    return words.get("matchingWords", 0) >= words.get("maxMatchingWords", 1)


#: Searched attributes that describe the category, not the product.
_CATEGORY_NAMES = {"category_name", "category_name_ar"}


def _movable(hit: dict, searched: list[str]) -> bool:
    """Whether a strong match may move up: it matched the product's own text (a
    title or a brand), or, matched only through its category's name, it did so
    with a typo, among products that matched no better (`_matchesPosition`).

    An exact match on the category's name alone must not pass an exact match
    on a title: "drone" matches every product in Drones & RC by that name, and
    a propeller or an RC car's chassis would pass "Brushless Motor for Drone".
    But an Arabic query matches its category's Arabic name with typos, as it
    matches stray Arabic titles: "منشار" (saw) is "مناشير" (Saws) two letters
    off, and so is "مشترك" (a power strip), which the saws should pass.
    """
    own = set(searched) - _CATEGORY_NAMES
    if any(attr in own for attr in hit.get("_matchesPosition") or {}):
        return True
    return _bucket(hit)[1] > 0


def _search_with_intent(query: str, opts: dict, *, offset: int, limit: int) -> dict:
    """The normal search, with the intended category's best matches moved up.

    One Meilisearch request carries two queries: the normal search, from the
    first result to the end of the requested page (`INTENT_WINDOW` at least),
    and the strong matches (every word matched), for their category facets
    only. The intent's first `INTENT_BOOST` strong matches among the normal
    order's first `INTENT_WINDOW` move ahead of the products Meilisearch ranks
    equal to them on its first rules, words and typos: intent acts as a ranking
    rule between `typo` and `proximity`. So "Lipo Battery Charging Cable" (both
    words, close together) falls behind the batteries matching both words, but
    an exact "608ZZ" never falls behind a "609ZZ" matched with a typo. Nor does
    an exact match on a title fall behind one on the category's name alone
    (`_movable`). The order changes only within the window,
    so a page beyond it is exactly the normal search's, and total and facets
    are the normal search's.
    """
    span = max(offset + limit, INTENT_WINDOW)
    normal = {
        **opts,
        "indexUid": INDEX_NAME,
        "q": query,
        "offset": 0,
        "limit": span,
        "showRankingScoreDetails": True,
        "showMatchesPosition": True,
    }
    strong = {
        "indexUid": INDEX_NAME,
        "q": query,
        "matchingStrategy": "all",
        "attributesToSearchOn": opts["attributesToSearchOn"],
        "facets": ["category_ref", "category_refs"],
        "limit": 0,
    }
    if "filter" in opts:
        strong["filter"] = opts["filter"]
    result, matched = _multi_search([normal, strong])

    hits = result.get("hits", [])
    intent = infer_intent(matched.get("facetDistribution") or {}, matched.get("estimatedTotalHits"))
    if intent:
        window = hits[:INTENT_WINDOW]
        boosted = {
            hit["id"]
            for hit in [
                h
                for h in window
                if _strong(h)
                and intent in (h.get("category_refs") or [])
                and _movable(h, opts["attributesToSearchOn"])
            ][:INTENT_BOOST]
        }
        # Stable: everything else keeps its place relative to the rest.
        window.sort(key=lambda hit: (*_bucket(hit), hit["id"] not in boosted))
        hits = window + hits[INTENT_WINDOW:]
    for hit in hits:
        hit.pop("_rankingScoreDetails", None)
        hit.pop("_matchesPosition", None)
    result["hits"] = hits[offset : offset + limit]
    result["offset"], result["limit"] = offset, limit
    result["category_intent"] = intent
    return result
