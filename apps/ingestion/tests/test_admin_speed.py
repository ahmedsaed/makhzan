"""The admin's shared parts and overview, made faster without changing what they show.

The overview reads its AI numbers with `data.ai_summary` instead of the whole
`makhzan_schemas.ai.status.collect`; these check the two agree. The shops and
listings are fictional.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from admin import data
from makhzan_schemas.ai import broker as core
from makhzan_schemas.ai.status import collect
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.models import AiFlag, AiJob, AiModelVersion, AiWorker
from test_admin import _client, _listings, _session, queued  # noqa: F401


def _pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (a, b) if a < b else (b, a)


async def _ai_rows() -> None:
    """Jobs in every status over two stages, workers (one revoked), flags (one dismissed)."""
    ids = await _listings(6)
    pairs = [_pair(ids[i], ids[i + 1]) for i in range(5)]
    async with SessionLocal() as session:
        version = AiModelVersion(
            model="kev",
            model_version="kev-test",
            prompt_version="K-test",
            weights_revision="0" * 40,
            scoring={},
        )
        session.add(version)
        await session.flush()
        statuses = [
            ("kev", "queued", None),
            ("kev", "queued", None),
            ("h2o", "queued", None),
            ("h2o", "leased", uuid.uuid4()),
            ("kev", "done", None),
        ]
        for i, (stage, status, lease) in enumerate(statuses):
            a, b = pairs[i]
            session.add(
                AiJob(
                    pipeline="match",
                    stage=stage,
                    reason="candidates",
                    model_version_id=version.id,
                    listing_a=a,
                    listing_b=b,
                    priority=50,
                    status=status,
                    lease_id=lease,
                    lease_expires_at=datetime.now(UTC) + timedelta(minutes=5) if lease else None,
                )
            )
        # A stage with only a dead job: `collect` lists it with nothing queued.
        a, b = pairs[0]
        session.add(
            AiJob(
                pipeline="match",
                stage="pplx",
                reason="candidates",
                model_version_id=version.id,
                listing_a=a,
                listing_b=b,
                priority=50,
                status="dead",
            )
        )
        for name, revoked in (("box-b", False), ("box-a", False), ("box-c", True)):
            session.add(
                AiWorker(
                    name=name,
                    token_sha256=core.token_sha256(core.new_token()),
                    models=["kev"],
                    revoked_at=datetime.now(UTC) if revoked else None,
                )
            )
        for kind, subject, status in (
            ("version_drift", "box-a/kev", "open"),
            ("version_drift", "box-b/kev", "open"),
            ("poison_job", "box-a/kev", "open"),
            ("poison_job", "box-b/kev", "dismissed"),
        ):
            session.add(AiFlag(kind=kind, subject=subject, status=status, detail={}))
        await session.commit()


async def test_the_ai_summary_matches_the_full_collect():
    await _ai_rows()
    async with SessionLocal() as session:
        full = await collect(session)
    async with SessionLocal() as session:
        summary = await data.ai_summary(session)
    assert summary["mode"] == full["mode"]
    assert summary["flags"] == full["flags"] == {"version_drift": 2, "poison_job": 1}
    assert [(w["name"], w["revoked"]) for w in summary["workers"]] == [
        (w["name"], w["revoked"]) for w in full["workers"]
    ]
    full_queued = {k: v["queued"] for k, v in full["queue"].items() if v["queued"]}
    assert {k: v["queued"] for k, v in summary["queue"].items()} == full_queued
    assert full_queued == {"match.kev": 2, "match.h2o": 1}


async def test_the_ai_summary_with_nothing_there():
    async with SessionLocal() as session:
        full = await collect(session)
    async with SessionLocal() as session:
        summary = await data.ai_summary(session)
    assert summary == {"mode": full["mode"], "queue": {}, "workers": [], "flags": {}}


async def test_the_overview_shows_the_same_ai_tile(queued):  # noqa: F811
    await _ai_rows()
    async with _client() as client:
        await _session(client)
        page = (await client.get("/")).text
    # Three queued jobs, two workers not revoked; the open flags in the attention list.
    assert "3 queued · 2 workers" in page
    assert "AI flags open" in page
    assert "version_drift 2" in page and "poison_job 1" in page


async def test_the_overview_reads_the_nav_counts_once(queued, monkeypatch):  # noqa: F811
    calls = []
    real = data.nav_counts

    async def counting(session):
        calls.append(1)
        return await real(session)

    monkeypatch.setattr(data, "nav_counts", counting)
    async with _client() as client:
        await _session(client)
        calls.clear()
        assert (await client.get("/")).status_code == 200
    assert len(calls) == 1


async def test_the_health_checks_run_at_once_and_keep_their_order(monkeypatch):
    started: list[str] = []
    both = asyncio.Event()

    async def get(self, url, **kw):
        started.append(url)
        if len(started) == 2:
            both.set()
        # Each waits for the other to have started: run one after the other, this times out.
        await asyncio.wait_for(both.wait(), 2)
        if "broker" in url:
            raise httpx.ConnectError("refused")
        return httpx.Response(200)

    monkeypatch.setenv("ADMIN_API_HEALTH_URL", "http://api.test/health")
    monkeypatch.setenv("ADMIN_BROKER_HEALTH_URL", "http://broker.test/ai/v1/health")
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    assert await data.health() == [
        {"name": "API", "url": "http://api.test/health", "ok": True, "error": None},
        {
            "name": "AI broker",
            "url": "http://broker.test/ai/v1/health",
            "ok": False,
            "error": "ConnectError",
        },
    ]


async def test_versioned_static_files_are_cached_and_pages_are_not(queued):  # noqa: F811
    async with _client() as client:
        css = await client.get("/static/admin.css", params={"v": "1"})
        assert css.status_code == 200
        assert css.headers["cache-control"] == "private, max-age=31536000, immutable"
        # Without the version a deploy could not bust it.
        assert (await client.get("/static/admin.js")).headers["cache-control"] == "no-store"
        await _session(client)
        page = await client.get("/")
        assert page.headers["cache-control"] == "no-store"
        assert "/static/admin.css?v=" in page.text


async def test_product_details_are_reused_for_a_few_minutes(monkeypatch):
    """Overview and Crawl share one product-details summary for DETAILS_MAX_AGE; a
    shop's pause or resume reads it again (the page shows who paused it)."""
    calls = []

    async def fake(session, source_filter):
        calls.append(source_filter)
        return {"sources": [{"source_id": "a", "queue": None}]}

    monkeypatch.setattr(data.status, "collect_product_details", fake)
    data.forget_product_details()
    first = await data.product_details(None)
    first["sources"][0]["runs_to_catch_up"] = 3  # what a view adds stays its own
    again = await data.product_details(None)
    assert calls == [None]
    assert "runs_to_catch_up" not in again["sources"][0]
    monkeypatch.setattr(data, "DETAILS_MAX_AGE", -1.0)
    await data.product_details(None)
    assert calls == [None, None]
    monkeypatch.setattr(data, "DETAILS_MAX_AGE", 300.0)
    data.forget_product_details()
    await data.product_details(None)
    assert calls == [None, None, None]
