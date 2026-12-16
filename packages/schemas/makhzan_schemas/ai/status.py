"""AI matching's numbers: what `GET /ai/v1/status`, `./makhzan ai status` and
`make status` show. Read-only.

- the mode and policy, and each stage's current judge;
- the queue by pipeline and stage: queued, leased and dead jobs, the oldest
  queued, and requests owed (two a job, an upper bound); the same by priority
  and reason (`queue_bands`), the jobs each stage finished in the last hour
  (`done_1h`) and the workers holding leases (`leases`), from which `drain`
  estimates when each queue empties at the current pace;
- throughput over the last 24 hours, per model: scores and the median
  seconds a request; and scores per day over the last 7 (`daily`);
- workers: models, last seen, the last hello's device, window and model
  versions, scores in the last 24 hours, revoked;
- projected nights to drain each model's queue, at the median seconds a
  request and the windows its workers reported (none reported: unknown);
- open flags by kind;
- decisions: standing by pipeline and outcome, written in the last 7 days,
  stale and revoked; what the last live regroup found of the standing "same"
  ones (`effect`: in effect, blocked by reason, inactive, overridden, not yet
  checked) and when that regroup ran (`worker_state['ai_effects_checked_at']`,
  kept when the mode goes off, so its age says how old they are); re-scores
  due (P6: a standing decision whose text or
  judge changed), with how many have an open job, a dead one, or none, also
  per pipeline (`by_pipeline`);
- the audit (P12): rules-merged pairs scored, per judge, and how many fell
  below that judge's match threshold and below its group-check floor (Kev:
  0.8 and 0.05; H2O since D25: 0.578 and 0.19). No audit threshold is chosen;
  these are counts only.
"""

from __future__ import annotations

import statistics
import time
from datetime import datetime, timedelta

from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from makhzan_schemas.ai.decisions import (
    BLOCKED,
    IN_EFFECT,
    INACTIVE,
    OVERRIDDEN,
    REVOKED,
    STALE,
    STANDING,
    effects_checked_at,
)
from makhzan_schemas.ai import fields as content_fields
from makhzan_schemas.ai.mode import ai_mode
from makhzan_schemas.ai.pipelines import PIPELINES
from makhzan_schemas.ai.pipelines import SAME as SAME_OUTCOME
from makhzan_schemas.ai.policy import ACTIVE, JUDGE_FLOORS, MODELS, POLICIES, thresholds
from makhzan_schemas.enums import ListingStatus
from makhzan_schemas.models import (
    AiDecision,
    AiFlag,
    AiJob,
    AiListingState,
    AiModelVersion,
    AiScore,
    AiWorker,
    Listing,
)


def _audit_below() -> dict[str, tuple[float, float]]:
    """P12's two counts, per first-stage judge: its match threshold (in the active policy, or
    the latest policy naming it, for a judge since replaced) and its group-check floor."""
    newest_first = [ACTIVE, *reversed([name for name in POLICIES if name != ACTIVE])]
    out = {}
    for model, floor in JUDGE_FLOORS.items():
        named = [POLICIES[name][model] for name in newest_first if model in POLICIES[name]]
        if named:
            out[model] = (named[0], floor)
    return out


#: From the policy registry: Kev 0.8 and 0.05, H2O 0.578 and 0.19 today.
AUDIT_BELOW: dict[str, tuple[float, float]] = _audit_below()

#: `ai_decisions.effect` in the order status prints it; None is "unchecked".
EFFECTS = (IN_EFFECT, BLOCKED, INACTIVE, OVERRIDDEN)


def _new_decisions_entry() -> dict:
    return {
        "same": 0,
        "not_same": 0,
        STALE: 0,
        REVOKED: 0,
        "new_7d": {},
        "effects": {**{e: 0 for e in EFFECTS}, "unchecked": 0},
        "blocked": {},
    }


