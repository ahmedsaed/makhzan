"""makhzan ingestion worker entrypoint (Arq).

Runs source adapters (scrapers / manual imports / portal syncs), normalizes
their output into Listings, and routes low-confidence items to a review queue.

Scheduling: a daily cron (`refresh_all`) enqueues one `crawl_source` job per
enabled source, each with its own timeout, so prices/stock stay fresh and
vanished products get archived. Every source job, however it ends, asks for a
product rebuild and reindex (`rebuild_and_reindex`), deduplicated so sources
finishing close together share one; the first rebuild of each day then retires
redirects unused for a year. Idempotent upserts mean re-runs update in
place. A cron every 10 minutes (`purge_reports`) erases what the privacy page says is
not kept from visitors' reports. Run the worker:  arq worker.main.WorkerSettings
"""

import asyncio
import contextlib
import json
import logging
import os
import sys
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

from arq import cron
from arq.connections import RedisSettings
from arq.worker import func
from makhzan_schemas import crawl
from makhzan_schemas import rebuild as _rebuild
from makhzan_schemas.ai import candidates as ai_producers
from makhzan_schemas.reports import purge_personal_data
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import IngestionStatus
from makhzan_schemas.grouping import rebuild_products
from makhzan_schemas.models import IngestionRun, Source, WorkerState
from sqlalchemy import func as sql_func
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from worker.admin_jobs import admin_job, close_interrupted_jobs
from worker.indexer import get_client, reindex_all
from worker.pause import paused_reason, paused_sources
from worker import holds
from worker import pipeline as _pipeline
from worker.pipeline import run_partition as _run_partition
from worker.pipeline import run_source as _run_source
from worker.retire_redirects import retire_unused_redirects
from worker.sources.registry import all_enabled, get, load_adapters

log = logging.getLogger(__name__)

#: Hour of day (UTC) for the daily full refresh. Defined beside the API's reading
#: of it, which publishes when the next run starts.
REFRESH_HOUR = crawl.REFRESH_HOUR

#: Off pauses the daily sweep without stopping the worker. Stopping the container
#: would also pause it, but deploy.sh runs `up -d` and would quietly restart it.
#: Progress is durable and archiving is cycle-gated, so a pause loses nothing —
#: the next sweep resumes where the last one stopped. Manual run_source still works.
CRAWL_ENABLED = crawl.crawl_enabled()

#: How many sources to scrape concurrently. Each source hits a different host
#: with an independent rate limit, so concurrency doesn't stack on any one
#: supplier — this caps our total outbound load (and DB connections in use),
#: not per-host politeness (that's SourceAdapter.polite_delay). Keep it below the
#: DB pool ceiling (pool_size + max_overflow), since each run holds one session.
#: It is the worker's `max_jobs`, less the one slot kept for the rebuild.
MAX_CONCURRENT_SOURCES = int(os.getenv("MAX_CONCURRENT_SOURCES", "8"))

#: How long one source's run may take before arq cancels it. arq's own default
#: is 300 s, which once killed the whole daily refresh mid-sweep every day. Per
#: source now, so a host stuck in a long Retry-After or a 429 loop is cut off
#: on its own, without holding the other sources or the rebuild. Pages are
#: durable, so a run cut off loses nothing; the next one resumes from its cursor.
JOB_TIMEOUT = _pipeline.JOB_TIMEOUT

#: Sources finishing within one window of this many seconds share one rebuild,
#: run at the end of that window (`makhzan_schemas.rebuild`, which the AI broker
#: shares).
REBUILD_WINDOW = _rebuild.REBUILD_WINDOW

#: How long the rebuild and reindex may take.
REBUILD_TIMEOUT = int(os.getenv("REBUILD_TIMEOUT_SECONDS", str(3600)))

#: One lock per source, held for the whole of any run of it (daily or by hand):
#: cursors, cycle bookkeeping and the pace gate all assume one run at a time.
#: In-process, which is where every job runs: the deployment has one worker.
_SOURCE_LOCKS: dict[str, asyncio.Lock] = {}

#: `worker_state` key holding the UTC day redirects were last retired, and the counts.
RETIRED_STATE_KEY = "redirects_retired"

