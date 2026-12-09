"""The search-quality harness's scoring and its judged queries.

The harness itself (search_quality/evaluate.py) is never run in CI: it sends
real searches to a running API. These check only what needs no server: that
the metrics mean what its docstring says, and that the test set parses and
judges every query.
"""

from __future__ import annotations

import re
import uuid

import pytest

from search_quality.evaluate import GRADES, QUERIES, Query, Rule, load, score, summarize


def _hit(id_: str, title: str = "x", refs: tuple[str, ...] = ()) -> dict:
    return {"id": id_, "title_en": title, "category_refs": list(refs)}


def _query(**grades: list[str]) -> Query:
    q = Query("q", "generic", "electronics", "draft")
    for name, ids in grades.items():
        for i in ids:
            q.grades[i] = GRADES[name]
    return q


def test_success_at_3_needs_a_top3_product_when_the_query_has_one():
    q = _query(top3=["a"], top10=["b"])
    assert not score(q, [_hit("b"), _hit("x"), _hit("y"), _hit("a")])["success_at_3"]
    assert score(q, [_hit("x"), _hit("y"), _hit("a")])["success_at_3"]


def test_a_query_judged_top10_only_succeeds_on_those():
    q = _query(top10=["b"])
    assert score(q, [_hit("x"), _hit("b")])["success_at_3"]


def test_rank_metrics():
    q = _query(top3=["a"], top10=["b"], not_top=["bad"])
    r = score(q, [_hit("bad"), _hit("x"), _hit("b"), _hit("a")])
    assert r["rr"] == pytest.approx(1 / 3)
    assert r["first_relevant"] == 3
    assert r["success_at_10"]
    assert r["precision_at_10"] == pytest.approx(0.2)
    assert r["violations"] == ["bad"]
    assert score(q, [_hit("x")]) | {"grades": None} == {
        "success_at_3": False,
        "success_at_10": False,
        "rr": 0.0,
        "precision_at_10": 0.0,
        "first_relevant": None,
        "violations": [],
        "grades": None,
    }
    assert summarize([r, score(q, [_hit("a")])])["mrr"] == pytest.approx((1 / 3 + 1) / 2)


def test_rules_grade_by_category_and_title():
    q = _query()
    q.rules = [
        Rule(2, ("electronics:batteries",), re.compile("lipo", re.I), re.compile("charger", re.I)),
        Rule(-1, (), re.compile("cable", re.I)),
    ]
    assert q.grade(_hit("1", "LiPo 3S", ("electronics:batteries", "electronics:power"))) == 2
    assert q.grade(_hit("2", "LiPo charger", ("electronics:batteries",))) == 0
    assert q.grade(_hit("3", "LiPo 3S", ("electronics:chargers",))) == 0
    assert q.grade(_hit("4", "USB cable")) == -1
    # The better grade wins: a not_top rule does not sink a judged product.
    q.grades["5"] = 2
    assert q.grade(_hit("5", "LiPo cable")) == 2


def test_the_test_set_parses_and_judges_every_query():
    queries = load(QUERIES)
    assert 100 <= len(queries) <= 200
    assert len({q.q for q in queries}) == len(queries), "a query listed twice"
    for q in queries:
        assert q.best > 0 and (q.grades or q.rules), q.q
        assert any(g > 0 for g in q.grades.values()) or any(r.grade > 0 for r in q.rules), q.q
        assert q.status in {"draft", "confirmed"}, q.q
        for pid in q.grades:
            uuid.UUID(pid)
