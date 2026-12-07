"""The AI broker: the only thing AI workers talk to (docs/ai/broker-api.md).

A separate service built from the API image, with its own app object and
port (P2), never under the public site's `/api` rewrite, and reached only
over Tailscale (owner, 2026-11-17): run it as `uvicorn app.broker.main:app`. Workers authenticate with
their own bearer token, stored only as its sha256 (P3); `GET /status` takes
the admin token, whose sha256 is `AI_BROKER_ADMIN_TOKEN_SHA256`.

Production never runs a model. The broker renders requests from the current
rows, hands them to authenticated workers over Tailscale, stores their scores and
takes each pair one step on (`makhzan_schemas.ai.broker`, `flow`). Each
request is one transaction.

It also relays the crawl's requests to fetchers on other sites (`/crawl/v1`,
docs/crawler-fetch-broker.md): those fetchers authenticate the same way, with
tokens from `./makhzan fetcher`, and the broker signs each request it leases
with the crawler's key.

Configuration, all from the environment: `DATABASE_URL` (the same database
as the API), `REDIS_URL` (to queue the rebuild after a window, P16, and the
crawl relay's queues), `MAKHZANBOT_SIGNING_KEY` (to sign relayed requests),
`AI_BROKER_ADMIN_TOKEN_SHA256`, `GIT_SHA` (what `/health` reports, baked in
at build), `AI_BROKER_MAX_BODY` (bytes, default 256 KiB).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import FastAPI, Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from makhzan_schemas.ai import broker as core
from makhzan_schemas.ai import candidates  # noqa: F401  (registers the triggers' still_wanted)
from makhzan_schemas.ai.status import collect
from makhzan_schemas import crawl_relay as relay
from makhzan_schemas import fetchers
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.rebuild import REBUILD_FUNCTION, rebuild_job_id
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.body_limit import BodyLimit

log = logging.getLogger(__name__)

PREFIX = "/ai/v1"
MAX_BODY = int(os.getenv("AI_BROKER_MAX_BODY", str(256 * 1024)))
#: The crawl fetch relay's endpoints (docs/crawler-fetch-broker.md).
CRAWL_PREFIX = "/crawl/v1"
#: A result's ceiling: the largest body a fetcher returns, base64, and its headers.
CRAWL_MAX_BODY = relay.MAX_BODY * 4 // 3 + 1024 * 1024
#: The longest a lease may wait for a request before answering "nothing".
CRAWL_LEASE_WAIT_MAX = 30

app = FastAPI(
    title="makhzan AI broker", version="1", docs_url=None, redoc_url=None, openapi_url=None
)
# Results are small; nothing posted here should be large.
app.add_middleware(
    BodyLimit,
    limit=MAX_BODY,
    guards=lambda method, path: method == "POST" and path != f"{CRAWL_PREFIX}/result",
)
# A crawl result carries a shop's page (base64): its own, larger ceiling.
app.add_middleware(
    BodyLimit,
    limit=CRAWL_MAX_BODY,
    guards=lambda method, path: method == "POST" and path == f"{CRAWL_PREFIX}/result",
)


async def queue_rebuild() -> None:
    """Queue `rebuild_and_reindex` for the end of this window, deduplicated by
    the window's job id: the scheme the worker's own `request_rebuild` uses."""
    from arq import create_pool
    from arq.connections import RedisSettings

    job_id, runs_at = rebuild_job_id(datetime.now(timezone.utc))
    pool = await create_pool(
        RedisSettings.from_dsn(os.getenv("REDIS_URL", "redis://localhost:6379"))
    )
    try:
        await pool.enqueue_job(REBUILD_FUNCTION, _job_id=job_id, _defer_until=runs_at)
    finally:
        await pool.aclose()


#: What a session's end calls to queue the rebuild; the tests replace it.
app.state.queue_rebuild = queue_rebuild


# --- bodies -----------------------------------------------------------------------------------


class ModelReport(BaseModel):
    model_version: str
    weights_revision: str


class HelloConfig(BaseModel):
    """The worker's configuration as it reports it. Only `lease_s` is acted
    on; the rest (window, max_jobs, on_empty, ...) is kept for status."""

    model_config = ConfigDict(extra="allow")

    lease_s: StrictInt = Field(core.DEFAULT_LEASE_S, ge=core.LEASE_S_MIN, le=core.LEASE_S_MAX)


class HelloBody(BaseModel):
    worker: str | None = None
    models: dict[str, ModelReport]
    image: str | None = None
    device: str | None = None
    dtype: str | None = None
    threads: int | None = None
    config: HelloConfig = Field(default_factory=HelloConfig)


class LeaseBody(BaseModel):
    session: str
    model: str
    model_version: str
    max_jobs: int = Field(1, ge=1, le=1000)
    #: The worker's id for this request: a retry with the same id gets the
    #: same jobs back instead of a second lease.
    lease_request_id: str | None = Field(None, min_length=1, max_length=64)


class Progress(BaseModel):
    """The job the worker is scoring now: the one an expiry is charged to."""

    model_config = ConfigDict(extra="allow")

    job_id: StrictInt
    order: Literal["ab", "ba"] | None = None


class HeartbeatBody(BaseModel):
    session: str
    lease_ids: list[str] = Field(default_factory=list)
    job_ids: list[int] = Field(default_factory=list)
    rss_bytes: int | None = None
    progress: Progress | None = None


class Score(BaseModel):
    order: Literal["ab", "ba"]
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # strict: a JSON true/false is not a probability (lax mode would store true as 1.0).
    p: float = Field(ge=0.0, le=1.0, strict=True)
    seconds: float | None = Field(None, ge=0)
    extra: dict[str, Any] | None = None


class ResultsBody(BaseModel):
    session: str
    lease_id: str
    job_id: int
    scores: list[Score] = Field(min_length=1, max_length=2)
    device: str | None = Field(None, max_length=16)
    dtype: str | None = Field(None, max_length=16)
    threads: int | None = Field(None, ge=0, le=32767)


class ReleaseBody(BaseModel):
    """No jobs (and no lease) with reason graceful: the session ends."""

    session: str
    lease_id: str | None = None
    job_ids: list[int] = Field(default_factory=list)
    reason: Literal["graceful", "error"] = "graceful"
    error: str | None = None


# --- plumbing ---------------------------------------------------------------------------------


@app.exception_handler(RequestValidationError)
async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422, content={"error": "invalid", "detail": jsonable_encoder(exc.errors())}
    )


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


async def _as_worker(
    authorization: str | None,
    handler: Callable[..., Awaitable[dict]],
    body: dict,
    **kwargs,
) -> JSONResponse:
    """Authenticate, run one core call in one transaction, commit."""
    token = _bearer(authorization)
    if not token or not 16 <= len(token) <= 256:
        # Refused before a database session is opened: nothing to look up.
        return JSONResponse(status_code=401, content={"error": "unauthorized"})
    async with SessionLocal() as session:
        worker = None
        try:
            now = await core.db_now(session)
            worker = await core.authenticate(session, token, now)
            result = await handler(session, worker, body, now, **kwargs)
            await session.commit()
            return JSONResponse(jsonable_encoder(result))
        except core.BrokerError as refusal:
            if refusal.status == 409 and refusal.body.get("error") == "lease_lost":
                # The leases it still holds were extended: keep that.
                await session.commit()
            else:
                await session.rollback()
                if worker is not None:
                    # Every request a known worker makes counts as seen.
                    await core.authenticate(session, token, now)
                    await session.commit()
            return JSONResponse(status_code=refusal.status, content=refusal.body)


# --- endpoints --------------------------------------------------------------------------------


@app.get(f"{PREFIX}/health")
async def health() -> dict:
    return {"ok": True, "broker": os.getenv("GIT_SHA", "unknown")}


@app.post(f"{PREFIX}/hello")
async def hello(body: HelloBody, authorization: str | None = Header(None)) -> JSONResponse:
    return await _as_worker(authorization, core.hello, body.model_dump())


@app.post(f"{PREFIX}/lease")
async def lease(body: LeaseBody, authorization: str | None = Header(None)) -> JSONResponse:
    return await _as_worker(
        authorization, core.lease, body.model_dump(), on_session_end=app.state.queue_rebuild
    )


@app.post(f"{PREFIX}/heartbeat")
async def heartbeat(body: HeartbeatBody, authorization: str | None = Header(None)) -> JSONResponse:
    return await _as_worker(authorization, core.heartbeat, body.model_dump())


@app.post(f"{PREFIX}/results")
async def results(body: ResultsBody, authorization: str | None = Header(None)) -> JSONResponse:
    return await _as_worker(authorization, core.results, body.model_dump())


@app.post(f"{PREFIX}/release")
async def release(body: ReleaseBody, authorization: str | None = Header(None)) -> JSONResponse:
    return await _as_worker(
        authorization, core.release, body.model_dump(), on_session_end=app.state.queue_rebuild
    )


def _admin_ok(authorization: str | None) -> bool:
    expected = os.getenv("AI_BROKER_ADMIN_TOKEN_SHA256", "").strip().lower()
    token = _bearer(authorization)
    if not expected or not token:
        return False
    return hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), expected)


@app.get(f"{PREFIX}/status")
async def status(authorization: str | None = Header(None)) -> JSONResponse:
    if not _admin_ok(authorization):
        return JSONResponse(status_code=401, content={"error": "unauthorized"})
    async with SessionLocal() as session:
        return JSONResponse(jsonable_encoder(await collect(session)))


# --- the crawl fetch relay (docs/crawler-fetch-broker.md) ------------------------------------- #
#
# Fetchers lease a site's crawl requests from Redis, where the ingestion worker
# queued them (`makhzan_schemas.crawl_relay`); request and response bodies never
# touch the database. The broker signs each leased request with the crawler's
# key (`MAKHZANBOT_SIGNING_KEY`), so the signature's minute starts at the send.

_crawl_redis = None


def crawl_redis():
    """The Redis the worker queues relayed requests in (`REDIS_URL`); tests replace it."""
    global _crawl_redis
    if _crawl_redis is None:
        from redis.asyncio import Redis

        _crawl_redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"))
    return _crawl_redis


def crawl_signer():
    """The crawler's signer, or None when the broker holds no key."""
    from makhzan_schemas import botauth

    key = botauth.configured_key()
    return botauth.Signer(key) if key is not None else None