#: Held while products are rebuilt, so two rebuilds never interleave.
_REBUILD_LOCK = asyncio.Lock()


async def startup(ctx: dict) -> None:
    # A malformed crawl pool must stop the worker here, not fail every request
    # of every IPv6 source later (worker/egress.py).
    from worker.egress import POOL_ENV, configured_pool

    if pool := configured_pool():
        log.info("%s: %d IPv6 addresses in the crawl pool", POOL_ENV, len(pool))
    await load_adapters()
    async with SessionLocal() as session:
        await close_interrupted_runs(session)
        await close_interrupted_jobs(session)
        # The API reports the crawl flag from here, not from its own
        # environment: `./makhzan crawl off` recreates this container alone.
        await crawl.record_crawl_enabled(session, CRAWL_ENABLED)
        await publish_crawl_addresses(session)
        # The holds shops asked of the previous process (worker/holds.py), so
        # the admin dashboard's probe honours them too, not only the next run.
        await holds.restore(session)


async def worker_startup(ctx: dict) -> None:
    """The worker's `on_startup`: `startup`, then the loop's watch (`watch_event_loop`)."""
    await startup(ctx)
    ctx["loop_watch"] = asyncio.create_task(watch_event_loop())


async def worker_shutdown(ctx: dict) -> None:
    if (watch := ctx.get("loop_watch")) is not None:
        watch.cancel()


async def publish_crawl_addresses(session) -> None:
    """State the addresses /how-we-crawl lists, from the pool file, or that none are.

    At startup and before each daily sweep, so a pool file changed by a
    deploy (which need not recreate this container) reaches the page within a
    day. A file that fails to read keeps what was last stated.
    """
    from worker.egress import configured_pool_config

    try:
        published = configured_pool_config().published()
    except ValueError as exc:
        log.error("crawl addresses not published: %s", exc)
        return
    await crawl.record_crawl_addresses(session, published)


async def close_interrupted_runs(session) -> int:
    """Mark runs a previous worker left RUNNING as failed: it was stopped mid-run.

    A run's row is closed by the run itself, so a worker stopped mid-run (a
    deploy, a pause, a crash) leaves it RUNNING forever, and `make status` then
    reports a sweep as active for days when nothing is running. Called from
    `startup`, which arq finishes before it takes its first job, so nothing of
    this worker's is running yet and every RUNNING row is orphaned — however
    many jobs it then runs at once. That holds while there is one worker
    process; a second one starting would close the first one's live runs. The
    work an orphaned run did is kept: progress is durable per page, and the
    next run resumes from the cursor.
    """
    now = datetime.now(timezone.utc)
    result = await session.execute(
        update(IngestionRun)
        .where(IngestionRun.status == IngestionStatus.RUNNING)
        .values(
            status=IngestionStatus.FAILED,
            finished_at=now,
            error="interrupted: the worker stopped during this run; the next run resumes it",
        )
    )
    await session.commit()
    return result.rowcount or 0


def _summarize(source_id: str, run) -> dict:
    return {
        "source": source_id,
        "status": run.status,
        "seen": run.items_seen,
        "created": run.items_created,
        "updated": run.items_updated,
        "for_review": run.items_for_review,
        "failed": run.items_failed,
        "archived": run.stats.get("archived", 0),
    }


async def _exclusive(source_id: str, label: str, body: Callable[[], Awaitable]) -> dict:
    """Run `body` unless a run of this source is already in progress."""
    lock = _SOURCE_LOCKS.setdefault(source_id, asyncio.Lock())
    if lock.locked():
        return {"source": label, "status": "skipped", "reason": "a run of it is in progress"}
    async with lock:
        return _summarize(label, await body())


def crawl_job_id(source_id: str, day: date) -> str:
    """The daily job's id: arq enqueues one job per id, so one run per source a day."""
    return f"crawl:{source_id}:{day.isoformat()}"


def rebuild_job_id(now: datetime) -> tuple[str, datetime]:
    """The rebuild job for `now`'s window, and when it runs: the window's end."""
    return _rebuild.rebuild_job_id(now, REBUILD_WINDOW)


