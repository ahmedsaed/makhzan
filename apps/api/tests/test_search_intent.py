"""Category intent: how search_products moves a query's intended category up.

The Meilisearch client is faked by a small in-memory catalogue that answers the
two queries the API sends (the normal search, and the strong matches' facets)
the way Meilisearch would: the normal order is the catalogue's order, every hit
carries its `_rankingScoreDetails`, and the strong query counts categories over
the hits matching every word. What is asserted is the merge: which products
move, that nothing is lost or repeated across pages, and when intent holds back.
How a real Meilisearch ranks the same case is test_search_intent_ranking.py.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import pytest
from app import search
from app.search import INTENT_BOOST, INTENT_WINDOW, infer_intent, search_products
from makhzan_schemas.search import DISPLAYED_ATTRIBUTES, INDEX_NAME, TEXT_SEARCH_ATTRIBUTES

BATTERIES = ["electronics:batteries", "electronics:power"]
CABLES = ["electronics:connectors", "electronics:components"]


@dataclass
class Doc:
    id: str
    refs: list[str]
    words: int = 2  # of the query's two words
    typos: int = 0
    #: Matched only through its category's name, not its own title.
    by_category_name: bool = False

    def hit(self) -> dict:
        where = "category_name" if self.by_category_name else "search_title_en"
        return {
            "id": self.id,
            "title_en": self.id,
            "category_ref": self.refs[0] if self.refs else None,
            "category_refs": list(self.refs),
            "_rankingScoreDetails": {
                "words": {"order": 0, "matchingWords": self.words, "maxMatchingWords": 2},
                "typo": {"order": 1, "typoCount": self.typos, "maxTypoCount": 2},
            },
            # As Meilisearch reports it: every field matched, searched or not.
            "_matchesPosition": {where: [{"start": 0, "length": 4}], "category_slug": []},
        }


class FakeMeili:
    """Answers both an index search and a multi-search from `docs`, in order."""

    def __init__(self, docs: list[Doc]) -> None:
        self.docs = docs
        self.single: list[dict] = []
        self.multi: list[list[dict]] = []
        self.http = self

    def index(self, name: str) -> FakeMeili:
        assert name == INDEX_NAME
        return self

    def search(self, query: str, opts: dict) -> dict:
        self.single.append({"q": query, **opts})
        return self._answer({"q": query, **opts})

    def post(self, path: str, body: dict) -> dict:
        assert path == "multi-search"
        self.multi.append(body["queries"])
        return {"results": [self._answer(q) for q in body["queries"]]}

    def _answer(self, query: dict) -> dict:
        docs = self.docs
        if query.get("matchingStrategy") == "all":
            docs = [d for d in docs if d.words == 2]
        start, end = query.get("offset", 0), query.get("offset", 0) + query.get("limit", 20)
        hits = [d.hit() for d in docs[start:end]]
        for hit in hits:
            if not query.get("showRankingScoreDetails"):
                del hit["_rankingScoreDetails"]
            if not query.get("showMatchesPosition"):
                del hit["_matchesPosition"]
        result = {"hits": hits, "estimatedTotalHits": len(docs), "processingTimeMs": 1}
        if query.get("facets"):
            result["facetDistribution"] = {
                "category_ref": dict(Counter(d.refs[0] for d in docs if d.refs)),
                "category_refs": dict(Counter(r for d in docs for r in d.refs)),
            }
        return result


@pytest.fixture
def catalogue(monkeypatch):
    # Small catalogues: three strong matches are enough to read an intent from
    # here; the real minimum is tested on its own.
    monkeypatch.setattr("app.search.INTENT_MIN_MATCHES", 3)

    def install(docs: list[Doc]) -> FakeMeili:
        fake = FakeMeili(docs)
        monkeypatch.setattr("app.search.get_client", lambda: fake)
        return fake

    return install


def ids(result: dict) -> list[str]:
    return [hit["id"] for hit in result["hits"]]


def lipo_catalogue() -> list[Doc]:
    """ "lipo battery" as the live site ranked it: a charging cable first (both
    words, close together), then batteries, then products matching one word."""
    return (
        [Doc("cable", CABLES)]
        + [Doc(f"battery-{i}", BATTERIES) for i in range(6)]
        + [Doc(f"lipo-only-{i}", CABLES, words=1) for i in range(4)]
    )


# --- the boost --------------------------------------------------------------------------------


def test_the_intended_categorys_strong_matches_move_ahead(catalogue):
    catalogue(lipo_catalogue())

    result = search_products("lipo battery", limit=8)

    assert result["category_intent"] == "electronics:batteries"
    assert ids(result) == [f"battery-{i}" for i in range(6)] + ["cable", "lipo-only-0"]


def test_total_and_facets_are_the_normal_searchs(catalogue):
    """A boost, never a filter: every product still counts and still shows."""
    fake = catalogue(lipo_catalogue())

    result = search_products("lipo battery", facets=True)

    assert result["estimatedTotalHits"] == 11
    (normal, strong) = fake.multi[0]
    assert normal["facets"] == list(search.FACET_ATTRIBUTES)
    assert result["facetDistribution"]["category_ref"] == {
        "electronics:connectors": 5,
        "electronics:batteries": 6,
    }
    assert strong["facets"] == ["category_ref", "category_refs"]


def test_one_request_carries_both_queries_with_the_same_filters(catalogue):
    fake = catalogue(lipo_catalogue())

    search_products("lipo battery", in_stock=True, shop="shop-a", limit=5, offset=2)

    assert fake.single == []
    (normal, strong) = fake.multi[0]
    assert normal["filter"] == strong["filter"] == ["in_stock = true", 'supplier_slugs = "shop-a"']
    assert normal["attributesToSearchOn"] == strong["attributesToSearchOn"]
    assert normal["attributesToSearchOn"] == TEXT_SEARCH_ATTRIBUTES
    assert normal["attributesToRetrieve"] == DISPLAYED_ATTRIBUTES
    # The normal search from its first result, so the moved products are known.
    assert (normal["offset"], normal["limit"]) == (0, INTENT_WINDOW)
    assert normal["showRankingScoreDetails"] is True
    assert normal["showMatchesPosition"] is True
    # The strong query is for its facets: no documents come back.
    assert strong["matchingStrategy"] == "all"
    assert strong["limit"] == 0


def test_the_ranking_details_are_not_returned(catalogue):
    catalogue(lipo_catalogue())

    result = search_products("lipo battery")

    assert all("_rankingScoreDetails" not in hit for hit in result["hits"])
    assert all("_matchesPosition" not in hit for hit in result["hits"])


def test_an_exact_match_on_the_category_name_alone_does_not_move(catalogue):
    """ "drone" matches every product in Drones & RC by that name: a propeller
    must not pass "Brushless Motor for Drone", whose own title says drone."""
    catalogue(
        [Doc("motor-for-drone", CABLES)]
        + [Doc(f"in-category-{i}", BATTERIES, by_category_name=True) for i in range(4)]
        + [Doc("titled", BATTERIES)]
    )

    result = search_products("lipo battery")

    assert result["category_intent"] == "electronics:batteries"
    assert ids(result) == ["titled", "motor-for-drone"] + [f"in-category-{i}" for i in range(4)]


def test_a_typo_match_on_the_category_name_moves(catalogue):
    """An Arabic query reaches English titles through the category's Arabic
    name, with typos ("منشار", saw, against "مناشير", Saws), and must pass the
    stray Arabic titles matched with as many."""
    catalogue(
        [Doc(f"stray-{i}", CABLES, typos=2) for i in range(2)]
        + [Doc(f"saw-{i}", BATTERIES, typos=2, by_category_name=True) for i in range(5)]
    )

    result = search_products("lipo battery")

    assert ids(result)[:5] == [f"saw-{i}" for i in range(5)]


def test_a_partial_match_is_never_moved(catalogue):
    """Only products matching every word move: a battery matching "battery"
    alone must not jump a product matching both."""
    catalogue(
        [Doc("cable", CABLES)]
        + [Doc(f"battery-{i}", BATTERIES) for i in range(3)]
        + [Doc("battery-word-only", BATTERIES, words=1)]
    )

    result = search_products("lipo battery")

    assert ids(result) == ["battery-0", "battery-1", "battery-2", "cable", "battery-word-only"]


def test_a_closer_spelling_is_never_overtaken(catalogue):
    """Intent ranks after Meilisearch's typo rule: an exact match outside the
    category stays ahead of category products matched only with a typo
    ("608zz": the 608ZZ bearing before the 609ZZ ones)."""
    catalogue(
        [Doc("exact", CABLES)]
        + [Doc(f"typo-{i}", BATTERIES, typos=1) for i in range(5)]
        + [Doc("other-typo", CABLES, typos=1)]
    )

    result = search_products("lipo battery")

    assert result["category_intent"] == "electronics:batteries"
    assert ids(result) == ["exact"] + [f"typo-{i}" for i in range(5)] + ["other-typo"]


def test_at_most_the_boost_size_moves(catalogue):
    docs = [Doc(f"other-{i}", CABLES) for i in range(3)] + [
        Doc(f"battery-{i}", BATTERIES) for i in range(INTENT_BOOST + 10)
    ]
    catalogue(docs)

    result = search_products("lipo battery", limit=INTENT_BOOST + 4)

    moved = [f"battery-{i}" for i in range(INTENT_BOOST)]
    assert ids(result) == moved + ["other-0", "other-1", "other-2", f"battery-{INTENT_BOOST}"]


def test_only_products_within_the_window_move(catalogue):
    """A category product ranked past the window stays where it is: so a page
    past the window is exactly the normal search's page."""
    docs = [Doc(f"other-{i}", CABLES) for i in range(INTENT_WINDOW)] + [
        Doc(f"battery-{i}", BATTERIES) for i in range(INTENT_WINDOW * 3)
    ]
    catalogue(docs)

    result = search_products("lipo battery", limit=5)

    # Most strong matches are batteries, but none ranks within the window.
    assert result["category_intent"] == "electronics:batteries"
    assert ids(result) == [f"other-{i}" for i in range(5)]