def _window_seconds(window: str | None) -> int | None:
    """ "00:30-04:30" -> 14400; a window across midnight wraps."""
    if not window or "-" not in window:
        return None
    try:
        start, end = window.split("-", 1)
        sh, sm = (int(x) for x in start.split(":"))
        eh, em = (int(x) for x in end.split(":"))
    except ValueError:
        return None
    seconds = ((eh * 60 + em) - (sh * 60 + sm)) * 60
    return seconds if seconds > 0 else seconds + 86400


#: The last `_rescore_due` a caller allowed to be reused, by the judges it was read at:
#: `{judges: (time.monotonic() when read, counts)}`. Empty unless `rescore_max_age` is given.
_RESCORE_MEMO: dict[tuple, tuple[float, dict]] = {}


def forget_rescore_due() -> None:
    """Drop the reused `rescore_due`, so the next `collect` reads it again."""
    _RESCORE_MEMO.clear()


async def collect(session: AsyncSession, *, rescore_max_age: float = 0.0) -> dict:
    """Everything above, read now, except `rescore_due` when `rescore_max_age` is given:
    then the counts read within that many seconds at the same judges are reused (the
    dashboard's AI view, which reloads often; reading them walks every standing decision).
    The CLI and the broker give none, and read everything every time."""
    now: datetime = await session.scalar(select(func.now()))
    versions = {row.id: row for row in await session.scalars(select(AiModelVersion))}
    current_judge: dict[tuple[str, str], int | None] = {}
    for p in PIPELINES.values():
        for s in p.stages:
            match = next(
                (
                    v.id
                    for v in versions.values()
                    if v.model == s.model
                    and v.model_version == s.model_version
                    and v.prompt_version == s.prompt_version
                ),
                None,
            )
            current_judge[(p.name, s.name)] = match

    # One pass over the jobs: the open and dead ones by priority and reason, and those done in
    # the last hour (each stage's current pace). `queue` is their sum per stage, as it always was.
    queue_rows = await session.execute(
        select(
            AiJob.pipeline,
            AiJob.stage,
            AiJob.status,
            AiJob.priority,
            AiJob.reason,
            func.count(),
            func.min(AiJob.created_at),
        )
        .where(
            or_(
                AiJob.status.in_(("queued", "leased", "dead")),
                and_(AiJob.status == "done", AiJob.done_at >= now - timedelta(hours=1)),
            )
        )
        .group_by(AiJob.pipeline, AiJob.stage, AiJob.status, AiJob.priority, AiJob.reason)
    )
    queue: dict[str, dict] = {}
    bands: dict[str, dict[tuple[int, str], dict]] = {}
    done_1h: dict[str, int] = {}
    oldest_queued: dict[str, datetime] = {}
    for pipeline_name, stage, status, priority, reason, count, oldest in queue_rows:
        key = f"{pipeline_name}.{stage}"
        if status == "done":
            done_1h[key] = done_1h.get(key, 0) + count
            continue
        entry = queue.setdefault(
            key, {"queued": 0, "leased": 0, "dead": 0, "oldest_queued": None, "requests": 0}
        )
        band = bands.setdefault(key, {}).setdefault(
            (priority, reason),
            {"priority": priority, "reason": reason, "queued": 0, "leased": 0, "dead": 0},
        )
        entry[status] += count
        band[status] += count
        if status == "queued":
            band["oldest_queued"] = oldest.isoformat() if oldest else None
            if oldest and (key not in oldest_queued or oldest < oldest_queued[key]):
                oldest_queued[key] = oldest
                entry["oldest_queued"] = oldest.isoformat()
            entry["requests"] = 2 * entry["queued"]
    queue_bands = {
        key: sorted(rows.values(), key=lambda b: (-b["priority"], b["reason"]))
        for key, rows in sorted(bands.items())
    }
    # Who holds the leased jobs now (`ix_ai_job_lease_expiry` covers them: a handful of rows).
    leases: dict[str, dict[str, int]] = {}
    for pipeline_name, stage, name, count in await session.execute(
        select(AiJob.pipeline, AiJob.stage, AiWorker.name, func.count())
        .outerjoin(AiWorker, AiWorker.id == AiJob.leased_by)
        .where(AiJob.status == "leased")
        .group_by(AiJob.pipeline, AiJob.stage, AiWorker.name)
    ):
        leases.setdefault(f"{pipeline_name}.{stage}", {})[name or "?"] = count

    since = now - timedelta(hours=24)
    scored = await session.execute(
        select(AiModelVersion.model, AiScore.seconds)
        .join(AiModelVersion, AiModelVersion.id == AiScore.model_version_id)
        .where(AiScore.scored_at >= since)
    )
    per_model: dict[str, list[float]] = {}
    counts_24h: dict[str, int] = {}
    for model, seconds in scored:
        counts_24h[model] = counts_24h.get(model, 0) + 1
        if seconds is not None:
            per_model.setdefault(model, []).append(seconds)
    median: dict[str, float | None] = {}
    for model in MODELS:
        recent = per_model.get(model)
        if not recent:
            # Fall back to the last 1,000 scores of any age.
            recent = list(
                await session.scalars(
                    select(AiScore.seconds)
                    .join(AiModelVersion, AiModelVersion.id == AiScore.model_version_id)
                    .where(AiModelVersion.model == model, AiScore.seconds.is_not(None))
                    .order_by(AiScore.scored_at.desc())
                    .limit(1000)
                )
            )
        median[model] = round(statistics.median(recent), 1) if recent else None
    throughput = {
        model: {"scores_24h": counts_24h.get(model, 0), "median_seconds": median[model]}
        for model in MODELS
    }

    # Scores per UTC day over the last 7, for the dashboard's nightly trend.
    day = func.date_trunc("day", AiScore.scored_at)
    daily = {
        d.date().isoformat(): n
        for d, n in await session.execute(
            select(day, func.count())
            .where(AiScore.scored_at >= now - timedelta(days=7))
            .group_by(day)
            .order_by(day)
        )
    }
    by_worker = dict(
        (
            await session.execute(
                select(AiScore.worker_id, func.count())
                .where(AiScore.scored_at >= since, AiScore.worker_id.is_not(None))
                .group_by(AiScore.worker_id)
            )
        ).all()
    )

    workers = []
    window_by_model: dict[str, int] = {}
    for w in await session.scalars(select(AiWorker).order_by(AiWorker.name)):
        hello = w.last_hello or {}
        config = hello.get("config") or {}
        window = config.get("window")
        workers.append(
            {
                "name": w.name,
                "models": list(w.models),
                "last_seen_at": w.last_seen_at.isoformat() if w.last_seen_at else None,
                "revoked": w.revoked_at is not None,
                "device": hello.get("device"),
                "dtype": hello.get("dtype"),
                "threads": hello.get("threads"),
                "window": window,
                "scores_24h": by_worker.get(w.id, 0),
                # What the last hello reported, by model key.
                "versions": {
                    key: (entry or {}).get("model_version")
                    for key, entry in (hello.get("models") or {}).items()
                    if isinstance(entry, dict)
                },
            }
        )
        seconds = _window_seconds(window)
        recent = w.last_seen_at is not None and w.last_seen_at >= now - timedelta(days=7)
        if w.revoked_at is None and seconds and recent:
            for model in w.models:
                window_by_model[model] = window_by_model.get(model, 0) + seconds

    owed_by_model: dict[str, int] = {}
    for key, entry in queue.items():
        pipeline_name, stage = key.split(".", 1)
        p = PIPELINES.get(pipeline_name)
        if p is None:
            continue
        try:
            model = p.stage(stage).model
        except ValueError:
            continue
        owed_by_model[model] = owed_by_model.get(model, 0) + entry["requests"]
    nights = {}
    for model in MODELS:
        owed = owed_by_model.get(model, 0)
        per_night = window_by_model.get(model)
        if not owed:
            nights[model] = 0.0
        elif median[model] and per_night:
            nights[model] = round(owed * median[model] / per_night, 1)
        else:
            nights[model] = None

    flags = dict(
        (
            await session.execute(
                select(AiFlag.kind, func.count())
                .where(AiFlag.status == "open")
                .group_by(AiFlag.kind)
            )
        ).all()
    )

    decision_rows = await session.execute(
        select(AiDecision.pipeline, AiDecision.state, AiDecision.outcome, func.count()).group_by(
            AiDecision.pipeline, AiDecision.state, AiDecision.outcome
        )
    )
    decisions: dict[str, dict] = {}
    for pipeline_name, state, outcome, count in decision_rows:
        entry = decisions.setdefault(pipeline_name, _new_decisions_entry())
        if state == STANDING:
            entry[outcome] = count
        else:
            entry[state] += count
    recent_rows = await session.execute(
        select(AiDecision.pipeline, AiDecision.outcome, func.count())
        .where(AiDecision.state == STANDING, AiDecision.created_at >= now - timedelta(days=7))
        .group_by(AiDecision.pipeline, AiDecision.outcome)
    )
    for pipeline_name, outcome, count in recent_rows:
        decisions.setdefault(pipeline_name, _new_decisions_entry())["new_7d"][outcome] = count
    # What the last live regroup found of each standing "same" decision.
    effect_rows = await session.execute(
        select(
            AiDecision.pipeline,
            AiDecision.effect,
            AiDecision.blocked_reason,
            func.count(),
        )
        .where(AiDecision.state == STANDING, AiDecision.outcome == "same")
        .group_by(AiDecision.pipeline, AiDecision.effect, AiDecision.blocked_reason)
    )
    for pipeline_name, effect, reason, count in effect_rows:
        entry = decisions.setdefault(pipeline_name, _new_decisions_entry())
        bucket = effect if effect in entry["effects"] else "unchecked"
        entry["effects"][bucket] += count
        if effect == BLOCKED:
            label = reason or "unknown"
            entry["blocked"][label] = entry["blocked"].get(label, 0) + count
    checked = await effects_checked_at(session)

    rescore = await _rescore_due_reused(session, current_judge, rescore_max_age)
    audit = await _audit(session, current_judge)
    return {
        "at": now.isoformat(),
        "mode": await ai_mode(session),
        "policy": {"name": ACTIVE, "thresholds": thresholds(ACTIVE)},
        "judges": {
            f"{p}.{s}": (
                {
                    "id": jid,
                    "model_version": versions[jid].model_version,
                    "prompt_version": versions[jid].prompt_version,
                }
                if jid is not None
                else None
            )
            for (p, s), jid in current_judge.items()
        },
        "queue": queue,
        # The same jobs by priority and reason, each stage's highest first; jobs done in the
        # last hour per stage; and the workers holding leases, per stage.
        "queue_bands": queue_bands,
        "done_1h": done_1h,
        "leases": leases,
        "throughput": throughput,
        "daily": daily,
        "workers": workers,
        "nights": nights,
        "flags": flags,
        "decisions": decisions,
        # When the last live regroup recorded the effects (one stamp for all).
        "effects_checked_at": checked.isoformat() if checked else None,
        "rescore_due": rescore,
        "audit": audit,
    }


