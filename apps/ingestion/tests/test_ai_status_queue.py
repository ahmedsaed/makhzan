"""`makhzan_schemas.ai.status`'s queue by priority, each stage's pace and the drain estimate.

The admin's AI view shows each department's stages by priority, what is leased now and by
whom, and when each queue empties at the last hour's pace. `collect` reads them in the same
pass over the jobs as the queue it always printed, so `./makhzan ai status` prints exactly
what it did. The listings are fictional.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from makhzan_schemas.ai import broker as core
from makhzan_schemas.ai import status
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.models import AiJob, AiModelVersion, AiWorker
from test_admin import _listings

CH = "match:computer-hardware"


async def _jobs() -> None:
    """Two departments' first stage: bands of three priorities, a lease, a dead job, and jobs
    done within the last hour and before it."""
    ids = sorted(await _listings(12))
    pairs = [(ids[i], ids[j]) for i in range(12) for j in range(i + 1, 12)]
    now = datetime.now(UTC)
    async with SessionLocal() as session:
        version = AiModelVersion(
            model="h2o",
            model_version="h2o-test",
            prompt_version="K-test",
            weights_revision="0" * 40,
            scoring={},
        )
        worker = AiWorker(
            name="gpu-a", token_sha256=core.token_sha256(core.new_token()), models=["h2o"]
        )
        session.add_all([version, worker])
        await session.flush()
        rows = [
            ("match", 100, "rescore", "queued", now - timedelta(hours=5)),
            ("match", 60, "candidates", "queued", now - timedelta(hours=3)),
            ("match", 60, "candidates", "queued", now - timedelta(hours=9)),
            ("match", 60, "candidates", "dead", now - timedelta(days=2)),
            ("match", 40, "backlog", "leased", now - timedelta(hours=1)),
            (CH, 40, "backlog", "queued", now - timedelta(hours=2)),
            (CH, 40, "backlog", "queued", now - timedelta(hours=4)),
            (CH, 40, "backlog", "queued", now - timedelta(hours=1)),
            (CH, 40, "backlog", "done", now - timedelta(minutes=10)),
            (CH, 40, "backlog", "done", now - timedelta(minutes=50)),
            ("match", 60, "candidates", "done", now - timedelta(minutes=20)),
            ("match", 60, "candidates", "done", now - timedelta(hours=3)),  # before the hour
        ]
        for (a, b), (pipeline, priority, reason, state, created) in zip(pairs, rows, strict=False):
            leased = state == "leased"
            session.add(
                AiJob(
                    pipeline=pipeline,
                    stage="h2o",
                    reason=reason,
                    model_version_id=version.id,
                    listing_a=a,
                    listing_b=b,
                    priority=priority,
                    status=state,
                    created_at=created,
                    lease_id=uuid.uuid4() if leased else None,
                    leased_by=worker.id if leased else None,
                    lease_expires_at=now + timedelta(minutes=5) if leased else None,
                    done_at=created if state == "done" else None,
                )
            )
        await session.commit()


async def test_the_queue_by_priority_adds_up_to_the_queue_it_always_printed():
    await _jobs()
    async with SessionLocal() as session:
        data = await status.collect(session)
    assert {
        k: {x: v[x] for x in ("queued", "leased", "dead", "requests")}
        for k, v in data["queue"].items()
    } == {
        "match.h2o": {"queued": 3, "leased": 1, "dead": 1, "requests": 6},
        f"{CH}.h2o": {"queued": 3, "leased": 0, "dead": 0, "requests": 6},
    }
    bands = data["queue_bands"]["match.h2o"]
    assert [(b["priority"], b["reason"], b["queued"], b["leased"], b["dead"]) for b in bands] == [
        (100, "rescore", 1, 0, 0),
        (60, "candidates", 2, 0, 1),
        (40, "backlog", 0, 1, 0),
    ]
    # Each band's oldest queued job; the stage's is the oldest of them.
    oldest = min(b["oldest_queued"] for b in bands if b.get("oldest_queued"))
    assert datetime.fromisoformat(data["queue"]["match.h2o"]["oldest_queued"]) == (
        datetime.fromisoformat(oldest)
    )
    assert bands[2].get("oldest_queued") is None  # nothing queued at 40, only leased
    # Done in the last hour only; a done job never makes a queue line of its own.
    assert data["done_1h"] == {"match.h2o": 1, f"{CH}.h2o": 2}
    assert data["leases"] == {"match.h2o": {"gpu-a": 1}}


async def test_the_status_text_is_what_it_printed_before_the_new_keys():
    await _jobs()
    async with SessionLocal() as session:
        data = await status.collect(session)
    before = {k: v for k, v in data.items() if k not in ("queue_bands", "done_1h", "leases")}
    text = status.format_text(data)
    assert text == status.format_text(before)
    assert "  queue match.h2o    3 queued (6 requests, oldest 9h), 1 leased, 1 dead" in text
    assert "priority" not in text and "backlog" not in text


def test_the_drain_estimate_follows_the_lease_order_across_departments():
    """One model's jobs drain together, highest priority first, whichever department."""
    data = {
        "queue_bands": {
            "match.h2o": [
                {"priority": 100, "reason": "rescore", "queued": 10, "leased": 0, "dead": 0},
                {"priority": 60, "reason": "candidates", "queued": 90, "leased": 0, "dead": 0},
            ],
            f"{CH}.h2o": [
                {"priority": 40, "reason": "backlog", "queued": 300, "leased": 2, "dead": 0},
            ],
            "match.pplx": [
                {"priority": 80, "reason": "candidates", "queued": 5, "leased": 0, "dead": 0},
            ],
            "audit.h2o": [{"priority": 10, "reason": "audit", "queued": 0, "leased": 0, "dead": 1}],
        },
        "done_1h": {f"{CH}.h2o": 40, "match.h2o": 10},
    }
    est = status.drain(data)
    assert est["rate_1h"] == {"h2o": 50}
    assert est["hours"]["h2o"] == {100: 0.2, 60: 2.0, 40: 8.0}
    assert est["hours"]["pplx"] == {80: None}  # nothing done in the last hour: not moving
    assert est["by_stage"]["match.h2o"] == {"model": "h2o", "done_1h": 10, "hours": 2.0}
    assert est["by_stage"][f"{CH}.h2o"]["hours"] == 8.0
    assert est["by_stage"]["audit.h2o"]["hours"] == 0.0  # nothing queued
    assert est["by_stage"]["match.pplx"]["hours"] is None
    # Every registered stage is there, queued or not.
    assert {"match:computer-hardware.pplx", "audit:computer-hardware.h2o"} <= set(est["by_stage"])
    assert est["next"]["h2o"] == {"priority": 100, "stages": ["match.h2o"]}
    assert est["next"]["pplx"] == {"priority": 80, "stages": ["match.pplx"]}


def test_nothing_queued_drains_in_nothing():
    est = status.drain({"queue_bands": {}, "done_1h": {}})
    assert est["next"] == {} and est["hours"] == {}
    assert all(v["hours"] == 0.0 for v in est["by_stage"].values())
