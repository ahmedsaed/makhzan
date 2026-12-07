"""The broker's crawl relay endpoints (`/crawl/v1`, docs/crawler-fetch-broker.md).

Against a real database (the fetchers' tokens) and a Redis held in memory
(`crawl_relay.MemoryRedis`): request bodies never touch the database. The
worker's side is played by `crawl_relay.enqueue` / `wait_answer`, as
worker/relay.py calls them.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from makhzan_schemas import botauth
from makhzan_schemas import crawl_relay as relay
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.fetchers import Refused, add_fetcher, revoke_fetcher
from makhzan_schemas.models import CrawlFetcher
from sqlalchemy import select

HOST = "https://shop.test"


@pytest_asyncio.fixture
async def relayed(broker):
    from app.broker.main import app

    store = relay.MemoryRedis()
    key = botauth.generate_private_key()
    redis, signer = app.state.crawl_redis, app.state.crawl_signer
    app.state.crawl_redis = lambda: store
    app.state.crawl_signer = lambda: botauth.Signer(key)
    try:
        yield broker, store, key
    finally:
        app.state.crawl_redis, app.state.crawl_signer = redis, signer


async def _fetcher(name: str = "home", site: str = "eg") -> str:
    async with SessionLocal() as session:
        token = await add_fetcher(session, name, site)
        await session.commit()
    return token


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _envelope(**kw) -> relay.Envelope:
    return relay.Envelope(
        site=kw.pop("site", "eg"),
        method="GET",
        url=f"{HOST}/shop?page=2",
        headers=[("Host", "shop.test"), ("User-Agent", "makhzanbot/1.0")],
        **kw,
    )


async def test_hello_records_the_fetchers_versions(relayed):
    http, _, _ = relayed
    token = await _fetcher()
    r = await http.post(
        "/crawl/v1/hello",
        json={"httpx": "0.28.1", "openssl": "OpenSSL 3.5", "allow_hosts": ["shop.test"], "x": 1},
        headers=_auth(token),
    )
    assert r.status_code == 200, r.text
    assert r.json()["site"] == "eg" and r.json()["max_body"] == relay.MAX_BODY
    async with SessionLocal() as session:
        row = await session.scalar(select(CrawlFetcher))
    assert row.last_hello["httpx"] == "0.28.1" and "x" not in row.last_hello
    assert row.last_seen_at is not None


async def test_unknown_and_revoked_tokens_are_refused(relayed):
    http, _, _ = relayed
    assert (await http.post("/crawl/v1/lease", json={"wait_s": 0})).status_code == 401
    token = await _fetcher()
    async with SessionLocal() as session:
        await revoke_fetcher(session, "home")
        await session.commit()
    r = await http.post("/crawl/v1/lease", json={"wait_s": 0}, headers=_auth(token))
    assert r.status_code == 401


async def test_an_ai_workers_token_is_not_a_fetchers(relayed):
    from makhzan_schemas.ai import broker as core
    from makhzan_schemas.models import AiWorker

    http, _, _ = relayed
    token = core.new_token()
    async with SessionLocal() as session:
        session.add(AiWorker(name="w", token_sha256=core.token_sha256(token), models=["h2o"]))
        await session.commit()
    r = await http.post("/crawl/v1/lease", json={"wait_s": 0}, headers=_auth(token))
    assert r.status_code == 401


async def test_lease_signs_hands_out_and_the_result_reaches_the_worker(relayed):
    http, store, key = relayed
    token = await _fetcher()
    signer = botauth.Signer(key)
    envelope = _envelope(sign=True, keyid=signer.keyid, signature_agent='"https://makhzan.example"')
    envelope.lease_by = 10**10
    await relay.enqueue(store, envelope)

    r = await http.post("/crawl/v1/lease", json={"wait_s": 1}, headers=_auth(token))
    lease = r.json()["request"]
    assert lease["id"] == envelope.id and lease["url"] == envelope.url
    names = [k for k, _ in lease["headers"]]
    assert names == ["Host", "User-Agent", "Signature-Agent", "Signature-Input", "Signature"]
    assert signer.keyid in dict(lease["headers"])["Signature-Input"]

    answer = {
        "id": envelope.id,
        "kind": "response",
        "status": 200,
        "http_version": "HTTP/1.1",
        "headers": [["Content-Type", "text/html"]],
        "body": relay.b64(b"<html></html>"),
        "lease_to_send_ms": 12.5,
    }
    r = await http.post("/crawl/v1/result", json=answer, headers=_auth(token))
    assert r.status_code == 200, r.text
    got = await relay.wait_answer(store, envelope.id, 1)
    assert got["status"] == 200 and relay.unb64(got["body"]) == b"<html></html>"
    assert got["sent_at"] == pytest.approx(lease["leased_at"] + 0.0125)
    # Answered once: a second post is refused.
    r = await http.post("/crawl/v1/result", json=answer, headers=_auth(token))
    assert r.status_code == 409


async def test_a_fetcher_leases_only_its_own_sites_requests(relayed):
    http, store, _ = relayed
    other = await _fetcher("elsewhere", site="ae")
    await relay.enqueue(store, _envelope(lease_by=10**10))
    r = await http.post("/crawl/v1/lease", json={"wait_s": 1}, headers=_auth(other))
    assert r.json() == {"request": None}
    assert await store.llen(relay.queue_key("eg")) == 1


async def test_another_fetchers_answer_is_refused(relayed):
    http, store, _ = relayed
    home, intruder = await _fetcher(), await _fetcher("intruder")
    envelope = _envelope(lease_by=10**10)
    await relay.enqueue(store, envelope)
    await http.post("/crawl/v1/lease", json={"wait_s": 1}, headers=_auth(home))
    r = await http.post(
        "/crawl/v1/result",
        json={"id": envelope.id, "kind": "response", "status": 200},
        headers=_auth(intruder),
    )
    assert r.status_code == 409


async def test_a_signed_request_with_a_different_key_is_answered_unsent(relayed):
    http, store, _ = relayed
    token = await _fetcher()
    envelope = _envelope(sign=True, keyid="not-our-key", signature_agent='"https://m.example"')
    envelope.lease_by = 10**10
    await relay.enqueue(store, envelope)
    r = await http.post("/crawl/v1/lease", json={"wait_s": 1}, headers=_auth(token))
    assert r.json() == {"request": None}
    got = await relay.wait_answer(store, envelope.id, 1)
    assert got["kind"] == relay.SIGN_FAILED


async def test_a_large_page_is_accepted_beyond_the_ai_bodies_limit(relayed):
    from app.broker.main import MAX_BODY

    http, store, _ = relayed
    token = await _fetcher()
    envelope = _envelope(lease_by=10**10)
    await relay.enqueue(store, envelope)
    await http.post("/crawl/v1/lease", json={"wait_s": 1}, headers=_auth(token))
    page = b"x" * (MAX_BODY * 2)
    r = await http.post(
        "/crawl/v1/result",
        json={"id": envelope.id, "kind": "response", "status": 200, "body": relay.b64(page)},
        headers=_auth(token),
    )
    assert r.status_code == 200, r.text


async def test_registering_validates_the_site(relayed):
    async with SessionLocal() as session:
        with pytest.raises(Refused):
            await add_fetcher(session, "x", "EG")
        await add_fetcher(session, "x", "eg")
        with pytest.raises(Refused):
            await add_fetcher(session, "x", "eg")