app.state.crawl_redis = crawl_redis
app.state.crawl_signer = crawl_signer


class FetcherHello(BaseModel):
    """What a fetcher reports about itself, for status (`fetchers.HELLO_KEYS`)."""

    model_config = ConfigDict(extra="allow")


class CrawlLeaseBody(BaseModel):
    wait_s: int = Field(25, ge=0, le=CRAWL_LEASE_WAIT_MAX)


class CrawlResultBody(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    kind: Literal[relay.KINDS]  # type: ignore[valid-type]
    status: int | None = Field(None, ge=100, le=999)
    http_version: str | None = Field(None, max_length=16)
    reason: str | None = Field(None, max_length=256)
    headers: list[tuple[str, str]] = Field(default_factory=list, max_length=500)
    body: str | None = None
    error: str | None = Field(None, max_length=1000)
    lease_to_send_ms: float | None = Field(None, ge=0)
    elapsed_ms: float | None = Field(None, ge=0)
    fetcher_sent_at: float | None = None


async def _fetcher(authorization: str | None, hello: dict | None = None):
    """(name, site) of the fetcher the token names, or None; one short transaction."""
    token = _bearer(authorization)
    if not token or not 16 <= len(token) <= 256:
        return None
    async with SessionLocal() as session:
        now = await core.db_now(session)
        fetcher = await fetchers.authenticate(session, token, now)
        if fetcher is None:
            return None
        if hello is not None:
            fetcher.last_hello = {**fetchers.hello_record(hello), "at": now.isoformat()}
        name, site = fetcher.name, fetcher.site
        await session.commit()
    return name, site


def _unauthorized() -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": "unauthorized"})


@app.get(f"{CRAWL_PREFIX}/health")
async def crawl_health() -> dict:
    return {"ok": True, "broker": os.getenv("GIT_SHA", "unknown")}


@app.post(f"{CRAWL_PREFIX}/hello")
async def crawl_hello(body: FetcherHello, authorization: str | None = Header(None)):
    who = await _fetcher(authorization, hello=body.model_dump())
    if who is None:
        return _unauthorized()
    return {
        "name": who[0],
        "site": who[1],
        "lease_wait_s": 25,
        "send_within_s": relay.SEND_WITHIN_SECONDS,
        "fetch_s": relay.FETCH_SECONDS,
        "max_body": relay.MAX_BODY,
    }


@app.post(f"{CRAWL_PREFIX}/lease")
async def crawl_lease(
    body: CrawlLeaseBody, request: Request, authorization: str | None = Header(None)
):
    """The oldest request queued for the fetcher's site, signed now; `request: null` if none."""
    who = await _fetcher(authorization)
    if who is None:
        return _unauthorized()
    name, site = who
    redis = app.state.crawl_redis()
    lease = await relay.lease_next(redis, site, name, body.wait_s, signer=app.state.crawl_signer())
    if lease is None:
        return {"request": None}
    envelope = lease.envelope
    # The poll can last half a minute: a fetcher that went away (or was revoked)
    # meanwhile would never send it, and its worker would count it as sent.
    gone = await request.is_disconnected()
    if gone or await _fetcher(authorization) is None:
        await relay.unlease(redis, site, envelope.id)
        return {"request": None} if gone else _unauthorized()
    return {
        "request": {
            "id": envelope.id,
            "method": envelope.method,
            "url": envelope.url,
            "headers": lease.headers,
            "body": relay.b64(envelope.body),
            "timeout": envelope.timeout,
            "leased_at": lease.leased_at,
        }
    }


@app.post(f"{CRAWL_PREFIX}/result")
async def crawl_result(body: CrawlResultBody, authorization: str | None = Header(None)):
    """A fetcher's answer for a request it holds; 409 for one it does not (or answered)."""
    who = await _fetcher(authorization)
    if who is None:
        return _unauthorized()
    if body.kind == relay.RESPONSE and body.status is None:
        return JSONResponse(status_code=422, content={"error": "invalid", "detail": "no status"})
    try:
        await relay.post_result(
            app.state.crawl_redis(), body.id, who[0], body.model_dump(exclude={"id"})
        )
    except relay.NotLeased:
        return JSONResponse(status_code=409, content={"error": "not_leased", "id": body.id})
    return {"ok": True}