async def request_rebuild(ctx: dict) -> None:
    """Ask for a product rebuild and reindex at the end of this window.

    Deduplicated by the window's job id: every source finishing in it shares one
    rebuild, and one finishing later gets the next window's. Nothing is lost to
    the dedup — a window's rebuild runs after everything that asked for it.
    """
    job_id, runs_at = rebuild_job_id(datetime.now(timezone.utc))
    try:
        await ctx["redis"].enqueue_job("rebuild_and_reindex", _job_id=job_id, _defer_until=runs_at)
    except Exception:  # noqa: BLE001 — must not mask how the run itself ended
        log.exception("could not queue the rebuild; the next finishing run will")


async def source_enabled(source_id: str) -> bool:
    """Whether `sources` still has this source, enabled, as the job starts.

    The job was queued hours earlier from adapters loaded then. A source retired
    since (`worker.sources.retire`, run in another process, so `_SOURCE_LOCKS`
    cannot see it) must not be crawled back into the database.
    """
    async with SessionLocal() as session:
        enabled = await session.scalar(select(Source.enabled).where(Source.source_id == source_id))
    return bool(enabled)


async def source_paused(source_id: str) -> str | None:
    """Why the daily run of `source_id` must not start, if the crawl or the shop is paused.

    Read as the job starts, like `source_enabled`: the pause (the admin
    dashboard, `./makhzan crawl off`, `./makhzan shop pause`) may have been set
    after the job was queued.
    """
    async with SessionLocal() as session:
        return await paused_reason(session, source_id)


#: When the daily run finds its source busy (a run by hand, the dashboard's
#: "Run now" or "Probe"), it queues itself again this much later, at most
#: `BUSY_RETRIES` times, instead of losing the day: the day's job id is taken.
BUSY_RETRY_AFTER = timedelta(minutes=10)
BUSY_RETRIES = 6


async def crawl_source(ctx: dict, source_id: str, busy_retry: int = 0) -> dict:
    """Arq task: one source's daily run, enqueued by `refresh_all`.

    Its own job, with its own timeout: one slow host no longer holds the others
    or the rebuild. However it ends — done, failed, or cancelled at the timeout
    — it asks for the rebuild, so search catches up with whatever it committed.

    If a run of the source is already going (`_SOURCE_LOCKS`), the job queues
    itself again `BUSY_RETRY_AFTER` later rather than skipping: the day's job
    id is deduplicated, so a skip would cost the shop its day. Re-queued, not
    waited for, so a busy source holds no worker slot and no job timeout while
    the other run finishes. A deferred job asks for no rebuild: it changed
    nothing, and the job it queued will ask when it runs.
    """
    deferred = False
    try:
        if not CRAWL_ENABLED:
            # A job queued before `./makhzan crawl off` and still waiting for a
            # slot must not run after the switch.
            return {"source": source_id, "status": "skipped", "reason": "CRAWL_ENABLED is off"}
        if not await source_enabled(source_id):
            return {"source": source_id, "status": "skipped", "reason": "retired or disabled"}
        if paused := await source_paused(source_id):
            return {"source": source_id, "status": "skipped", "reason": paused}
        lock = _SOURCE_LOCKS.get(source_id)
        if lock is not None and lock.locked():
            if busy_retry >= BUSY_RETRIES:
                return {"source": source_id, "status": "skipped", "reason": "busy all day"}
            today = datetime.now(timezone.utc).date()
            await ctx["redis"].enqueue_job(
                "crawl_source",
                source_id,
                busy_retry + 1,
                _job_id=f"{crawl_job_id(source_id, today)}:busy{busy_retry + 1}",
                _defer_by=BUSY_RETRY_AFTER,
            )
            deferred = True
            return {"source": source_id, "status": "deferred", "reason": "a run of it is going"}
        return await _exclusive(
            source_id, source_id, lambda: _run_source(source_id, get(source_id))
        )
    finally:
        if not deferred:
            await request_rebuild(ctx)