async def _rescore_due_reused(session: AsyncSession, judges: dict, max_age: float) -> dict:
    """`_rescore_due`, or its counts read less than `max_age` seconds ago at the same judges."""
    if max_age <= 0:
        return await _rescore_due(session, judges)
    key = tuple(sorted(judges.items()))
    read = _RESCORE_MEMO.get(key)
    if read is not None and time.monotonic() - read[0] < max_age:
        return dict(read[1])
    counts = await _rescore_due(session, judges)
    _RESCORE_MEMO.clear()
    _RESCORE_MEMO[key] = (time.monotonic(), dict(counts))
    return counts


async def _rescore_due(session: AsyncSession, judges: dict) -> dict:
    """Standing decisions whose text (by `ai_listing_state`) or a stage's
    judge changed, and what is being done about them (P6: no timeout)."""
    sa, sb = aliased(AiListingState), aliased(AiListingState)
    la, lb = aliased(Listing), aliased(Listing)
    changed = or_(
        AiDecision.content_sha256_a.is_distinct_from(sa.content_sha256),
        AiDecision.content_sha256_b.is_distinct_from(sb.content_sha256),
    )
    # The hashes are read only where D30 may keep the decision (its text changed, and it is
    # not a "same"); elsewhere they are never looked at, and are most of the rows' bytes.
    checkable = and_(changed, AiDecision.outcome != SAME_OUTCOME)

    def only_checkable(column):
        return case((checkable, column), else_=None)

    rows = (
        await session.execute(
            select(
                AiDecision.pipeline,
                AiDecision.listing_a,
                AiDecision.listing_b,
                AiDecision.scores,
                changed,
                AiDecision.outcome,
                only_checkable(AiDecision.content_sha256_a),
                only_checkable(sa.content_sha256),
                only_checkable(AiDecision.content_sha256_b),
                only_checkable(sb.content_sha256),
            )
            .join(sa, sa.listing_id == AiDecision.listing_a)
            .join(sb, sb.listing_id == AiDecision.listing_b)
            .join(la, and_(la.id == AiDecision.listing_a, la.status == ListingStatus.ACTIVE))
            .join(lb, and_(lb.id == AiDecision.listing_b, lb.status == ListingStatus.ACTIVE))
            .where(AiDecision.state == STANDING)
        )
    ).all()
    # D30: a "not same" whose text changes only added information is not due for its text.
    # `kept_by_rule` reads the maps of the sides whose hash moved, so only those are loaded.
    maps = await content_fields.load(
        session,
        (
            h
            for row in rows
            if row[4] and row[5] != SAME_OUTCOME
            for decided, now in ((row[6], row[7]), (row[8], row[9]))
            if decided != now
            for h in (decided, now)
        ),
    )
    due = []
    kept = 0
    for pipeline_name, a, b, scores, changed, outcome, da, na, db, nb in rows:
        judged = any(
            judges.get((pipeline_name, name)) != (entry or {}).get("model_version_id")
            for name, entry in (scores or {}).items()
        )
        if (
            changed
            and outcome != SAME_OUTCOME
            and content_fields.kept_by_rule(
                ((da and bytes(da), na and bytes(na)), (db and bytes(db), nb and bytes(nb))), maps
            )
        ):
            changed = False
            kept += 1
        if changed or judged:
            due.append((pipeline_name, a, b))
    if not due:
        return {
            "due": 0,
            "open_job": 0,
            "dead_job": 0,
            "no_job": 0,
            "kept_by_rule": kept,
            "by_pipeline": {},
        }
    # Each due pair's open or dead job, looked up by pair (`ix_ai_job_pair`), not every open
    # job read: the queue holds hundreds of thousands, nearly all of pairs not due here.
    pipelines, firsts, seconds = (list(column) for column in zip(*due, strict=True))
    found = await session.execute(
        text(
            """
        SELECT due.pipeline AS pipeline,
               count(*) FILTER (WHERE j.open) AS open_job,
               count(*) FILTER (WHERE j.dead AND NOT j.open) AS dead_job
          FROM unnest(CAST(:pipelines AS text[]), CAST(:firsts AS uuid[]),
                      CAST(:seconds AS uuid[])) AS due(pipeline, a, b)
         CROSS JOIN LATERAL (
               SELECT coalesce(bool_or(status IN ('queued', 'leased')), false) AS open,
                      coalesce(bool_or(status = 'dead'), false) AS dead
                 FROM ai_jobs
                WHERE listing_a = due.a AND listing_b = due.b
                  AND pipeline = due.pipeline
                  AND status IN ('queued', 'leased', 'dead')
               ) AS j
         GROUP BY due.pipeline
        """
        ),
        {"pipelines": pipelines, "firsts": firsts, "seconds": seconds},
    )
    # The same counts per pipeline (`by_pipeline`), and their sums, as they always were.
    by_pipeline: dict[str, dict] = {}
    for name in pipelines:
        entry = by_pipeline.setdefault(name, {"due": 0, "open_job": 0, "dead_job": 0, "no_job": 0})
        entry["due"] += 1
    for name, open_job, dead_job in found:
        entry = by_pipeline[name]
        entry["open_job"], entry["dead_job"] = open_job, dead_job
    for entry in by_pipeline.values():
        entry["no_job"] = entry["due"] - entry["open_job"] - entry["dead_job"]
    return {
        "due": len(due),
        "open_job": sum(e["open_job"] for e in by_pipeline.values()),
        "dead_job": sum(e["dead_job"] for e in by_pipeline.values()),
        "no_job": sum(e["no_job"] for e in by_pipeline.values()),
        "kept_by_rule": kept,
        "by_pipeline": dict(sorted(by_pipeline.items())),
    }


