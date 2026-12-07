"""Load a catalogue already read into the database, sending nothing to the shop:

    python -m worker.replay SOURCE_ID DUMP.jsonl

Each line is one `RawItem` as the source's adapter returned it, plus the
`partition` and `page` it came from (the measuring dumps of the computer
hardware shops, 2026-12-07, read through the crawler's own adapters and client,
makhzanbot, robots.txt obeyed). It exists so a shop whose whole catalogue was
read once to author its crosswalk does not then wait a week of daily slices to
appear (owner, 2026-12-07).

The items go through the pipeline exactly as a `limit=` run's do, built by the
source's own adapter from its `sources` row, so its crosswalk, placeholder
prices and skips apply; only `fetch_page` is replaced by the file and the
pause between pages dropped. So, like every `limit=` run, it is ephemeral:
cursors untouched, nothing archived, no change history, no product pages read,
no cycle counted, nothing confirmed. The next real sweep reads it all again, and
a listing the dump had that the shop has since dropped is archived by the first
complete cycle, as any other.

What it cannot be is fresh: a listing's `last_seen_at` and `last_verified_at`
are the replay's time, not the read's. Replay a dump the day it was read.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections import defaultdict
from pathlib import Path

from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.models import IngestionRun

from worker import pipeline
from worker.sources.base import Page, SourceAdapter
from worker.sources.registry import get, load_adapters

#: High enough never to stop a replay; any `limit` makes the run ephemeral.
REPLAY_LIMIT = 10**9


def load_dump(path: Path, source_id: str) -> dict[str, dict[int, list[RawItem]]]:
    """partition -> page -> items, in the order the partitions were first read.

    A page read twice (a dump resumed after an outage) keeps its first copy of
    each item, so nothing is counted twice.
    """
    pages: dict[str, dict[int, list[RawItem]]] = defaultdict(lambda: defaultdict(list))
    seen: set[tuple[str, int, str | None]] = set()
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            try:
                partition = record.pop("partition")
                page = int(record.pop("page"))
            except KeyError as exc:
                raise ValueError(f"{path}:{n}: no {exc.args[0]!r}") from None
            fields = {k: v for k, v in record.items() if k in RawItem.model_fields}
            item = RawItem(**{**fields, "source": source_id})
            key = (partition, page, item.external_id)
            if key in seen:
                continue
            seen.add(key)
            pages[partition][page].append(item)
    return pages


def replaying(adapter: SourceAdapter, pages: dict[str, dict[int, list[RawItem]]]) -> None:
    """Make `adapter` serve `pages` instead of the shop.

    A partition's pages are served in order with no gap: a page the dump lacks
    (one it never reached) ends the partition there, as a fetch that failed
    would, rather than skipping ahead.
    """

    async def fetch_page(partition: str, page: int) -> Page:
        served = pages.get(partition, {})
        items = served.get(page, [])
        return Page(items, has_more=bool(items) and (page + 1) in served)

    adapter.fetch_page = fetch_page  # type: ignore[method-assign]


async def _no_pause(adapter: SourceAdapter) -> float:
    return 0.0


async def replay_into(
    source_id: str,
    adapter: SourceAdapter,
    pages: dict[str, dict[int, list[RawItem]]],
    *,
    label: str,
) -> IngestionRun:
    """Run the pipeline over `pages` and say on the run that it was a replay.

    `stats.requests.pages` counts the pages the run took in, which here were
    read from a file: `stats.replay` says so. `stats.pacing`, what was sent, is
    empty, so /how-we-crawl counts nothing for it.
    """
    replaying(adapter, pages)
    run = await pipeline._run(source_id, adapter, list(pages), limit=REPLAY_LIMIT)
    async with SessionLocal() as session:
        stored = await session.get(IngestionRun, run.id)
        stored.stats = {**(stored.stats or {}), "replay": {"dump": label, "sent": 0}}
        await session.commit()
    return run


async def main(source_id: str, path: Path) -> None:
    errors = await load_adapters()
    if source_id in errors:
        raise SystemExit(f"{source_id} does not build: {errors[source_id]}")
    try:
        adapter = get(source_id)
    except KeyError:
        raise SystemExit(f"no source {source_id!r} in the sources table") from None
    pages = load_dump(path, source_id)
    # Nothing is sent, so there is nothing to pace; `_pace` would otherwise ask
    # the shop's robots.txt for its Crawl-delay.
    pipeline._pace = _no_pause  # type: ignore[assignment]
    run = await replay_into(source_id, adapter, pages, label=path.name)
    print(
        run.status,
        "partitions",
        len(pages),
        "seen",
        run.items_seen,
        "created",
        run.items_created,
        "updated",
        run.items_updated,
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1], Path(sys.argv[2])))