async def run_source(ctx: dict, source_id: str, limit: int | None = None) -> dict:
    """Arq task: run one source adapter end-to-end (enqueue manually)."""
    summary = await _exclusive(
        source_id, source_id, lambda: _run_source(source_id, get(source_id), limit=limit)
    )
    if limit is None:
        await request_rebuild(ctx)
    return summary


async def run_partition(
    ctx: dict, source_id: str, partition: str, limit: int | None = None
) -> dict:
    """Arq task: run ONE partition of a source.

    The finer-grained unit of work. Partitions of a source share a host, so a
    single worker sweeps them sequentially to respect polite_delay; enqueueing
    them separately only pays off across workers with distinct egress IPs.
    """
    return await _exclusive(
        source_id,
        f"{source_id}[{partition}]",
        lambda: _run_partition(source_id, get(source_id), partition, limit=limit),
    )


async def retire_redirects_daily(session, today: date) -> dict | None:
    """Drop redirects unused for a year, unless that was already done `today`.

    Redirects nobody has followed in a year (docs/decisions/0005-url-retirement.md).
    Run after the regroup, under its lock: a regroup can revive a merged-away id
    that this would otherwise be deleting at the same moment. Once a day is
    plenty — the threshold is a year — and the day is kept in `worker_state`, so
    a restart does not repeat it. Returns the counts, or None when skipped.
    """
    state = await session.get(WorkerState, RETIRED_STATE_KEY)
    if state is not None and (state.value or {}).get("day") == today.isoformat():
        return None
    counts = await retire_unused_redirects(session)
    value = {"day": today.isoformat(), **counts}
    await session.execute(
        insert(WorkerState)
        .values(key=RETIRED_STATE_KEY, value=value)
        .on_conflict_do_update(
            index_elements=[WorkerState.key], set_={"value": value, "updated_at": sql_func.now()}
        )
    )
    await session.commit()
    return counts


#: How long the AI producers may take: hashing and top-K over the electronics
#: catalogue, then queueing what they find.
AI_CANDIDATES_TIMEOUT = int(os.getenv("AI_CANDIDATES_TIMEOUT_SECONDS", str(1800)))


async def request_ai_candidates(ctx: dict) -> None:
    """Queue `ai_candidates` after a rebuild, one per rebuild window.

    A job of its own rather than part of the rebuild, which holds
    `_REBUILD_LOCK` under its own timeout; it writes only `ai_*` tables, so it
    takes no lock. Never fails the rebuild.
    """
    redis = ctx.get("redis")
    if redis is None:
        return
    job_id, _ = rebuild_job_id(datetime.now(timezone.utc))
    try:
        await redis.enqueue_job("ai_candidates", _job_id=f"ai-candidates:{job_id}")
    except Exception:  # noqa: BLE001 — the next rebuild will queue it
        log.exception("could not queue the AI candidates job")


#: The ingestion app's directory, where `python -m worker.heavy_job` is run from.
_APP_DIR = Path(__file__).resolve().parent.parent


async def run_in_own_process(argv: Sequence[str]) -> object:
    """Run `argv` (a `worker.heavy_job` command) to its end; what it printed last, as JSON.

    Its log goes where the worker's does (stderr is shared). A non-zero exit
    fails the job like the exception it was. Cancelled (the job's timeout, the
    worker stopping), the process is killed with it: a rebuild it was in the
    middle of rolls back, as a cancelled coroutine's did.
    """
    proc = await asyncio.create_subprocess_exec(*argv, stdout=asyncio.subprocess.PIPE, cwd=_APP_DIR)
    try:
        out, _ = await proc.communicate()
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await asyncio.shield(proc.wait())
        raise
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(argv[1:])} exited with {proc.returncode}; its log says why")
    lines = out.decode(errors="replace").strip().splitlines()
    return json.loads(lines[-1])["result"] if lines else None


async def run_heavy(job: str) -> object:
    """A heavy job (`worker.heavy_job.JOBS`) in a process of its own.

    The rebuild and the AI producers each spend minutes on every listing and
    product: loading them, grouping, building ~100k search documents, waiting
    on Meilisearch through its synchronous client. Run here, in the event loop
    every crawl shares, each froze all of them for minutes at a time, several
    times a sweep. A request in flight then outlived its 30 s timeout without
    the shop being slow (a ConnectTimeout, typically), and failed its page; the
    pacing gaps showed the same minutes-long pauses on every host at once. In
    their own process they no longer hold the loop, and use another core.
    Tests swap this for `run_here`.
    """
    return await run_in_own_process((sys.executable, "-m", "worker.heavy_job", job))


