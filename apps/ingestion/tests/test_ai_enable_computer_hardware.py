"""Serving computer hardware, simulated: `policy.DOMAINS = ("electronics", "computer-hardware")`.

What changes on the day the department is added, end to end against a real database and the
broker's own functions, with no model: the first daily run records the new department's
baseline and offers none of its pairs; the backlog queues its pairs in its own pipeline at its
own prompt version; a worker leases both departments' jobs, each at its pipeline's prompt;
decisions are written and read back per department; the audit and the import are per
department too. Electronics goes on exactly as before.

`policy.DOMAINS` is copied by value into the modules that read it, and `PIPELINES` is built at
import: `serve_computer_hardware` patches each of them, as editing `policy.py` would. The shops,
listings and codes are fictional.
"""

from __future__ import annotations

import json
import sys
import uuid
from decimal import Decimal

import pytest
from makhzan_schemas.ai import broker as core
from makhzan_schemas.ai import candidates as producers
from makhzan_schemas.ai import pipelines, policy, status
from makhzan_schemas.ai.decisions import load_ai_same
from makhzan_schemas.ai.policy import MODELS
from makhzan_schemas.ai.prompts import PROMPT_VERSIONS
from makhzan_schemas.ai.render import load_shown, render
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import SourceType
from makhzan_schemas.models import (
    AiDecision,
    AiJob,
    AiModelVersion,
    AiWorker,
    Listing,
    Product,
    Supplier,
)
from makhzan_schemas.overrides import Overrides, pair
from sqlalchemy import select

from worker import ai_import
from worker.ai_import import ImportRefused

CH = "computer-hardware"
SERVED = ("electronics", CH)
CH_MATCH, CH_AUDIT = "match:computer-hardware", "audit:computer-hardware"


@pytest.fixture
def serve_computer_hardware(monkeypatch):
    """`policy.DOMAINS` with computer hardware added, everywhere it is read."""
    served = policy.DOMAINS
    patched = []
    for name, module in list(sys.modules.items()):
        if name.startswith(("makhzan_schemas", "worker")) and (
            getattr(module, "DOMAINS", None) is served
        ):
            monkeypatch.setattr(module, "DOMAINS", SERVED)
            patched.append(name)
    for name, defined in pipelines.DEFINED.items():
        if defined.domain == CH:
            monkeypatch.setitem(pipelines.PIPELINES, name, defined)
    # Every module that copies DOMAINS: one missed would keep serving electronics only.
    assert {
        "makhzan_schemas.ai.policy",
        "makhzan_schemas.ai.pipelines",
        "makhzan_schemas.ai.candidates",
        "makhzan_schemas.ai.decisions",
    } <= set(patched)
    return patched


async def _shop(slug: str) -> Supplier:
    supplier = Supplier(id=uuid.uuid4(), slug=slug, name=slug, source_type=SourceType.SCRAPED)
    async with SessionLocal() as session:
        session.add(supplier)
        await session.commit()
    return supplier


async def _listing(shop, title, domain, *, product=None, via=None) -> uuid.UUID:
    listing = Listing(
        id=uuid.uuid4(),
        supplier_id=shop.id,
        source=shop.slug,
        source_type=SourceType.SCRAPED,
        external_id=str(uuid.uuid4()),
        domain=domain,
        title_en=title,
        price=Decimal("1000"),
        images=[],
        attributes={},
        product_id=product,
        matched_via=via,
    )
    async with SessionLocal() as session:
        session.add(listing)
        await session.commit()
    return listing.id


async def _jobs() -> list[AiJob]:
    async with SessionLocal() as session:
        return list(await session.scalars(select(AiJob).order_by(AiJob.id)))


async def _prompt_of(job: AiJob) -> str:
    async with SessionLocal() as session:
        return (await session.get(AiModelVersion, job.model_version_id)).prompt_version


