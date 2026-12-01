"""Per-field fingerprints of a listing's AI-visible text, and the "only added" rule (D30).

The owner's labelling rule, which the judges' prompt carries: a field a listing does not
state is compatible with anything, never a difference; a stated contradiction is. So when,
since a standing **"not same"** decision, a listing's text has only *gained* information
(every field and spec key it showed then is still shown, with exactly the same value; new
ones may have appeared), nothing that made the pair different can have gone, and under the
rules the answer cannot become "same". The re-score trigger therefore does not queue a
"not same" decision for such a change (owner, 2026-12-01: "B makes total sense"). A
"same" decision is always re-scored: an added fact can contradict it.

The rule reasons about the labelling policy, not about the models: an added field could
in principle move a borderline model score. The owner accepted that.

What counts as a field is what the renderer shows (`prompt.block`), read from the same
`prompt.record` the content hash is taken over (`hashing.listing_hash`): the title, the
Arabic title (part of the content hash), category, brand, part number, the description
(whitespace collapsed, as the block writes it) and each spec key on its own. The pack
size is read from the title, so it moves with it. Values compare byte for byte: no case,
unit or prefix folding ("270000Ω" to "270kΩ" is a change, and is re-scored). A falsy value
is "not stated", as the block shows it; a spec key is present whatever its value, since
the block writes every key. Nothing here changes what a judge is shown or any hash a
score or a request is identified by.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from makhzan_schemas.models import AiContentFields

#: Bumped when what goes into a map changes; maps of another version are not compared.
FIELDS_VERSION = 1

_WS = re.compile(r"\s+")


def _h(value: str) -> str:
    # 16 bytes is plenty to tell two values of one field apart.
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def field_map(rec: Mapping[str, Any], title_ar: str | None) -> dict[str, str]:
    """One listing text's fields, each as a short hash of its value; absent when not stated.

    `rec` is `prompt.record(...)`, `title_ar` the listing's Arabic title: the inputs of
    `hashing.content_hash`, so one content hash always has one map."""
    out: dict[str, str] = {}

    def put(name: str, value: object) -> None:
        if value:
            out[name] = _h(str(value))

    put("title", rec.get("title"))
    put("title_ar", title_ar)
    put("category", rec.get("category"))
    put("brand", rec.get("brand"))
    put("part_number", rec.get("part_number"))
    put("description", _WS.sub(" ", rec.get("description") or "").strip())
    specs = rec.get("specs")
    if isinstance(specs, dict):
        for key, value in specs.items():
            out[f"spec:{key}"] = _h(str(value))
    return out


def only_added(before: Mapping[str, str], after: Mapping[str, str]) -> bool:
    """Every field `before` showed is in `after` with the same value (new ones may appear)."""
    return all(after.get(name) == value for name, value in before.items())


def kept_by_rule(
    sides: Iterable[tuple[bytes | None, bytes | None]], maps: Mapping[bytes, dict]
) -> bool:
    """Whether a standing "not same" decision's text changes all only added information.

    `sides` holds, per listing, (the content hash the decision was about, the current
    one). A side whose hash did not move is fine; one that moved needs both maps known
    and `only_added`. Any unknown map is a change to re-score, as before D30."""
    for decided, now in sides:
        if decided == now:
            continue
        before, after = maps.get(decided), maps.get(now)
        if before is None or after is None or not only_added(before, after):
            return False
    return True


def _upsert(batch: list[dict]):
    stmt = insert(AiContentFields).values(batch)
    return stmt.on_conflict_do_update(
        index_elements=[AiContentFields.content_sha256],
        set_={"fields_version": stmt.excluded.fields_version, "fields": stmt.excluded.fields},
        where=AiContentFields.fields_version != stmt.excluded.fields_version,
    )


def _batches(rows: Iterable[tuple[bytes, dict[str, str]]]) -> list[list[dict]]:
    # In hash order, so two writers take the rows' locks in one order and cannot deadlock
    # on them with each other.
    unique = {h: m for h, m in rows}
    batch = [
        {"content_sha256": h, "fields_version": FIELDS_VERSION, "fields": m}
        for h, m in sorted(unique.items())
    ]
    return [batch[start : start + 2000] for start in range(0, len(batch), 2000)]


async def store(session: AsyncSession, rows: Iterable[tuple[bytes, dict[str, str]]]) -> None:
    """Record maps by content hash in `session`'s transaction (not committed). One already
    stored at this version is left as it is (same input, same map); one of an older version
    is replaced.

    Only for a transaction that writes nothing else and commits at once
    (`candidates.record_current_fields`): an uncommitted map row makes every other writer of
    the same hash wait, so a long transaction holding one, next to rows of another table a
    second writer holds, deadlocks (it did on 2026-12-01: the producers' transaction against
    the broker's). Anywhere else use `store_apart`."""
    for batch in _batches(rows):
        await session.execute(_upsert(batch))


async def store_apart(session: AsyncSession, rows: Iterable[tuple[bytes, dict[str, str]]]) -> int:
    """Record maps that are not stored yet, in their own short transaction on a separate
    connection, committed before this returns; `session`'s transaction takes no lock on
    `ai_content_fields`. Returns how many were written.

    For callers inside a longer transaction (`flow.write_decision`, reached by the broker's
    results and leases and by the producers' offers). Committing early is safe: a map is a
    function of the text its content hash names, so a row is never wrong, only perhaps
    unused (and pruned later) if the caller rolls back. The one race: a prune running at
    the same moment may delete a map just stored before the decision naming it commits;
    that pair is then re-scored, as before D30, never wrongly kept."""
    unique = {h: m for h, m in rows}
    if not unique:
        return 0
    known = await load(session, unique)  # the common case: both texts are mapped already
    missing = [(h, m) for h, m in unique.items() if h not in known]
    if not missing:
        return 0
    bind = session.bind
    engine = bind.engine if isinstance(bind, AsyncConnection) else bind
    if not isinstance(engine, AsyncEngine):
        raise TypeError(f"store_apart needs a session bound to an async engine, not {bind!r}")
    async with engine.begin() as conn:
        for batch in _batches(missing):
            await conn.execute(_upsert(batch))
    return len(missing)


async def load(session: AsyncSession, hashes: Iterable[bytes | None]) -> dict[bytes, dict]:
    """The stored maps of `hashes` (current version only), by content hash."""
    wanted = list({h for h in hashes if h is not None})
    out: dict[bytes, dict] = {}
    for start in range(0, len(wanted), 5000):
        rows = await session.execute(
            select(AiContentFields.content_sha256, AiContentFields.fields).where(
                AiContentFields.content_sha256.in_(wanted[start : start + 5000]),
                AiContentFields.fields_version == FIELDS_VERSION,
            )
        )
        out.update({bytes(h): f for h, f in rows})
    return out
