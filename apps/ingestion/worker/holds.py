"""A shop's `Retry-After`, kept across worker restarts.

`worker.http` holds a host that answered 429/503 with a `Retry-After` in
`_NOT_BEFORE`, which is this process's memory. A deploy recreates the worker,
and the next run then asked the shop again before the wait it asked for was
over: a shop that said "come back in 24 hours" heard from us about 20 seconds
early, because the worker had restarted in between.

So every run writes its hosts' pending holds here when it ends, as the wall
clock time each one ends (`worker_state["host_holds"]`, `{host: until}`), and
every run (and the worker at startup) reads them back into the gate before
sending anything. Held hosts only: a run without one writes nothing.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from makhzan_schemas.models import WorkerState
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from worker import http

#: The `worker_state` key: `{host: ISO time the hold ends}`.
STATE_KEY = "host_holds"

# Merged with what is there, per host the later end winning (another run may
# hold the same host), and every hold already over dropped.
_REMEMBER = text(
    """
    INSERT INTO worker_state (key, value) VALUES (:key, CAST(:value AS jsonb))
    ON CONFLICT (key) DO UPDATE SET updated_at = now(), value = (
        SELECT coalesce(jsonb_object_agg(host, to_jsonb(until)), '{}'::jsonb)
        FROM (
            SELECT host, max((until #>> '{}')::timestamptz) AS until
            FROM (
                SELECT * FROM jsonb_each(worker_state.value)
                UNION ALL
                SELECT * FROM jsonb_each(EXCLUDED.value)
            ) AS every(host, until)
            GROUP BY host
        ) AS merged
        WHERE until > now()
    )
    """
)


async def restore(session: AsyncSession, *, now: datetime | None = None) -> dict[str, float]:
    """Put every stored hold that is not over back on the gate. Returns {host: seconds left}."""
    row = await session.get(WorkerState, STATE_KEY)
    now = now or datetime.now(timezone.utc)
    restored: dict[str, float] = {}
    for host, until in ((row.value if row is not None else None) or {}).items():
        try:
            end = datetime.fromisoformat(str(until))
        except ValueError:
            continue
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        left = (end - now).total_seconds()
        if left > 0:
            http.restore_hold(host, left)
            restored[host] = left
    return restored


async def remember(
    session: AsyncSession, hosts: Iterable[str], *, now: datetime | None = None
) -> dict[str, str]:
    """Store the pending holds of `hosts`, for a later process. Not committed here."""
    now = now or datetime.now(timezone.utc)
    held = {
        host: (now + timedelta(seconds=left)).isoformat()
        for host in set(hosts)
        if (left := http.held_for(host)) > 0
    }
    if held:
        await session.execute(_REMEMBER, {"key": STATE_KEY, "value": json.dumps(held)})
    return held