@pytest.mark.parametrize("limit", [1, 3, 7, 24])
def test_pages_join_into_one_order_with_nothing_lost_or_repeated(catalogue, limit):
    """Paging by offset gives the same order as one long page, across the
    window's edge too, where the search switches from two queries to one."""
    docs = (
        [Doc(f"other-{i}", CABLES) for i in range(INTENT_WINDOW // 4)]
        + [Doc(f"battery-{i}", BATTERIES) for i in range(INTENT_WINDOW)]
        + [Doc(f"partial-{i}", BATTERIES, words=1) for i in range(15)]
    )
    catalogue(docs)

    whole = ids(search_products("lipo battery", limit=len(docs)))
    paged: list[str] = []
    for offset in range(0, len(docs), limit):
        paged += ids(search_products("lipo battery", limit=limit, offset=offset))

    assert paged == whole
    assert sorted(paged) == sorted(d.id for d in docs)
    assert whole[:INTENT_BOOST] == [f"battery-{i}" for i in range(INTENT_BOOST)]


def test_a_page_past_the_window_is_one_plain_search(catalogue):
    fake = catalogue(lipo_catalogue())

    result = search_products("lipo battery", limit=10, offset=INTENT_WINDOW)

    assert fake.multi == []
    assert fake.single[0]["offset"] == INTENT_WINDOW
    assert result["category_intent"] is None


# --- holding back -------------------------------------------------------------------------


def test_no_intent_when_no_category_dominates(catalogue):
    """Half batteries, half cables: nothing to read from that."""
    catalogue(
        [Doc("cable-0", CABLES)]
        + [Doc(f"battery-{i}", BATTERIES) for i in range(3)]
        + [Doc(f"cable-{i}", CABLES) for i in range(1, 3)]
    )

    result = search_products("lipo battery")

    assert result["category_intent"] is None
    assert ids(result) == ["cable-0", "battery-0", "battery-1", "battery-2", "cable-1", "cable-2"]


def test_below_the_minimum_even_a_whole_category_is_no_intent():
    """The module's own minimum (the `catalogue` fixture lowers it)."""
    real = search.INTENT_MIN_MATCHES
    assert real >= 3
    facets = {"category_ref": {"a:x": real - 1}, "category_refs": {"a:x": real - 1}}
    assert infer_intent(facets, real - 1) is None
    facets = {"category_ref": {"a:x": real}, "category_refs": {"a:x": real}}
    assert infer_intent(facets, real) == "a:x"


def test_no_intent_from_too_few_strong_matches(catalogue):
    catalogue([Doc(f"b{i}", BATTERIES) for i in range(3)] + [Doc("cable", CABLES, words=1)])
    assert search_products("lipo battery")["category_intent"] == "electronics:batteries"

    # Both strong matches are batteries: all of them, and still too few to count.
    catalogue([Doc("b0", BATTERIES), Doc("b1", BATTERIES), Doc("cable", CABLES, words=1)])
    result = search_products("lipo battery")

    assert result["category_intent"] is None


@pytest.mark.parametrize(
    "query,kwargs",
    [
        ("LM358", {}),  # a part number: its match is the product, whatever its category
        ("lipo battery", {"category": "electronics:batteries"}),  # narrowed already
        ("lipo battery", {"domain": "electronics"}),  # narrowed to a department
        ("lipo battery", {"sort": "price:asc"}),  # an order the visitor chose
        ("lipo battery", {"sort": "supplier_count:desc"}),
        ("lipo battery", {"sort": "last_verified_at:desc"}),
        ("", {}),  # browse: no words to read an intent from
        ("lipo battery", {"intent": False}),  # a caller that wants only a count
    ],
)
def test_intent_holds_back(catalogue, query, kwargs):
    fake = catalogue(lipo_catalogue())

    result = search_products(query, limit=3, offset=1, **kwargs)

    assert fake.multi == [], "held back: the one plain search, as before"
    assert len(fake.single) == 1
    assert (fake.single[0]["offset"], fake.single[0]["limit"]) == (1, 3)
    assert result["category_intent"] is None
    assert ids(result) == [d.id for d in lipo_catalogue()][1:4]


# --- reading the intent from the strong matches' facets --------------------------------------


def test_a_leaf_that_dominates_is_the_intent():
    facets = {
        "category_ref": {"electronics:batteries": 81, "electronics:modules": 3},
        "category_refs": {
            "electronics:batteries": 81,
            "electronics:power": 81,
            "electronics:modules": 3,
            "electronics:boards-modules": 3,
        },
    }
    # The leaf and its group tie: the leaf is the more specific.
    assert infer_intent(facets, 84) == "electronics:batteries"


def test_a_group_is_the_intent_when_its_leaves_dominate_together():
    """ "esp 32": no one leaf holds most matches, but Boards & Modules does."""
    facets = {
        "category_ref": {"electronics:dev-boards": 57, "electronics:wireless": 30},
        "category_refs": {
            "electronics:dev-boards": 57,
            "electronics:wireless": 30,
            "electronics:boards-modules": 87,
            "electronics:other": 4,
        },
    }
    assert infer_intent(facets, 91) == "electronics:boards-modules"


def test_the_share_must_be_exceeded_not_met():
    share = search.INTENT_SHARE
    total = 300
    at = round(total * share)
    facets = {"category_ref": {"a:x": at}, "category_refs": {"a:x": at}}
    assert at / total <= share
    assert infer_intent(facets, total) is None
    facets = {"category_ref": {"a:x": at + 1}, "category_refs": {"a:x": at + 1}}
    assert infer_intent(facets, total) == "a:x"


def test_no_intent_without_strong_matches():
    assert infer_intent({}, 0) is None
    assert infer_intent({}, None) is None
    assert infer_intent({"category_ref": {}, "category_refs": {}}, 40) is None