async def _audit(session: AsyncSession, judges: dict) -> dict:
    """Pairs a recording pipeline (the audit: `decides=False`) scored in both
    orders, at the judge each job was queued at, one per pair and judge model
    (its latest job), and how many fell below each of that model's P12 counts.
    Kev's audit scores stay as they were when H2O replaced it (D25): the audit
    re-scores nothing, so both models appear while Kev's last pairs stand. `by_pipeline` is
    the same per recording pipeline (one per department served: `audit`,
    `audit:computer-hardware`)."""
    recording = [p.name for p in PIPELINES.values() if not p.decides]
    if not recording:
        return {"scored": 0, "by_model": {}, "by_pipeline": {}}
    rows = (
        await session.execute(
            text(
                """
            SELECT DISTINCT ON (j.listing_a, j.listing_b, v.model) v.model AS model,
                   j.pipeline AS pipeline, j.listing_a AS a, j.listing_b AS b, LEAST(sab.p, sba.p) AS low
              FROM ai_jobs j
              JOIN ai_model_versions v ON v.id = j.model_version_id
              JOIN ai_scores sab ON sab.model_version_id = j.model_version_id
                                AND sab.request_sha256 = decode(j.request_sha256->>'ab', 'hex')
              JOIN ai_scores sba ON sba.model_version_id = j.model_version_id
                                AND sba.request_sha256 = decode(j.request_sha256->>'ba', 'hex')
             WHERE j.pipeline = ANY(:recording) AND j.status = 'done'
             ORDER BY j.listing_a, j.listing_b, v.model, j.done_at DESC NULLS LAST, j.id DESC
            """
            ),
            {"recording": recording},
        )
    ).all()
    by_model: dict[str, dict] = {}
    by_pipeline: dict[str, dict[str, dict]] = {}
    for row in rows:
        for table in (by_model, by_pipeline.setdefault(row.pipeline, {})):
            entry = table.setdefault(
                row.model,
                {"scored": 0, "below": [[limit, 0] for limit in AUDIT_BELOW.get(row.model, ())]},
            )
            entry["scored"] += 1
            for band in entry["below"]:
                band[1] += row.low < band[0]
    # Pairs, not scores: a pair both Kev and H2O audited counts once in the total.
    return {
        "scored": len({(row.a, row.b) for row in rows}),
        "by_model": by_model,
        "by_pipeline": by_pipeline,
    }