async def _score_through_the_broker(model: str, p: float) -> list[dict]:
    """One worker serving `model`: hello, lease everything queued for it, post `p` for every
    request. Returns the leased jobs as the worker saw them."""
    async with SessionLocal() as session:
        worker = AiWorker(
            name=f"test-{model}-{uuid.uuid4().hex[:6]}",
            token_sha256=core.token_sha256(core.new_token()),
            models=[model],
        )
        session.add(worker)
        await session.flush()
        now = await core.db_now(session)
        version = MODELS[model]
        hello = await core.hello(
            session,
            worker,
            {
                "models": {
                    model: {
                        "model_version": version.model_version,
                        "weights_revision": version.weights_revision,
                    }
                }
            },
            now,
        )
        announced = {
            (s["pipeline"], s["stage"]): s["prompt_version"]
            for s in hello["models"][model]["stages"]
        }
        lease = await core.lease(
            session,
            worker,
            {
                "session": hello["session"],
                "model": model,
                "model_version": version.model_version,
                "max_jobs": 50,
            },
            now,
        )
        for job in lease["jobs"]:
            assert job["prompt_version"] in announced.values()
            await core.results(
                session,
                worker,
                {
                    "session": hello["session"],
                    "lease_id": lease["lease_id"],
                    "job_id": job["job_id"],
                    "scores": [
                        {"order": r["order"], "request_sha256": r["request_sha256"], "p": p}
                        for r in job["requests"]
                    ],
                },
                now,
            )
        await session.commit()
    return lease["jobs"]


async def test_the_day_computer_hardware_is_served(serve_computer_hardware):
    a, b = await _shop("enable-shop-a"), await _shop("enable-shop-b")
    e1 = await _listing(a, "carbon film resistor 10k ohm", "electronics")
    async with SessionLocal() as session:
        # Before the day: electronics' baseline, recorded long ago.
        await producers.run(session, producers.CandidatesTrigger())
        await session.commit()
    h1 = await _listing(a, "Acme Fury 32GB DDR5 6000MHz desktop memory", CH)
    h2 = await _listing(b, "Acme Fury 32GB DDR5 6000MHz memory kit", CH)
    e2 = await _listing(b, "carbon film resistor 10k ohm quarter watt", "electronics")

    # The first daily run with computer hardware served: its baseline, none of its pairs;
    # electronics' new listing is offered as on any other day.
    async with SessionLocal() as session:
        daily = await producers.daily(session)
        await session.commit()
    candidates = next(r for r in daily if r.get("trigger") == "candidates")
    assert candidates["baseline"] == 2
    jobs = await _jobs()
    assert [(j.pipeline, j.stage) for j in jobs] == [("match", "h2o")]
    assert (jobs[0].listing_a, jobs[0].listing_b) == pair(e1, e2)

    # The backlog: computer hardware's pair, in its own pipeline, at its own prompt version.
    async with SessionLocal() as session:
        await producers.backlog(session)
        await session.commit()
    by_pipeline = {j.pipeline: j for j in await _jobs()}
    assert set(by_pipeline) == {"match", CH_MATCH}
    hardware = by_pipeline[CH_MATCH]
    assert (hardware.listing_a, hardware.listing_b, hardware.stage) == (*pair(h1, h2), "h2o")
    assert hardware.priority == 40  # the backlog's
    assert await _prompt_of(hardware) == PROMPT_VERSIONS["computer-hardware/K2-150"]
    assert await _prompt_of(by_pipeline["match"]) == PROMPT_VERSIONS["K2-150"] == "K2-150@6aef2c6c"

    # One worker per model drains both departments, each job at its pipeline's prompt.
    first = await _score_through_the_broker("h2o", 0.9)
    assert sorted(j["prompt_version"] for j in first) == sorted(
        [PROMPT_VERSIONS["K2-150"], PROMPT_VERSIONS["computer-hardware/K2-150"]]
    )
    second = await _score_through_the_broker("pplx", 0.97)
    assert sorted(j["prompt_version"] for j in second) == sorted(
        [PROMPT_VERSIONS["K1-full"], PROMPT_VERSIONS["computer-hardware/K1-full"]]
    )

    # Decisions, per department, and the regroup reads both.
    async with SessionLocal() as session:
        decisions = {
            (d.listing_a, d.listing_b): d for d in await session.scalars(select(AiDecision))
        }
        ai = await load_ai_same(session, Overrides())
        report = await status.collect(session)
    assert decisions[pair(e1, e2)].pipeline == "match"
    assert decisions[pair(h1, h2)].pipeline == CH_MATCH
    assert {d.outcome for d in decisions.values()} == {"same"}
    assert {pair(e1, e2), pair(h1, h2)} <= ai.pairs
    assert report["decisions"]["match"]["same"] == report["decisions"][CH_MATCH]["same"] == 1


