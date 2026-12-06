"""Crawl fetchers: registering them, and the broker's checks of their tokens.

A fetcher is a machine that sends a site's crawl requests
(`makhzan_schemas.crawl_relay`, docs/crawler-fetch-broker.md). Tokens work as
the AI workers' do (`makhzan_schemas.ai.broker`): 32 random bytes, shown once,
stored only as their sha256, refused at once when revoked.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from makhzan_schemas.ai.broker import new_token, token_sha256
from makhzan_schemas.crawl_relay import check_site
from makhzan_schemas.models import CrawlFetcher

#: What a hello may report, kept for status: anything else is dropped.
HELLO_KEYS = (
    "version",
    "image",
    "python",
    "httpx",
    "httpcore",
    "h11",
    "certifi",
    "openssl",
    "allow_hosts",
)


class Refused(ValueError):
    """A fetcher action that cannot be done as asked; the message says why."""


async def add_fetcher(session: AsyncSession, name: str, site: str) -> str:
    """Register a fetcher for `site` (flushed, not committed); returns its token, shown once."""
    try:
        check_site(site)
    except ValueError as exc:
        raise Refused(str(exc)) from None
    if not name or len(name) > 64:
        raise Refused("A fetcher's name is 1 to 64 characters.")
    if await session.scalar(select(CrawlFetcher.id).where(CrawlFetcher.name == name)):
        raise Refused(f"A fetcher named {name!r} exists; revoke it or pick another name.")
    token = new_token()
    session.add(CrawlFetcher(name=name, site=site, token_sha256=token_sha256(token)))
    await session.flush()
    return token


async def revoke_fetcher(session: AsyncSession, name: str) -> CrawlFetcher:
    """Refuse a fetcher's token from now on (flushed, not committed)."""
    fetcher = await session.scalar(select(CrawlFetcher).where(CrawlFetcher.name == name))
    if fetcher is None:
        raise Refused(f"No fetcher named {name!r}.")
    if fetcher.revoked_at is None:
        fetcher.revoked_at = await session.scalar(select(func.now()))
        await session.flush()
    return fetcher


async def authenticate(session: AsyncSession, token: str | None, now: datetime) -> CrawlFetcher:
    """The fetcher a bearer token belongs to, its `last_seen_at` updated; None if refused."""
    if not token:
        return None
    fetcher = await session.scalar(
        select(CrawlFetcher).where(CrawlFetcher.token_sha256 == token_sha256(token))
    )
    if fetcher is None or fetcher.revoked_at is not None:
        return None
    fetcher.last_seen_at = now
    return fetcher


def hello_record(body: dict) -> dict:
    """What a hello reports, trimmed to `HELLO_KEYS` and short strings."""
    out: dict = {}
    for key in HELLO_KEYS:
        value = body.get(key)
        if isinstance(value, str):
            out[key] = value[:200]
        elif isinstance(value, list):
            out[key] = [str(v)[:200] for v in value[:100]]
    return out
