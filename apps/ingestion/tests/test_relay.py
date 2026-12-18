"""Requests relayed through a site's fetcher (worker/relay.py, makhzan_schemas.crawl_relay).

End to end in one process: the worker's client queues the request in a Redis
held in memory, the broker's lease (`crawl_relay.lease_next`) hands it to the
fetcher's own `send` (apps/fetcher), whose shop is an httpx MockTransport, and
`post_result` returns the answer. Nothing leaves the machine.

What matters: an adapter cannot tell a relayed response from a direct one; the
broker signs at lease time, as the worker's identity, or the request is not
sent; a request is never sent twice; no fetcher stops the run and never falls
back to sending directly; `stats.pacing` and the gate take the time the
fetcher sent it.
"""

from __future__ import annotations

import asyncio
import base64
import gzip
import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from makhzan_schemas import botauth
from makhzan_schemas import crawl_relay as relay
from makhzan_schemas.models import Source

from worker import egress as egress_mod
from worker import http as http_mod
from worker import relay as relay_mod
from worker import robots as robots_mod
from worker.identity import MAKHZANBOT, identity_for, using_identity
from worker.sources.registry import build_adapter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "fetcher"))
from makhzan_fetcher import fetcher as fetch  # noqa: E402

HOST = "https://shop.test"
SITE = "eg"


class _AllowAll:
    async def allowed(self, url, user_agent):
        return True

    async def crawl_delay(self, url, user_agent):
        return None

    def cached_crawl_delay(self, host, token=None):
        return None


@pytest.fixture(autouse=True)
def redis(monkeypatch):
    monkeypatch.setattr(robots_mod, "ROBOTS", _AllowAll())
    monkeypatch.setattr(http_mod, "_LAST_SENT", {})
    monkeypatch.setattr(http_mod, "_TURN_LOCKS", {})
    monkeypatch.setattr(http_mod, "_HOST_PACE", {})
    monkeypatch.setattr(relay, "LEASE_SECONDS", 2.0)
    monkeypatch.setattr(relay, "ANSWER_SECONDS", 2.0)
    store = relay.MemoryRedis()
    relay_mod.set_redis(store)
    yield store
    relay_mod.set_redis(None)


class Shop:
    """The shop, behind the fetcher: records what reached it."""

    def __init__(self, handler=None) -> None:
        self.seen: list[httpx.Request] = []
        self._handler = handler or (lambda request: _resp(200, b'{"ok": true}'))

    def factory(self, local_address: str) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            self.seen.append(request)
            return self._handler(request)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def _resp(status: int, raw: bytes = b"", headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, headers=headers, stream=httpx.ByteStream(raw))


async def _fetcher(
    store, shop: Shop, *, count: int = 1, signer=None, clock=time.time, send_clock=None
):
    """A fetcher of SITE serving `count` requests through the broker's own functions."""
    served = 0
    while served < count:
        lease = await relay.lease_next(store, SITE, "home", 3, signer=signer, clock=clock)
        if lease is None:
            return served
        handed = {
            "id": lease.envelope.id,
            "method": lease.envelope.method,
            "url": lease.envelope.url,
            "headers": lease.headers,
            "body": relay.b64(lease.envelope.body),
            "timeout": lease.envelope.timeout,
        }
        kw = {"clock": send_clock} if send_clock else {}
        answer = await fetch.send(
            handed,
            received=send_clock() if send_clock else time.monotonic(),
            allow_hosts=("shop.test",),
            client_factory=shop.factory,
            **kw,
        )
        await relay.post_result(store, lease.envelope.id, "home", answer, clock=clock)
        served += 1
    return served


async def _get(url: str = f"{HOST}/products.json"):
    with egress_mod.using_egress(f"site:{SITE}"):
        async with http_mod.make_client() as client:
            return await http_mod.get_json(client, url, retries=0)


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #


def _source(**config) -> Source:
    return Source(
        source_id="shop",
        adapter="fixture",
        supplier={"slug": "shop", "name": "Shop"},
        enabled=True,
        config=config,
    )