async def run_here(job: str) -> object:
    """A heavy job in this process: what `worker.heavy_job` runs, and the tests."""
    return await HEAVY_JOBS[job]()


async def ai_candidates(ctx: dict) -> list[dict]:
    """Arq task: the AI producers after a rebuild (makhzan_schemas.ai.candidates).

    New or changed electronics listings' candidates into `match`, re-scores of
    standing decisions whose text or judge changed, and the rules-merged audit.
    Runs whatever the AI mode: scoring goes on while it is off (P4). Production
    runs no model; this only queues pairs for the broker's workers. In a process
    of its own (`run_heavy`).
    """
    return await run_heavy("ai_candidates")


async def ai_candidates_here() -> list[dict]:
    # The per-field maps (D30) first, in their own short committed transaction: the
    # producers then hold one transaction for minutes, and map rows written inside it
    # would make the broker's decisions wait on the same keys.
    async with SessionLocal() as session:
        fields_step = await ai_producers.record_current_fields(session)
        await session.commit()
    async with SessionLocal() as session:
        summary = [{"trigger": "content fields", **fields_step}]
        summary += await ai_producers.daily(session)
        await session.commit()
    for line in summary:
        log.info("ai_candidates: %s", line)
    return summary


async def rebuild_and_reindex(ctx: dict) -> str:
    """Arq task: regroup products and rebuild the search index from the database,
    then, once a day, retire redirects nobody uses any more.

    Without it the crawl updates the database but search goes stale. Afterwards
    it queues `ai_candidates`, which reads the groups this rebuild committed.
    The work is done in a process of its own (`run_heavy`); the lock is held
    here, so two rebuilds of this worker still never overlap.
    """
    async with _REBUILD_LOCK:
        result = await run_heavy("rebuild")
        await request_ai_candidates(ctx)
    return result


async def rebuild_here() -> str:
    async with SessionLocal() as session:
        await rebuild_products(session, reidentify=True)
        await reindex_all(session, get_client())
        try:
            retired = await retire_redirects_daily(session, datetime.now(timezone.utc).date())
        except Exception:  # noqa: BLE001 — search is rebuilt; retirement retries tomorrow
            log.exception("retiring unused redirects failed")
            await session.rollback()
            return "rebuilt; retiring redirects failed"
    if retired is None:
        return "rebuilt"
    return (
        f"rebuilt; retired {retired['merged_products']} merged product ids and "
        f"{retired['product_redirects']} older redirects"
    )


#: The jobs `worker.heavy_job` runs, by name.
HEAVY_JOBS: dict[str, Callable[[], Awaitable[object]]] = {
    "rebuild": rebuild_here,
    "ai_candidates": ai_candidates_here,
}


#: A loop held this long is logged: every request in flight then had that much
#: less of its timeout, without the shop being slow.
LOOP_HELD_WARN_S = 5.0


async def watch_event_loop(interval: float = 1.0, warn_after: float = LOOP_HELD_WARN_S) -> None:
    """Log each time the worker's event loop was held, and for how long.

    Every crawl shares the loop, so anything synchronous that runs long in it
    pauses all of them, and the requests in flight then can time out at once
    (`run_heavy`). Asleep for `interval`, it notices how late it woke.
    """
    loop = asyncio.get_running_loop()
    while True:
        started = loop.time()
        await asyncio.sleep(interval)
        held = loop.time() - started - interval
        if held >= warn_after:
            log.warning("event loop held for %.1f s: every crawl paused that long", held)