def drain(data: dict) -> dict:
    """An estimate of when each queue empties at the last hour's pace, from `collect`'s result.

    A worker leases one model's queued jobs, every department's and stage's of that model
    together, highest priority first (`broker.lease`). So the pace is a model's jobs done in the
    last hour (`done_1h`, summed over its stages), and a priority clears once every job queued
    at it and above it, for that model, is done: `hours[model][priority]`. A stage is empty when
    its lowest queued priority clears (`by_stage[key]["hours"]`; 0 when nothing is queued).
    None where the model did nothing in the last hour. An estimate only: it assumes the pace
    holds and nothing new is queued, and a pass at the first stage queues the next.
    `next[model]` is the priority leased next and its stages.
    """
    model_of = {f"{p.name}.{s.name}": s.model for p in PIPELINES.values() for s in p.stages}
    done = data.get("done_1h") or {}
    bands = data.get("queue_bands") or {}
    rate: dict[str, int] = {}
    for key, n in done.items():
        if key in model_of:
            rate[model_of[key]] = rate.get(model_of[key], 0) + n
    queued: dict[str, dict[int, int]] = {}
    for key, rows in bands.items():
        if key not in model_of:
            continue
        for band in rows:
            if band["queued"]:
                tiers = queued.setdefault(model_of[key], {})
                tiers[band["priority"]] = tiers.get(band["priority"], 0) + band["queued"]
    hours: dict[str, dict[int, float | None]] = {}
    for model, tiers in queued.items():
        ahead = 0
        for priority in sorted(tiers, reverse=True):
            ahead += tiers[priority]
            hours.setdefault(model, {})[priority] = (
                round(ahead / rate[model], 1) if rate.get(model) else None
            )
    by_stage: dict[str, dict] = {}
    for key in sorted({*model_of, *bands}):
        model = model_of.get(key)
        waiting = [b["priority"] for b in bands.get(key, ()) if b["queued"]]
        if not waiting:
            empty_in: float | None = 0.0
        else:
            empty_in = hours.get(model, {}).get(min(waiting)) if model else None
        by_stage[key] = {"model": model, "done_1h": done.get(key, 0), "hours": empty_in}
    nxt = {}
    for model, tiers in queued.items():
        top = max(tiers)
        nxt[model] = {
            "priority": top,
            "stages": sorted(
                key
                for key, rows in bands.items()
                if model_of.get(key) == model
                and any(b["priority"] == top and b["queued"] for b in rows)
            ),
        }
    return {"rate_1h": rate, "hours": hours, "by_stage": by_stage, "next": nxt}