async def test_rules_merged_pairs_are_audited_once_in_their_own_department(
    serve_computer_hardware,
):
    a, b = await _shop("audit-shop-a"), await _shop("audit-shop-b")
    product = Product(id=uuid.uuid4(), group_key=f"test:{uuid.uuid4()}")
    async with SessionLocal() as session:
        session.add(product)
        await session.commit()
    x = await _listing(a, "Acme ZX750 750W power supply", CH, product=product.id, via="rules")
    y = await _listing(b, "Acme ZX750 750W PSU", CH, product=product.id, via="rules")
    async with SessionLocal() as session:
        first = await producers.run(session, producers.AuditTrigger())
        await session.commit()
    assert first["offered"] == 1
    [job] = await _jobs()
    assert (job.pipeline, job.listing_a, job.listing_b) == (CH_AUDIT, *pair(x, y))
    async with SessionLocal() as session:
        again = await producers.run(session, producers.AuditTrigger())
        await session.commit()
    # Counted as audited in its own audit pipeline, not offered again.
    assert again["audited"] == 1 and again["offered"] == 0


async def _ch_lines(x, y, stage, ab: float, ba: float) -> list[dict]:
    a, b = pair(x, y)
    async with SessionLocal() as session:
        shown = await load_shown(session, (a, b))
    rendered = render(stage, shown[a], shown[b])
    model = MODELS[stage.model]
    return [
        {
            "listing_a": str(a),
            "listing_b": str(b),
            "order": order,
            "p": p,
            "model": stage.model,
            "model_version": model.model_version,
            "weights_revision": model.weights_revision,
            "prompt_variant": stage.prompt,
            "prompt_version": stage.prompt_version,
            "request_sha256": rendered.sha256[order].hex(),
            "content_sha256_a": shown[a].content_sha256.hex(),
            "content_sha256_b": shown[b].content_sha256.hex(),
            "hash_version": 2,
            "scored_at": "2026-12-20T00:00:00+00:00",
            "source": "test",
        }
        for order, p in (("ab", ab), ("ba", ba))
    ]


async def _ch_backlog(tmp_path):
    a, b = await _shop("import-shop-a"), await _shop("import-shop-b")
    x = await _listing(a, "Acme NV9 1TB NVMe SSD", CH)
    y = await _listing(b, "Acme NV9 1TB M.2 NVMe SSD", CH)
    h2o, pplx = pipelines.DEFINED[CH_MATCH].stages
    for name, rows in (
        ("h2o", await _ch_lines(x, y, h2o, 0.9, 0.88)),
        ("pplx", await _ch_lines(x, y, pplx, 0.99, 0.97)),
    ):
        with (tmp_path / f"scores-{name}.jsonl").open("w") as handle:
            handle.writelines(json.dumps(r) + "\n" for r in rows)
    return x, y


async def test_a_computer_hardware_backlog_imports_into_its_own_pipeline(
    tmp_path, serve_computer_hardware
):
    x, y = await _ch_backlog(tmp_path)
    # The default is electronics' pipeline, which refuses another department's scores by name.
    with pytest.raises(ImportRefused, match=r"--pipeline match:computer-hardware"):
        await ai_import.import_scores(tmp_path, log=lambda *_: None)
    report = await ai_import.import_scores(tmp_path, pipeline_name=CH_MATCH, log=lambda *_: None)
    assert dict(report.written) == {"same": 1}
    async with SessionLocal() as session:
        [decision] = await session.scalars(select(AiDecision))
        prompt_of = {v.id: v.prompt_version for v in await session.scalars(select(AiModelVersion))}
    assert (decision.pipeline, decision.listing_a, decision.listing_b) == (CH_MATCH, *pair(x, y))
    # The decision rests on the department's own judges: its prompt versions, not electronics'.
    assert {
        name: prompt_of[entry["model_version_id"]] for name, entry in decision.scores.items()
    } == {
        "h2o": PROMPT_VERSIONS["computer-hardware/K2-150"],
        "pplx": PROMPT_VERSIONS["computer-hardware/K1-full"],
    }
    checked = await ai_import.verify(tmp_path, pipeline_name=CH_MATCH)
    assert checked.mismatches == [] and dict(checked.written) == {"same": 1}
    args = ai_import._parser().parse_args([str(tmp_path), "--verify", "--pipeline", CH_MATCH])
    assert await ai_import.main(args) == 0