async def refresh_all(ctx: dict) -> list[dict]:
    """Cron task: enqueue one `crawl_source` job per enabled source.

    It returns as soon as they are queued. Each job runs on its own, bounded by
    the worker's `max_jobs`, with its own timeout, and a failure in one is
    recorded on its own run; the rest carry on. The job id names the source and
    the day, so a source is never queued twice for one day, and `_exclusive`
    keeps a run started by hand from overlapping it.

    Two pauses a person sets in the database are honoured on top of
    `CRAWL_ENABLED` (`worker.pause`): the crawl-wide one queues nothing, and a
    paused shop is left out, as if disabled, without touching sources.toml.
    """
    # Before anything that can skip the sweep: a list taken down in the pool
    # file must come down even while the crawl is off or paused.
    async with SessionLocal() as session:
        await publish_crawl_addresses(session)
    if not CRAWL_ENABLED:
        return [{"status": "skipped", "reason": "CRAWL_ENABLED is off"}]
    async with SessionLocal() as session:
        pause = await crawl.crawl_pause(session)
        paused = await paused_sources(session)
    if pause is not None:
        return [{"status": "skipped", "reason": f"crawl paused by {pause.get('by') or '?'}"}]

    await load_adapters()
    today = datetime.now(timezone.utc).date()
    queued = []
    for adapter in all_enabled():
        if adapter.source_id in paused:
            queued.append({"source": adapter.source_id, "status": "skipped", "reason": "paused"})
            continue
        job = await ctx["redis"].enqueue_job(
            "crawl_source", adapter.source_id, _job_id=crawl_job_id(adapter.source_id, today)
        )
        queued.append(
            {"source": adapter.source_id, "status": "queued" if job else "already queued"}
        )
    return queued


async def purge_reports(ctx: dict) -> dict:
    """Cron task, every 10 minutes: erase reporters' data past its time
    (makhzan_schemas.reports).

    An email 90 days after its report was sent, an address's hash 24 hours
    after it: what /privacy promises. Every 10 minutes, so an address's hash
    never outlives its 24 hours by more than that. Two small updates: the
    hash one uses the (ip_hash, created_at) index; the email one scans the
    table, which is fine at the number of reports a person can review, so it
    has no index of its own. Not behind CRAWL_ENABLED: a paused crawl must not
    pause a privacy promise.
    """
    async with SessionLocal() as session:
        counts = await purge_personal_data(session)
    if counts["emails"] or counts["ip_hashes"]:
        log.info("reports: erased %(emails)d emails and %(ip_hashes)d address hashes", counts)
    return counts


#: When `purge_reports` runs: every 10 minutes, off the hour.
PURGE_MINUTES = {7, 17, 27, 37, 47, 57}


class WorkerSettings:
    functions = [
        # Not retried: a run cut off (a deploy, the timeout) resumes from its
        # cursor at the next daily run, rather than at once at an unplanned hour.
        func(crawl_source, timeout=JOB_TIMEOUT, max_tries=1),
        func(rebuild_and_reindex, timeout=REBUILD_TIMEOUT, max_tries=1),
        func(ai_candidates, timeout=AI_CANDIDATES_TIMEOUT, max_tries=1),
        # The admin dashboard's jobs (worker/admin_jobs.py): a `limit=` run,
        # the probe, a regroup dry run. Never retried: a person asked once.
        func(admin_job, timeout=JOB_TIMEOUT, max_tries=1),
        run_source,
        run_partition,
    ]
    cron_jobs = [
        cron(refresh_all, hour=REFRESH_HOUR, minute=0, timeout=timedelta(minutes=5)),
        # Every 10 minutes, off the hour so it never queues behind the daily refresh.
        cron(
            purge_reports,
            minute=PURGE_MINUTES,
            timeout=timedelta(minutes=5),
            run_at_startup=True,
        ),
    ]
    # Also for run_source / run_partition jobs enqueued by hand.
    job_timeout = JOB_TIMEOUT
    # Up to MAX_CONCURRENT_SOURCES sources at once, plus one slot so a rebuild
    # can run while they do. arq does not reserve the slot: with more enabled
    # sources than that, the extra ones and the rebuild queue for a free slot.
    max_jobs = MAX_CONCURRENT_SOURCES + 1
    on_startup = worker_startup
    on_shutdown = worker_shutdown
    redis_settings = RedisSettings.from_dsn(os.getenv("REDIS_URL", "redis://localhost:6379"))