def test_a_source_names_a_site_as_its_egress(monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://makhzan.example")
    bot = {"identity": MAKHZANBOT}
    assert build_adapter(_source(egress="site:eg", **bot)).egress == "site:eg"
    for bad in ("site:", "site:EG", "site:e g", "site:eg/1", "eg"):
        with pytest.raises(ValueError, match="egress"):
            build_adapter(_source(egress=bad, **bot))


def test_a_site_egress_is_read_as_makhzanbot_only():
    """Owner, 2026-12-07: a relayed shop stays makhzanbot, signed, never browser headers."""
    with pytest.raises(ValueError, match="needs identity = 'makhzanbot'"):
        build_adapter(_source(egress="site:eg"))


def test_a_site_run_builds_relayed_unsigned_clients():
    with egress_mod.using_egress("site:eg"):
        client = http_mod.make_client()
    assert isinstance(client._transport, relay_mod.RelayTransport)
    assert client._transport.site == "eg"
    assert client.auth is None  # the broker signs


# --------------------------------------------------------------------------- #
# A relayed request is an ordinary response
# --------------------------------------------------------------------------- #


async def test_a_relayed_response_reads_like_a_direct_one(redis):
    payload = {"products": [{"id": 1, "title": "Acme 10k resistor"}]}
    shop = Shop(
        lambda r: _resp(
            200,
            gzip.compress(json.dumps(payload).encode()),
            {"Content-Encoding": "gzip", "Content-Type": "application/json", "ETag": '"x"'},
        )
    )
    served = asyncio.create_task(_fetcher(redis, shop))
    with http_mod.logging_requests() as log:
        data = await _get()
    assert data == payload
    assert await served == 1
    (sent,) = shop.seen
    assert str(sent.url) == f"{HOST}/products.json"
    assert sent.headers["user-agent"] == http_mod.BROWSER_HEADERS["User-Agent"]
    assert "signature" not in sent.headers
    # Counted per host, apart from the published pacing.
    assert log.egress_stats()[HOST] == {"relayed": 1, "relay": {"response": 1}}
    assert log.validator_stats()[HOST]["etag"] == 1
    assert len(log.times[HOST]) == 1


async def test_a_redirect_is_two_relayed_requests_each_at_its_turn(redis):
    def handler(request):
        if request.url.path == "/a":
            return _resp(301, headers={"Location": f"{HOST}/b"})
        return _resp(200, b"[1]", {"Content-Type": "application/json"})

    shop = Shop(handler)
    served = asyncio.create_task(_fetcher(redis, shop, count=2))
    with http_mod.logging_requests() as log:
        assert await _get(f"{HOST}/a") == [1]
    assert await served == 2
    assert [r.url.path for r in shop.seen] == ["/a", "/b"]
    assert len(log.times[HOST]) == 2


async def test_a_relayed_runs_refusals_are_counted_and_end_it(redis):
    """The fetcher's 403s are the shop's answers like any other: two in a row
    from the run's own host stop the run, and nothing more is queued."""
    shop = Shop(lambda r: _resp(403))
    with http_mod.logging_requests(http_mod.RequestLog(own_host=HOST)) as log:
        served = asyncio.create_task(_fetcher(redis, shop))
        with pytest.raises(httpx.HTTPStatusError):
            await _get()
        assert await served == 1
        served = asyncio.create_task(_fetcher(redis, shop))
        with pytest.raises(http_mod.HostRefused) as refused:
            await _get()
        assert await served == 1
        assert refused.value.__cause__.response.status_code == 403
        with pytest.raises(http_mod.HostRefused):
            await _get()  # refused before it is queued
    assert len(shop.seen) == 2
    assert await redis.llen(relay.queue_key(SITE)) == 0
    assert log.egress_stats()[HOST]["relay"] == {"response": 2}


# --------------------------------------------------------------------------- #
# The broker signs, at lease time, as the worker's identity
# --------------------------------------------------------------------------- #


def _key_env(monkeypatch):
    key = botauth.generate_private_key()
    monkeypatch.setenv(botauth.KEY_ENV, botauth.private_key_to_text(key))
    monkeypatch.setenv("SITE_URL", "https://makhzan.example")
    return key


async def test_the_broker_signs_a_relayed_request_and_it_verifies(redis, monkeypatch):
    from test_botauth import verify

    key = _key_env(monkeypatch)
    signer = botauth.Signer(key)
    shop = Shop()
    # The broker's clock, a second after queueing: the signature is made at lease time.
    leased_at = time.time() + 1
    served = asyncio.create_task(_fetcher(redis, shop, signer=signer, clock=lambda: leased_at))
    with using_identity(identity_for(MAKHZANBOT)):
        await _get()
    await served
    (sent,) = shop.seen
    assert sent.headers["signature-agent"] == '"https://makhzan.example"'
    params = verify(sent, botauth.public_jwk(key)["x"])
    assert params["keyid"] == signer.keyid
    assert int(params["created"]) == int(leased_at)
    assert params["components"] == ["@authority", "signature-agent"]


async def test_a_broker_with_another_key_sends_nothing_and_stops_the_run(redis, monkeypatch):
    _key_env(monkeypatch)
    other = botauth.Signer(botauth.generate_private_key())
    shop = Shop()
    served = asyncio.create_task(_fetcher(redis, shop, signer=other))
    with http_mod.logging_requests() as log, using_identity(identity_for(MAKHZANBOT)):
        with pytest.raises(relay_mod.FetcherUnavailable, match="sign_failed"):
            await _get()
    served.cancel()
    assert not shop.seen
    assert log.times[HOST] == []  # never sent: out of the published pacing


async def test_a_broker_without_a_key_never_sends_a_signed_identitys_request_unsigned(
    redis, monkeypatch
):
    _key_env(monkeypatch)
    shop = Shop()
    served = asyncio.create_task(_fetcher(redis, shop, signer=None))
    with using_identity(identity_for(MAKHZANBOT)):
        with pytest.raises(relay_mod.FetcherUnavailable, match="no signing key"):
            await _get()
    served.cancel()
    assert not shop.seen


# --------------------------------------------------------------------------- #
# No fetcher, no request; never twice
# --------------------------------------------------------------------------- #


async def test_no_fetcher_stops_the_run_and_withdraws_the_request(redis):
    from worker.pipeline import _halt_reason, _refused_by_own_host

    with http_mod.logging_requests() as log:
        with pytest.raises(relay_mod.FetcherUnavailable) as raised:
            await _get()
    assert raised.value.host == HOST and raised.value.site == SITE
    # Withdrawn, so no fetcher can send it later.
    assert await redis.llen(relay.queue_key(SITE)) == 0
    assert not [k for k in redis.values if k.startswith(f"{relay.PREFIX}:req:")]
    assert log.times[HOST] == []
    assert log.egress_stats()[HOST]["relay"] == {"unleased": 1}

    # The pipeline stops the run as for a host asking us to wait, and says why.
    class Adapter:
        base_url = HOST

    assert _refused_by_own_host(raised.value, Adapter())
    assert _halt_reason(str(raised.value)).startswith("not sent: site eg: no fetcher")


async def test_a_leased_request_never_answered_fails_and_is_not_requeued(redis):
    leased = []

    async def take_and_vanish():
        lease = await relay.lease_next(redis, SITE, "home", 3)
        leased.append(lease)

    task = asyncio.create_task(take_and_vanish())
    with http_mod.logging_requests() as log:
        with pytest.raises(relay_mod.RelayLost):
            await _get()
    await task
    assert leased and await redis.llen(relay.queue_key(SITE)) == 0
    # It may have reached the shop: it stays in the request log.
    assert len(log.times[HOST]) == 1
    assert log.egress_stats()[HOST]["relay"] == {"lost": 1}


async def test_an_answer_is_taken_once_and_only_from_the_fetcher_holding_the_lease(redis):
    envelope = relay.Envelope(site=SITE, method="GET", url=f"{HOST}/", headers=[])
    await relay.enqueue(redis, envelope)
    lease = await relay.lease_next(redis, SITE, "home", 1)
    assert lease.envelope.id == envelope.id
    with pytest.raises(relay.NotLeased):
        await relay.post_result(redis, envelope.id, "intruder", {"kind": "response"})
    await relay.post_result(redis, envelope.id, "home", {"kind": "response", "status": 200})
    with pytest.raises(relay.NotLeased):
        await relay.post_result(redis, envelope.id, "home", {"kind": "response", "status": 200})
    # And nothing is left to lease again.
    assert await relay.lease_next(redis, SITE, "home", 0) is None


async def test_a_request_leased_after_its_deadline_is_answered_expired_unsent(redis):
    envelope = relay.Envelope(
        site=SITE, method="GET", url=f"{HOST}/", headers=[], lease_by=time.time() - 1
    )
    await relay.enqueue(redis, envelope)
    assert await relay.lease_next(redis, SITE, "home", 1) is None
    answer = await relay.wait_answer(redis, envelope.id, 1)
    assert answer["kind"] == relay.EXPIRED


async def test_a_host_the_fetcher_does_not_allow_stops_the_run_unsent(redis):
    shop = Shop()

    async def refuse():
        lease = await relay.lease_next(redis, SITE, "home", 3)
        handed = {"url": lease.envelope.url, "method": "GET", "headers": lease.headers}
        answer = await fetch.send(handed, received=time.monotonic(), allow_hosts=("other.test",))
        await relay.post_result(redis, lease.envelope.id, "home", answer)

    task = asyncio.create_task(refuse())
    with pytest.raises(relay_mod.FetcherUnavailable, match="refused"):
        await _get()
    await task
    assert not shop.seen


@pytest.mark.parametrize(
    "error,raised",
    [
        (httpx.ConnectError("refused"), httpx.ConnectError),
        (httpx.ReadTimeout("slow"), httpx.ReadTimeout),
    ],
)
async def test_a_fetchers_error_is_the_same_httpx_error(redis, error, raised):
    def fail(request):
        raise error

    served = asyncio.create_task(_fetcher(redis, Shop(fail)))
    with pytest.raises(raised):
        await _get()
    await served


# --------------------------------------------------------------------------- #
# Pacing: the time the fetcher sent it
# --------------------------------------------------------------------------- #


async def test_pacing_and_the_gate_take_the_time_the_fetcher_sent_it(redis, monkeypatch):
    """Queued at 1000.0 (wall) = 50.0 (gate); leased at 1001.0, sent 0.5 s later: 51.5."""
    clock = [50.0]
    monkeypatch.setattr(http_mod, "_now", lambda: clock[0])
    monkeypatch.setattr(relay_mod, "_wall", lambda: 1000.0)

    shop = Shop()

    async def serve():
        lease = await relay.lease_next(redis, SITE, "home", 3, clock=lambda: 1001.0)
        handed = {
            "url": lease.envelope.url,
            "method": "GET",
            "headers": lease.headers,
            "timeout": 30.0,
        }
        ticks = iter([0.5, 0.5, 0.7])  # the expiry check, the send, the end
        answer = await fetch.send(
            handed,
            received=0.0,
            allow_hosts=("shop.test",),
            client_factory=shop.factory,
            clock=lambda: next(ticks),
        )
        clock[0] = 60.0  # the answer comes back later
        await relay.post_result(redis, lease.envelope.id, "home", answer, clock=lambda: 1004.0)

    task = asyncio.create_task(serve())
    with http_mod.logging_requests() as log:
        await _get()
    await task
    assert log.times[HOST] == [51.5]
    assert http_mod._LAST_SENT[HOST] == 51.5


def test_the_relay_answer_stores_the_send_on_the_brokers_clock():
    store = relay.MemoryRedis()

    async def go():
        envelope = relay.Envelope(site=SITE, method="GET", url=f"{HOST}/", headers=[])
        await relay.enqueue(store, envelope)
        await relay.lease_next(store, SITE, "home", 1, clock=lambda: 2000.0)
        answer = {"kind": "response", "status": 200, "lease_to_send_ms": 250.0}
        stored = await relay.post_result(store, envelope.id, "home", answer, clock=lambda: 2001.0)
        return stored

    stored = asyncio.run(go())
    assert stored["sent_at"] == 2000.25 and stored["received_at"] == 2001.0


def test_the_envelope_round_trips():
    envelope = relay.Envelope(
        site=SITE,
        method="POST",
        url=f"{HOST}/api?x=1",
        headers=[("Host", "shop.test"), ("Content-Type", "application/json")],
        body=b'{"a": 1}',
        sign=True,
        keyid="k",
        signature_agent='"https://makhzan.example"',
        lease_by=5.0,
    )
    back = relay.Envelope.from_json(envelope.to_json())
    assert back == envelope
    assert base64.b64decode(json.loads(envelope.to_json())["body"]) == b'{"a": 1}'


# --------------------------------------------------------------------------- #
# Review of #114: outages, cancellations and malformed leases
# --------------------------------------------------------------------------- #


def test_a_refused_redirect_hop_to_another_host_stops_the_run_too():
    from worker.pipeline import _refused_by_own_host

    class Adapter:
        base_url = HOST

    hop = relay_mod.FetcherUnavailable("https://www.shop.test", SITE, "refused: not allowed")
    assert _refused_by_own_host(hop, Adapter())


async def test_a_cancelled_run_takes_its_queued_request_back(redis):
    with http_mod.logging_requests() as log:
        task = asyncio.create_task(_get())
        while not await redis.llen(relay.queue_key(SITE)):
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert await redis.llen(relay.queue_key(SITE)) == 0
    assert log.times[HOST] == []  # never sent, never logged
    assert await relay.lease_next(redis, SITE, "home", 0) is None


async def test_an_unleased_request_goes_back_to_the_head_of_the_queue(redis):
    first = relay.Envelope(site=SITE, method="GET", url=f"{HOST}/1", headers=[])
    second = relay.Envelope(site=SITE, method="GET", url=f"{HOST}/2", headers=[])
    await relay.enqueue(redis, first)
    await relay.enqueue(redis, second)
    lease = await relay.lease_next(redis, SITE, "home", 1)
    await relay.unlease(redis, SITE, lease.envelope.id)
    again = await relay.lease_next(redis, SITE, "home", 1)
    assert again.envelope.id == first.id


async def test_a_fetcher_outage_at_cycle_end_archives_nothing_and_counts_no_attempt():
    import uuid
    from types import SimpleNamespace

    from worker.pipeline import Confirmer

    stop = str(relay_mod.FetcherUnavailable(HOST, SITE, "no fetcher took the request"))

    class Adapter:
        max_pages_per_run = None
        base_url = HOST
        polite_delay = 0

        async def confirm_listed(self, offered, fetcher):
            raise relay_mod.FetcherUnavailable(HOST, SITE, "no fetcher took the request")

    rows = [SimpleNamespace(id=uuid.uuid4())]
    for may_send in (lambda: stop, lambda: None):
        confirmer = Confirmer(
            None,
            None,
            Adapter(),
            uuid.uuid4(),
            {},
            errors=[],
            already_sent=lambda: False,
            may_send=may_send,
        )
        # Overdue, past every failed run: a real failure would archive all of it.
        archive, hold = await confirmer(rows, overdue=True, failed_runs=5)
        assert (archive, hold) == ([], True)
        assert confirmer.report["paused"].startswith(relay_mod.RELAY_STOP)
        assert "gave_up" not in confirmer.report and "attempt" not in confirmer.report


# --------------------------------------------------------------------------- #
# The probe, sent from the site as the source's runs are
# --------------------------------------------------------------------------- #


async def test_the_probe_asks_a_relayed_shop_from_its_site_as_makhzanbot_only(redis, monkeypatch):
    """Nothing of a relayed shop's probe leaves this server: robots.txt and the
    page go through the site's fetcher, makhzanbot only, so what it reads is
    what the shop's runs see (owner, 2026-12-07)."""
    from worker import probe as probe_mod

    monkeypatch.setenv("SITE_URL", "https://makhzan.example")
    shop = Shop(lambda r: _resp(200, b"<html></html>"))
    served = asyncio.create_task(_fetcher(redis, shop))

    async def no_wait(seconds):
        return None

    target = probe_mod.Target("shop", f"{HOST}/shop", MAKHZANBOT, egress=f"site:{SITE}")
    rows, _ = await probe_mod.probe([target], sign=False, gate=probe_mod._Gate(0, sleep=no_wait))
    assert await served == 1
    (sent,) = shop.seen
    assert sent.headers["user-agent"].startswith("makhzanbot/")
    cells = rows[0].cells
    assert cells["makhzanbot"].status == 200
    assert cells["browser"].text() == "not sent"
    assert cells["ipv6"].text() == f"via site {SITE}"


async def test_the_relayed_probe_signs_only_the_signed_column(redis, monkeypatch):
    """The broker signs from the run's identity (the context), not the client's:
    the probe sets it per column, or its "signed" cell is an unsigned request."""
    from worker import probe as probe_mod

    key = _key_env(monkeypatch)
    shop = Shop(lambda r: _resp(200, b"<html></html>"))
    served = asyncio.create_task(_fetcher(redis, shop, count=3, signer=botauth.Signer(key)))

    async def no_wait(seconds):
        return None

    target = probe_mod.Target("shop", f"{HOST}/shop", MAKHZANBOT, egress=f"site:{SITE}")
    rows, _ = await probe_mod.probe([target], sign=True, gate=probe_mod._Gate(0, sleep=no_wait))
    await served
    plain, signed = (r for r in shop.seen if r.url.path == "/shop")
    assert "signature" not in plain.headers
    assert "signature" in signed.headers
    assert rows[0].cells["signed"].status == 200


def test_a_probe_target_carries_the_sources_egress(monkeypatch):
    from worker import probe as probe_mod

    monkeypatch.setenv("SITE_URL", "https://makhzan.example")
    adapter = build_adapter(_source(egress="site:eg", identity=MAKHZANBOT))
    target = probe_mod.target_for(adapter, {"shop": f"{HOST}/"})
    assert target.egress == "site:eg" and target.site == "eg"