async def test_the_import_refuses_a_department_not_served(tmp_path):
    # A department whose pipeline is defined but not registered (computer hardware before
    # 2026-12-15): taken out of the registry here, as leaving policy.DOMAINS would, and put
    # back in its place afterwards (the registry's order is what workers lease in).
    saved = dict(pipelines.PIPELINES)
    del pipelines.PIPELINES[CH_MATCH]
    try:
        with pytest.raises(ImportRefused, match=r"not in policy\.DOMAINS"):
            await ai_import.import_scores(tmp_path, pipeline_name=CH_MATCH, log=lambda *_: None)
    finally:
        pipelines.PIPELINES.clear()
        pipelines.PIPELINES.update(saved)
    with pytest.raises(ImportRefused, match=r"decides nothing"):
        await ai_import.import_scores(tmp_path, pipeline_name="audit", log=lambda *_: None)
    with pytest.raises(ImportRefused, match=r"not registered"):
        await ai_import.import_scores(tmp_path, pipeline_name="match:tools", log=lambda *_: None)


def test_the_web_page_names_the_departments_policy_serves():
    """`AI_DEPARTMENTS` (the /how-we-use-ai copy) is `policy.DOMAINS`; the web test holds the
    same from its side, so neither can change alone."""
    import re
    from pathlib import Path

    source = (Path(__file__).parents[3] / "apps/web/lib/content/ai.ts").read_text()
    found = re.search(r"AI_DEPARTMENTS: readonly string\[\] = \[([^\]]*)\]", source)
    assert found, "AI_DEPARTMENTS not found in apps/web/lib/content/ai.ts"
    assert tuple(re.findall(r'"([^"]+)"', found.group(1))) == policy.DOMAINS


def test_status_prints_each_departments_audit_once_there_are_two():
    entry = {"scored": 3, "below": [[0.578, 1], [0.19, 0]]}
    data = {
        "at": "2026-12-20T12:00:00+00:00",
        "mode": "live",
        "policy": {"name": "p2", "thresholds": {"h2o": 0.578}},
        "judges": {},
        "queue": {},
        "throughput": {},
        "nights": {},
        "workers": [],
        "flags": {},
        "decisions": {},
        "rescore_due": {"due": 0, "open_job": 0, "dead_job": 0, "no_job": 0},
        "audit": {
            "scored": 6,
            "by_model": {"h2o": {"scored": 6, "below": [[0.578, 2], [0.19, 0]]}},
            "by_pipeline": {"audit": {"h2o": entry}, CH_AUDIT: {"h2o": entry}},
        },
    }
    text = status.format_text(data)
    assert "audit h2o    6 rules-merged pairs scored" in text
    assert f"{CH_AUDIT} h2o: 3 scored; below 0.578: 1, below 0.19: 0" in text
    del data["audit"]["by_pipeline"][CH_AUDIT]
    assert CH_AUDIT not in status.format_text(data)


async def test_each_department_is_judged_by_its_own_pass_marks(serve_computer_hardware):
    """p3 (owner, 2026-12-15): computer hardware's pplx passes at 0.92, electronics' at 0.95; a
    lease tells the worker each stage's own mark to stop below."""
    a, b = await _shop("marks-shop-a"), await _shop("marks-shop-b")
    async with SessionLocal() as session:
        await producers.run(session, producers.CandidatesTrigger())
        await session.commit()
    e1 = await _listing(a, "carbon film resistor 10k ohm", "electronics")
    e2 = await _listing(b, "carbon film resistor 10k ohm quarter watt", "electronics")
    h1 = await _listing(a, "Acme Fury 32GB DDR5 6000MHz desktop memory", CH)
    h2 = await _listing(b, "Acme Fury 32GB DDR5 6000MHz memory kit", CH)
    async with SessionLocal() as session:
        await producers.backlog(session)
        await session.commit()

    first = await _score_through_the_broker("h2o", 0.9)
    second = await _score_through_the_broker("pplx", 0.93)
    pipeline_of = {j.id: j.pipeline for j in await _jobs()}
    # below min(0.578, the H2O floor 0.19) one order settles a pair, in both departments
    assert {pipeline_of[j["job_id"]]: j["stop_below"] for j in first} == {
        "match": 0.19,
        CH_MATCH: 0.19,
    }
    assert {pipeline_of[j["job_id"]]: j["stop_below"] for j in second} == {
        "match": 0.95,
        CH_MATCH: 0.92,
    }

    async with SessionLocal() as session:
        decisions = {
            (d.listing_a, d.listing_b): d for d in await session.scalars(select(AiDecision))
        }
    electronics, hardware = decisions[pair(e1, e2)], decisions[pair(h1, h2)]
    assert (electronics.outcome, electronics.decided_by) == ("not_same", "pplx")
    assert (hardware.outcome, hardware.decided_by) == ("same", "pplx")
    assert electronics.policy_version == hardware.policy_version == "p3"
