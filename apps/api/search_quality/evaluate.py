"""Measure search relevance against a judged set of real queries.

Runs every query in `queries.toml` against a makhzan API's `/search`, one request
at a time with a pause between them, and scores the first ten hits against the
judgements:

- **success@3**: one of the query's "top3" products is in the first 3 hits
  (for a query judged with "top10" products only, any of those).
- **success@10**: one of its "top3" or "top10" products is in the first 10.
- **MRR**: the mean of 1 / rank of the first such product in the first 10
  (0 when there is none).
- **P@10**: the share of the first 10 hits judged relevant ("top3" or
  "top10"); unjudged hits count as not relevant, so it is a floor, and the
  measure that moves when something judged irrelevant crowds a page.
- **violations**: queries with a "not_top" product in the first 3.

A judgement names products by id (ids are permanent: a regroup never reissues
one, docs/decisions/0004-stable-product-ids.md), or, for queries too broad to
list every right answer, by rule: a hit whose leaf category is one of
`categories` (or below one) and whose title matches `title` and not
`title_not` (Python regular expressions, case-insensitive), all of those that
are given. A hit takes the best grade it earns; "not_top" counts only for a hit
judged nothing better.

Read-only and standard library only, so it can be pointed at the live site:

    make search-quality                                     # local API on :8000
    make search-quality API=https://makhzan.merope.dev/api  # the live site
    python evaluate.py --json run.json                      # keep a run ...
    python evaluate.py --compare run.json                   # ... and diff the next one

It is not a test: CI never runs it, and nothing here may ever be pointed at a
server that is not read-only to it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import tomllib
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

QUERIES = Path(__file__).with_name("queries.toml")
DEPTH = 10
TOP = 3
GRADES = {"top3": 2, "top10": 1, "not_top": -1}
USER_AGENT = "makhzan-search-quality/1 (+https://makhzan.merope.dev)"


@dataclass(frozen=True)
class Rule:
    grade: int
    categories: tuple[str, ...] = ()
    title: re.Pattern | None = None
    title_not: re.Pattern | None = None

    def matches(self, hit: dict) -> bool:
        if self.categories:
            refs = hit.get("category_refs") or (
                [hit["category_ref"]] if hit.get("category_ref") else []
            )
            if not any(ref in self.categories for ref in refs):
                return False
        text = " | ".join(t for t in (hit.get("title_en"), hit.get("title_ar")) if t)
        if self.title and not self.title.search(text):
            return False
        return not (self.title_not and self.title_not.search(text))


@dataclass
class Query:
    q: str
    kind: str
    department: str
    status: str
    grades: dict[str, int] = field(default_factory=dict)
    rules: list[Rule] = field(default_factory=list)

    def grade(self, hit: dict) -> int:
        """2 for "top3", 1 for "top10", -1 for "not_top", 0 for unjudged."""
        found = [self.grades[hit["id"]]] if hit["id"] in self.grades else []
        found += [rule.grade for rule in self.rules if rule.matches(hit)]
        if not found:
            return 0
        return max(found) if max(found) > 0 else min(found)

    @property
    def best(self) -> int:
        """The grade success@3 asks for: "top3" if the query has any, else "top10"."""
        return max([*self.grades.values(), *(r.grade for r in self.rules), 1])


def _regex(pattern: str | None) -> re.Pattern | None:
    return re.compile(pattern, re.IGNORECASE) if pattern else None


def load(path: Path = QUERIES) -> list[Query]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    queries = []
    for entry in data["query"]:
        query = Query(entry["q"], entry["kind"], entry["department"], entry["status"])
        for name, grade in GRADES.items():
            for pid in entry.get(name, []):
                # The better grade wins if an id is listed twice.
                query.grades[pid] = max(query.grades.get(pid, grade), grade)
        for rule in entry.get("rule", []):
            query.rules.append(
                Rule(
                    GRADES[rule["grade"]],
                    tuple(rule.get("categories", ())),
                    _regex(rule.get("title")),
                    _regex(rule.get("title_not")),
                )
            )
        queries.append(query)
    return queries


def score(query: Query, hits: list[dict]) -> dict:
    """The metrics for one query from its first hits, best first."""
    grades = [query.grade(hit) for hit in hits[:DEPTH]]
    first = next((i for i, g in enumerate(grades) if g > 0), None)
    return {
        "success_at_3": any(g >= query.best for g in grades[:TOP]),
        "success_at_10": first is not None,
        "rr": 0.0 if first is None else 1 / (first + 1),
        "precision_at_10": sum(g > 0 for g in grades) / DEPTH,
        "first_relevant": None if first is None else first + 1,
        "violations": [h["id"] for h, g in zip(hits[:TOP], grades[:TOP], strict=False) if g < 0],
        "grades": grades,
    }


def summarize(results: list[dict]) -> dict:
    n = len(results)
    if not n:
        return {"queries": 0}
    return {
        "queries": n,
        "success_at_3": sum(r["success_at_3"] for r in results) / n,
        "success_at_10": sum(r["success_at_10"] for r in results) / n,
        "mrr": sum(r["rr"] for r in results) / n,
        "precision_at_10": sum(r["precision_at_10"] for r in results) / n,
        "violations": sum(bool(r["violations"]) for r in results),
    }


def search(api: str, q: str, params: dict) -> dict:
    url = f"{api.rstrip('/')}/search?" + urllib.parse.urlencode({"q": q, "limit": DEPTH, **params})
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def run(queries: list[Query], api: str, params: dict, delay: float) -> list[dict]:
    results = []
    for i, query in enumerate(queries):
        if i:
            time.sleep(delay)
        body = search(api, query.q, params)
        hits = body.get("hits", [])
        results.append(
            {
                "q": query.q,
                "kind": query.kind,
                "department": query.department,
                "identifier_query": body.get("identifier_query"),
                "total": body.get("total"),
                "hits": [
                    {"id": h["id"], "title": h.get("title_en") or h.get("title_ar")}
                    for h in hits[:DEPTH]
                ],
                **score(query, hits),
            }
        )
    return results


def _mark(ok: bool) -> str:
    return "yes" if ok else "-"


def report(results: list[dict], out=sys.stdout) -> None:
    width = max([len(r["q"]) for r in results] + [5])
    print(f"{'query':<{width}}  kind         s@3  s@10  RR    P@10  viol  top hit", file=out)
    for r in results:
        top = r["hits"][0]["title"] if r["hits"] else "(no results)"
        grade = r["grades"][0] if r["grades"] else 0
        print(
            f"{r['q']:<{width}}  {r['kind']:<11}  {_mark(r['success_at_3']):<3}  "
            f"{_mark(r['success_at_10']):<4}  {r['rr']:.2f}  {r['precision_at_10']:.1f}   "
            f"{len(r['violations']) or '-':<4}  "
            f"[{grade:+d}] {(top or '')[:70]}",
            file=out,
        )
    print(file=out)
    _summary_table(results, out)


def _summary_table(results: list[dict], out) -> None:
    groups: dict[str, list[dict]] = {"ALL": results}
    for r in results:
        groups.setdefault(f"kind:{r['kind']}", []).append(r)
    for r in results:
        groups.setdefault(f"dept:{r['department']}", []).append(r)
    print(
        f"{'group':<26}  {'n':>4}  {'s@3':>6}  {'s@10':>6}  {'MRR':>6}  {'P@10':>6}  viol", file=out
    )
    for name, rows in groups.items():
        s = summarize(rows)
        print(
            f"{name:<26}  {s['queries']:>4}  {s['success_at_3']:>6.1%}  "
            f"{s['success_at_10']:>6.1%}  {s['mrr']:>6.3f}  {s['precision_at_10']:>6.3f}  "
            f"{s['violations']}",
            file=out,
        )


def compare(before: dict, after: list[dict], out=sys.stdout) -> None:
    """Per-query wins and regressions against an earlier run's JSON."""
    old = {r["q"]: r for r in before["results"]}
    wins, losses = [], []
    for r in after:
        b = old.get(r["q"])
        if b is None:
            continue
        delta = (
            (r["success_at_3"] - b["success_at_3"]) * 4
            + (r["success_at_10"] - b["success_at_10"]) * 2
            + (r["rr"] - b["rr"])
            + (r["precision_at_10"] - b.get("precision_at_10", 0))
            - (bool(r["violations"]) - bool(b["violations"])) * 2
        )
        line = (
            f"{r['q']:<28} s@3 {_mark(b['success_at_3'])}->{_mark(r['success_at_3'])}  "
            f"s@10 {_mark(b['success_at_10'])}->{_mark(r['success_at_10'])}  "
            f"RR {b['rr']:.2f}->{r['rr']:.2f}  "
            f"P@10 {b.get('precision_at_10', 0):.1f}->{r['precision_at_10']:.1f}  "
            f"viol {len(b['violations'])}->{len(r['violations'])}"
        )
        if delta > 1e-9:
            wins.append((delta, line))
        elif delta < -1e-9:
            losses.append((delta, line))
    common = [r for r in after if r["q"] in old]
    b_sum = summarize([old[r["q"]] for r in common])
    a_sum = summarize(common)
    print(f"Compared on {len(common)} queries in both runs.", file=out)
    for key in ("success_at_3", "success_at_10", "mrr", "precision_at_10"):
        print(f"  {key:<14} {b_sum[key]:.3f} -> {a_sum[key]:.3f}", file=out)
    print(f"  {'violations':<14} {b_sum['violations']} -> {a_sum['violations']}", file=out)
    print(f"\nBetter ({len(wins)}):", file=out)
    for _, line in sorted(wins, reverse=True):
        print("  " + line, file=out)
    print(f"\nWorse ({len(losses)}):", file=out)
    for _, line in sorted(losses):
        print("  " + line, file=out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--api", default="http://localhost:8000", help="API base URL")
    parser.add_argument("--queries", type=Path, default=QUERIES)
    parser.add_argument("--delay", type=float, default=0.5, help="seconds between requests")
    parser.add_argument(
        "--in-stock", action="store_true", help="search as the site does by default: in stock only"
    )
    parser.add_argument("--kind", action="append", help="only queries of this kind (repeatable)")
    parser.add_argument(
        "--skip-department", action="append", default=[], help="leave a department out"
    )
    parser.add_argument("--json", type=Path, help="write the run here, to diff later")
    parser.add_argument("--compare", type=Path, help="an earlier run's JSON to diff against")
    args = parser.parse_args(argv)

    queries = [
        q
        for q in load(args.queries)
        if (not args.kind or q.kind in args.kind) and q.department not in args.skip_department
    ]
    params = {"in_stock": "true"} if args.in_stock else {}
    results = run(queries, args.api, params, args.delay)
    report(results)
    if args.compare:
        print()
        compare(json.loads(args.compare.read_text()), results)
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "api": args.api,
                    "at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "params": params,
                    "summary": summarize(results),
                    "results": results,
                },
                ensure_ascii=False,
                indent=1,
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
