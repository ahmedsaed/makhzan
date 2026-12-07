"""Crawl fetchers by hand: register one for a site, list them, revoke one.

    python -m worker.fetchers add NAME --site SITE   # prints the token once
    python -m worker.fetchers list
    python -m worker.fetchers revoke NAME

`./makhzan fetcher ...` runs this in the production worker. A fetcher sends
the requests of every source whose `egress = "site:<SITE>"`
(docs/crawler-fetch-broker.md); its token is stored only as its sha256 and a
revoked one is refused at once. A request it held when revoked is not sent
again: its run fails that request and stops at the next.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from makhzan_schemas.db import SessionLocal
from makhzan_schemas.fetchers import Refused, add_fetcher, revoke_fetcher
from makhzan_schemas.models import CrawlFetcher
from sqlalchemy import select


async def _add(name: str, site: str) -> int:
    async with SessionLocal() as session:
        try:
            token = await add_fetcher(session, name, site)
        except Refused as refused:
            print(str(refused), file=sys.stderr)
            return 1
        await session.commit()
    print(f'Fetcher {name} may send the requests of sources with egress = "site:{site}".')
    print("Its token, shown only now (store it in the fetcher's token file):")
    print(token)
    return 0


async def _list() -> int:
    async with SessionLocal() as session:
        rows = list(await session.scalars(select(CrawlFetcher).order_by(CrawlFetcher.name)))
    if not rows:
        print("No crawl fetchers.")
        return 0
    for f in rows:
        state = f"revoked {f.revoked_at:%Y-%m-%d}" if f.revoked_at else "active"
        seen = f"{f.last_seen_at:%Y-%m-%d %H:%M}" if f.last_seen_at else "never"
        hello = f.last_hello or {}
        versions = ", ".join(f"{k} {hello[k]}" for k in ("httpx", "openssl") if hello.get(k))
        print(f"{f.name:<20} site {f.site:<8} {state:<20} last seen {seen}  {versions}")
    return 0


async def _revoke(name: str) -> int:
    async with SessionLocal() as session:
        try:
            await revoke_fetcher(session, name)
        except Refused as refused:
            print(str(refused), file=sys.stderr)
            return 1
        await session.commit()
    print(f"Revoked {name}: its token is refused from now on.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m worker.fetchers", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="register a fetcher for a site; prints its token")
    add.add_argument("name")
    add.add_argument("--site", required=True, help='the site, as in egress = "site:<SITE>"')
    commands.add_parser("list", help="every fetcher, its site and when it was last seen")
    revoke = commands.add_parser("revoke", help="refuse a fetcher's token from now on")
    revoke.add_argument("name")
    args = parser.parse_args(argv)
    if args.command == "add":
        return asyncio.run(_add(args.name, args.site))
    if args.command == "list":
        return asyncio.run(_list())
    return asyncio.run(_revoke(args.name))


if __name__ == "__main__":
    raise SystemExit(main())