def _age(iso: str | None, now: datetime) -> str:
    """How long before `now` a moment was: "5h", "2d 3h".

    `now` is the status transaction's `now()`, read once at its start; a
    worker that calls the broker while status is still reading stamps
    `last_seen_at` a moment later. Floor division made those few seconds
    "-1h", so a moment after `now` is "0h".
    """
    if not iso:
        return "-"
    seconds = max(0.0, (now - datetime.fromisoformat(iso)).total_seconds())
    hours = int(seconds // 3600)
    return f"{hours // 24}d {hours % 24}h" if hours >= 24 else f"{hours}h"


def _effects(entry: dict, checked_at: str | None, now: datetime) -> str:
    """ " (in effect 4512, blocked 600 (same shop 540, values 60), ...)" after
    the standing "same" count: what the last live regroup found, and how long
    ago it ran (`checked_at`, the regroup-wide stamp), or nothing when no live
    regroup has recorded them."""
    effects = entry.get("effects") or {}
    if not entry.get("same") or not checked_at:
        return ""
    parts = [f"in effect {effects.get(IN_EFFECT, 0)}"]
    blocked = f"blocked {effects.get(BLOCKED, 0)}"
    if entry.get("blocked"):
        reasons = sorted(entry["blocked"].items(), key=lambda kv: (-kv[1], kv[0]))
        blocked += " (" + ", ".join(f"{k} {v}" for k, v in reasons) + ")"
    parts += [
        blocked,
        f"inactive {effects.get(INACTIVE, 0)}",
        f"overridden {effects.get(OVERRIDDEN, 0)}",
    ]
    if effects.get("unchecked"):
        parts.append(f"unchecked {effects['unchecked']}")
    parts.append(f"checked {_age(checked_at, now)} ago")
    return " (" + ", ".join(parts) + ")"


def format_text(data: dict) -> str:
    """The section as `make status` prints it."""
    now = datetime.fromisoformat(data["at"])
    limits = ", ".join(f"{k} >= {v}" for k, v in data["policy"]["thresholds"].items())
    lines = [f"  mode: {data['mode']}   policy {data['policy']['name']}: {limits}"]
    for key, judge in data["judges"].items():
        shown = (
            f"{judge['model_version']} / {judge['prompt_version']}" if judge else "(not yet used)"
        )
        lines.append(f"  judge {key:<12} {shown}")
    if data["queue"]:
        for key, q in sorted(data["queue"].items()):
            lines.append(
                f"  queue {key:<12} {q['queued']} queued ({q['requests']} requests, oldest "
                f"{_age(q['oldest_queued'], now)}), {q['leased']} leased, {q['dead']} dead"
            )
    else:
        lines.append("  queue        empty")
    for model, t in data["throughput"].items():
        med = f"{t['median_seconds']} s/request median" if t["median_seconds"] else "no timing yet"
        nights = data["nights"].get(model)
        backlog = (
            "nothing queued"
            if nights == 0
            else f"about {nights} nights to drain"
            if nights is not None
            else "nights to drain unknown (no timing or no reported window)"
        )
        lines.append(f"  model {model:<12} {t['scores_24h']} scores in 24 h, {med}; {backlog}")
    if data["workers"]:
        for w in data["workers"]:
            state = "REVOKED" if w["revoked"] else f"last seen {_age(w['last_seen_at'], now)} ago"
            where = " ".join(
                str(x)
                for x in (w["device"], w["dtype"], w["threads"] and f"x{w['threads']}", w["window"])
                if x
            )
            lines.append(f"  worker {w['name']:<11} {','.join(w['models'])}  {state}  {where}")
    else:
        lines.append("  workers      none registered (./makhzan ai worker add)")
    flags = data["flags"]
    lines.append(
        "  flags        "
        + (", ".join(f"{k} {v}" for k, v in sorted(flags.items())) if flags else "none open")
    )
    checked = data.get("effects_checked_at")
    for pipeline_name, d in sorted(data["decisions"].items()):
        new = ", ".join(f"{k} {v}" for k, v in sorted(d["new_7d"].items())) or "none"
        lines.append(
            f"  decisions {pipeline_name:<8} standing: same {d['same']}{_effects(d, checked, now)}, "
            f"not same {d['not_same']}; stale {d[STALE]}, revoked {d[REVOKED]}; new in 7 d: {new}"
        )
    r = data["rescore_due"]
    if r["due"]:
        flag = "  <- re-scores due with no open job" if r["no_job"] or r["dead_job"] else ""
        lines.append(
            f"  re-score due {r['due']}: {r['open_job']} queued, {r['dead_job']} dead job, "
            f"{r['no_job']} no job{flag}"
        )
    else:
        lines.append("  re-score due none")
    if r.get("kept_by_rule"):
        lines.append(
            f'  kept by rule {r["kept_by_rule"]} "not same" whose text only gained information'
            " since (D30): not re-scored"
        )
    a = data["audit"]
    if not a["by_model"]:
        lines.append("  audit        0 rules-merged pairs scored")
    for model, entry in sorted(a["by_model"].items()):
        lines.append(
            f"  audit {model:<6} {entry['scored']} rules-merged pairs scored; "
            + ", ".join(f"below {limit}: {count}" for limit, count in entry["below"])
        )
    by_pipeline = a.get("by_pipeline") or {}
    if len(by_pipeline) > 1:
        # More than one department audited: each one's share, so one is never read for another.
        for pipeline_name, models in sorted(by_pipeline.items()):
            for model, entry in sorted(models.items()):
                lines.append(
                    f"    {pipeline_name} {model}: {entry['scored']} scored; "
                    + ", ".join(f"below {limit}: {count}" for limit, count in entry["below"])
                )
    return "\n".join(lines)
