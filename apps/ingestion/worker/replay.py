"""Load a catalogue already read into the database, sending nothing to the shop:

    python -m worker.replay SOURCE_ID DUMP.jsonl [--force]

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
are the replay's time, not the read's. Replay a dump the day it was read, and
only into a shop with no listings yet (refused otherwise, `--force` aside).
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections import defaultdict
from pathlib import Path

from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.domains.crosswalks import normalize_category_name
from makhzan_schemas.models import IngestionRun, Listing
from sqlalchemy import func, select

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


class SourceHasListings(Exception):
    """A replay only seeds a shop: onto stored listings it would write the
    dump's prices and stock as current, revive what has been archived since,
    and clear re-checks people asked for, all without reading the shop."""


def replay_order(adapter: SourceAdapter, partitions: list[str]) -> list[str]:
    """The dump's partitions, the crosswalk's preferred ones last, most preferred last.

    A `limit=` run records no categories_seen, so a product filed under two
    mapped categories takes the last one swept (CLAUDE.md); putting `prefer`
    last makes that the one the crosswalk ranks first, as the first real cycle
    would choose.
    """
    rank = {
        normalize_category_name(name): i
        for i, name in enumerate(getattr(adapter, "preferred_categories", ()) or ())
    }
    plain = [p for p in partitions if normalize_category_name(p) not in rank]
    preferred = sorted(
        (p for p in partitions if normalize_category_name(p) in rank),
        key=lambda p: -rank[normalize_category_name(p)],
    )
    return plain + preferred


async def replay_into(
    source_id: str,
    adapter: SourceAdapter,
    pages: dict[str, dict[int, list[RawItem]]],
    *,
    label: str,
    force: bool = False,
) -> IngestionRun:
    """Run the pipeline over `pages` and say on the run that it was a replay.

    Refused for a source that already has listings unless `force`
    (`SourceHasListings`). The shop's per-run ceilings do not apply: they pace
    requests, and none is sent, so the whole dump goes in; nor is anything
    paced, so `_pace` (which would ask robots.txt for a Crawl-delay) is
    replaced for the run.

    `stats.requests.pages` counts the pages the run took in, which here were
    read from a file: `stats.replay` says so. `stats.pacing`, what was sent, is
    empty, so /how-we-crawl counts nothing for it.
    """
    if not force:
        async with SessionLocal() as session:
            stored = await session.scalar(
                select(func.count()).select_from(Listing).where(Listing.source == source_id)
            )
        if stored:
            raise SourceHasListings(f"{source_id} already has {stored} listings")
    replaying(adapter, pages)
    adapter.max_pages_per_run = None
    adapter.max_partitions_per_run = None
    adapter.target_cycle_days = None
    paced = pipeline._pace
    pipeline._pace = _no_pause  # type: ignore[assignment]
    try:
        run = await pipeline._run(
            source_id, adapter, replay_order(adapter, list(pages)), limit=REPLAY_LIMIT
        )
    finally:
        pipeline._pace = paced  # type: ignore[assignment]
    async with SessionLocal() as session:
        stored_run = await session.get(IngestionRun, run.id)
        stored_run.stats = {**(stored_run.stats or {}), "replay": {"dump": label, "sent": 0}}
        await session.commit()
    return run


async def main(source_id: str, path: Path, *, force: bool) -> None:
    errors = await load_adapters()
    if source_id in errors:
        raise SystemExit(f"{source_id} does not build: {errors[source_id]}")
    try:
        adapter = get(source_id)
    except KeyError:
        raise SystemExit(f"no source {source_id!r} in the sources table") from None
    pages = load_dump(path, source_id)
    try:
        run = await replay_into(source_id, adapter, pages, label=path.name, force=force)
    except SourceHasListings as exc:
        raise SystemExit(f"{exc}: a replay only seeds a new shop (--force to override)") from None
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
    args = [a for a in sys.argv[1:] if a != "--force"]
    if len(args) != 2:
        raise SystemExit(__doc__)
    asyncio.run(main(args[0], Path(args[1]), force="--force" in sys.argv[1:]))
