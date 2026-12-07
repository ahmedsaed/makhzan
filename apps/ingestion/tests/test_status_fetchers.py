"""FETCHERS in `make status` and the dashboard (worker/status.py `collect_fetchers`).

The fetchers registered, when each was last seen and whether its HTTP stack
matches the worker's; per site, the shops sending from it and how their
relayed requests ended; a site with shops and no live fetcher is flagged.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from makhzan_schemas.ai.broker import token_sha256
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.enums import IngestionStatus, SourceType
from makhzan_schemas.models import CrawlFetcher, IngestionRun, Source
from sqlalchemy import select

from worker import fetchers as fetchers_cli
from worker import status as status_mod


def _source(source_id: str, egress: str | None) -> Source:
    return Source(
        source_id=source_id,
        adapter="fixture",
        supplier={"slug": source_id, "name": source_id},
        config={"egress": egress} if egress else {},
    )


def _run(source: str, hosts: dict, days_ago: float = 1) -> IngestionRun:
    return IngestionRun(
        source=source,
        source_type=SourceType.SCRAPED,
        status=IngestionStatus.SUCCESS,
        started_at=datetime.now(timezone.utc) - timedelta(days=days_ago),
        stats={"egress": {"mode": "site:eg", "site": "eg", "hosts": hosts}},
    )


async def test_fetchers_and_relayed_requests_per_site(capsys):
    now = datetime.now(timezone.utc)
    own = status_mod._own_stack()
    async with SessionLocal() as session:
        session.add_all([_source("geo", "site:eg"), _source("plain", None)])
        session.add(
            CrawlFetcher(
                name="home",
                site="eg",
                token_sha256=token_sha256("a" * 43),
                last_seen_at=now - timedelta(seconds=30),
                last_hello={**own, "httpx": "0.27.0"},
            )
        )
        session.add(
            CrawlFetcher(
                name="old",
                site="eg",
                token_sha256=token_sha256("b" * 43),
                revoked_at=now,
            )
        )
        session.add(
            _run("geo", {"https://geo.test": {"relayed": 10, "relay": {"response": 9, "lost": 1}}})
        )
        session.add(_run("geo", {"https://geo.test": {"relayed": 99}}, days_ago=30))
        await session.commit()
        data = await status_mod.collect_fetchers(session)
        egress = await status_mod.collect_egress(session, None)
        await status_mod.fetchers(session)

    home = next(f for f in data["fetchers"] if f["name"] == "home")
    assert home["live"] and home["differs"] == {"httpx": "0.27.0"}
    site = data["sites"]["eg"]
    assert [s["source"] for s in site["sources"]] == ["geo"]
    assert site["relayed"] == 10 and site["failed"] == 1 and site["by_kind"]["lost"] == 1
    assert site["fetchers"] == ["home"] and not site["down"]
    # A relayed shop is not an EGRESS row.
    assert "geo" not in {r["source"] for r in egress["sources"]}
    out = capsys.readouterr().out
    assert "FETCHERS" in out and "stack differs" in out


async def test_a_site_with_shops_and_no_live_fetcher_is_down():
    async with SessionLocal() as session:
        session.add(_source("geo", "site:eg"))
        session.add(
            CrawlFetcher(
                name="home",
                site="eg",
                token_sha256=token_sha256("c" * 43),
                last_seen_at=datetime.now(timezone.utc) - timedelta(hours=2),
            )
        )
        await session.commit()
        data = await status_mod.collect_fetchers(session)
    assert data["sites"]["eg"]["down"]
    assert not data["fetchers"][0]["live"]


async def test_the_cli_registers_lists_and_revokes(capsys):
    assert await fetchers_cli._add("home", "eg") == 0
    token = capsys.readouterr().out.strip().splitlines()[-1]
    async with SessionLocal() as session:
        row = await session.scalar(select(CrawlFetcher).where(CrawlFetcher.name == "home"))
    assert row.token_sha256 == token_sha256(token) and token.encode() not in row.token_sha256
    assert await fetchers_cli._add("home", "eg") == 1
    assert await fetchers_cli._add("x", "Not A Site") == 1
    assert await fetchers_cli._list() == 0
    assert "site eg" in capsys.readouterr().out
    assert await fetchers_cli._revoke("home") == 0
    assert await fetchers_cli._revoke("nobody") == 1
