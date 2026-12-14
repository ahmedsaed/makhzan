"""One of the worker's heavy jobs, in a process of its own.

The worker's `rebuild_and_reindex` and `ai_candidates` jobs start this
(`worker.main.run_heavy`) and wait for it, so their minutes of work on every
listing and product never hold the event loop the crawls share. It runs the
job exactly as the worker did (`worker.main.HEAVY_JOBS`), logs to stderr like
the worker, and prints the job's result as the last line of stdout, as JSON:
`{"result": ...}`. It exits non-zero if the job failed.

Run (inside the ingestion container):  python -m worker.heavy_job rebuild|ai_candidates
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys


async def _run(job: str) -> object:
    from makhzan_schemas.db import engine

    from worker.main import run_here

    try:
        return await run_here(job)
    finally:
        # Its connections were opened in this loop: closed before it is.
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    from worker.main import HEAVY_JOBS

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in HEAVY_JOBS:
        print(f"usage: python -m worker.heavy_job {'|'.join(HEAVY_JOBS)}", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    result = asyncio.run(_run(args[0]))
    print(json.dumps({"result": result}, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
