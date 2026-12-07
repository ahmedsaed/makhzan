"""The crawl fetcher: it sends exactly what it was handed, only to allowed hosts, once.

Run with the ingestion virtualenv (`make test-fetcher`): the fetcher's own
dependencies are a subset of it, pinned to the same versions (test_pins.py).
No request leaves the machine: the shop is an httpx MockTransport.
"""

from __future__ import annotations

import asyncio
import base64
import gzip
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from makhzan_fetcher import fetcher as f  # noqa: E402

ALLOW = ("shop.example.test", "*.cdn.example.test")


def _lease(**kw) -> dict:
    lease = {
        "id": "a" * 32,
        "method": "GET",
        "url": "https://shop.example.test/shop?page=2",
        "headers": [
            ["Host", "shop.example.test"],
            ["Accept", "*/*"],
            ["Accept-Encoding", "gzip, deflate"],
            ["Connection", "keep-alive"],
            ["User-Agent", "makhzanbot/1.0 (+https://site.example/how-we-crawl; x@y)"],
            ["Signature-Agent", '"https://site.example"'],
            ["Signature-Input", "sig1=();created=1"],
            ["Signature", "sig1=:AAAA:"],
        ],
        "body": None,
        "timeout": 30.0,
    }
    lease.update(kw)
    return lease


def _resp(status: int, raw: bytes = b"", headers: dict | None = None) -> httpx.Response:
    """A response as a real transport returns one: its body unread, still encoded."""
    return httpx.Response(status, headers=headers, stream=httpx.ByteStream(raw))


class Shop:
    """A MockTransport recording what reached it."""

    def __init__(self, handler=None) -> None:
        self.seen: list[httpx.Request] = []
        self.addresses: list[str] = []
        self._handler = handler or (lambda request: _resp(200, b"ok"))

    def factory(self, local_address: str) -> httpx.AsyncClient:
        self.addresses.append(local_address)

        def handle(request: httpx.Request) -> httpx.Response:
            self.seen.append(request)
            return self._handler(request)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=False)


async def _send(lease, shop, **kw):
    return await f.send(
        lease,
        received=kw.pop("received", 0.0),
        allow_hosts=ALLOW,
        client_factory=shop.factory,
        clock=kw.pop("clock", lambda: 0.5),
        **kw,
    )


async def test_it_sends_exactly_the_headers_handed_to_it_in_order():
    shop = Shop()
    answer = await _send(_lease(), shop)
    assert answer["kind"] == f.RESPONSE and answer["status"] == 200
    (sent,) = shop.seen
    assert [(k.decode(), v.decode()) for k, v in sent.headers.raw] == [
        tuple(h) for h in _lease()["headers"]
    ]
    assert str(sent.url) == "https://shop.example.test/shop?page=2"
    # Bound to IPv4's any address, so it leaves from the site's IPv4.
    assert shop.addresses == ["0.0.0.0"]
    assert answer["lease_to_send_ms"] == 500.0


async def test_a_post_body_is_sent_as_is():
    shop = Shop()
    lease = _lease(method="POST", body=base64.b64encode(b'{"page": 2}').decode())
    lease["headers"].append(["Content-Length", "11"])
    await _send(lease, shop)
    assert shop.seen[0].method == "POST" and shop.seen[0].content == b'{"page": 2}'


async def test_the_body_comes_back_as_received_still_encoded():
    page = b"<html>" + b"x" * 1000 + b"</html>"
    shop = Shop(
        lambda r: _resp(200, gzip.compress(page), {"Content-Encoding": "gzip", "ETag": '"v1"'})
    )
    answer = await _send(_lease(), shop)
    assert base64.b64decode(answer["body"]) == gzip.compress(page)
    assert ["Content-Encoding", "gzip"] in [list(h) for h in answer["headers"]]
    assert answer["http_version"] == "HTTP/1.1"


async def test_a_redirect_is_returned_not_followed():
    shop = Shop(lambda r: _resp(301, headers={"Location": "https://shop.example.test/"}))
    answer = await _send(_lease(), shop)
    assert answer["status"] == 301 and len(shop.seen) == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://other.example.test/",
        "https://shop.example.test.evil.test/",
        "ftp://shop.example.test/",
        "https://user:pw@shop.example.test/",
    ],
)
async def test_a_host_not_allowed_here_is_refused_unsent(url):
    shop = Shop()
    answer = await _send(_lease(url=url), shop)
    assert answer["kind"] == f.REFUSED and not shop.seen


async def test_a_wildcard_allows_subdomains_only():
    shop = Shop()
    assert (await _send(_lease(url="https://img.cdn.example.test/a.jpg"), shop))["kind"] == (
        f.RESPONSE
    )
    assert (await _send(_lease(url="https://cdn.example.test/a.jpg"), shop))["kind"] == f.REFUSED


async def test_a_lease_too_old_to_send_is_expired_unsent():
    shop = Shop()
    answer = await _send(_lease(), shop, received=0.0, clock=lambda: 21.0)
    assert answer["kind"] == f.EXPIRED and not shop.seen


@pytest.mark.parametrize(
    "error,kind",
    [
        (httpx.ConnectTimeout("t"), f.CONNECT_TIMEOUT),
        (httpx.ConnectError("refused"), f.CONNECT_ERROR),
        (httpx.ReadTimeout("slow"), f.TIMEOUT),
        (httpx.RemoteProtocolError("bad"), f.ERROR),
    ],
)
async def test_errors_are_reported_by_kind(error, kind):
    def fail(request):
        raise error

    answer = await _send(_lease(), Shop(fail))
    assert answer["kind"] == kind and answer["error"]
    assert "lease_to_send_ms" in answer


async def test_a_body_over_the_cap_is_too_large():
    answer = await _send(_lease(), Shop(lambda r: _resp(200, b"x" * 100)), max_body=10)
    assert answer["kind"] == f.TOO_LARGE and "body" not in answer


async def test_the_whole_fetch_is_bounded():
    async def slow(request):
        await asyncio.sleep(5)
        return httpx.Response(200)

    class Slow(Shop):
        def factory(self, local_address):
            return httpx.AsyncClient(transport=httpx.MockTransport(slow))

    answer = await _send(_lease(), Slow(), fetch_s=0.05)
    assert answer["kind"] == f.TIMEOUT


def test_allow_hosts_parsing():
    assert f.parse_allow_hosts(" Shop.Example.test., *.cdn.example.test ,") == (
        "*.cdn.example.test",
        "shop.example.test",
    )
    for bad in ("https://x.test", "x.test:443", "*", "localhost"):
        with pytest.raises(f.ConfigError):
            f.parse_allow_hosts(bad)


def test_config_needs_a_token_and_an_allow_list(tmp_path):
    token = tmp_path / "token"
    token.write_text("t" * 43 + "\n")
    env = {
        "FETCHER_BROKER_URL": "http://100.64.0.1:8100/crawl/v1/",
        "FETCHER_TOKEN_FILE": str(token),
        "FETCHER_ALLOW_HOSTS": "shop.example.test",
    }
    config = f.load_config(env)
    assert config.broker_url == "http://100.64.0.1:8100/crawl/v1"
    assert config.token == "t" * 43 and config.local_address == "0.0.0.0"
    with pytest.raises(f.ConfigError):
        f.load_config({**env, "FETCHER_ALLOW_HOSTS": ""})
    with pytest.raises(f.ConfigError):
        f.load_config({**env, "FETCHER_TOKEN_FILE": str(tmp_path / "missing")})


async def test_the_loop_leases_sends_and_posts_once(monkeypatch):
    """Against a fake broker: hello, a lease, the answer posted with the lease's id."""
    posted: list[dict] = []
    leases = [{"request": _lease()}, {"request": None}]

    def broker(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/hello"):
            return httpx.Response(200, json={"name": "home", "site": "eg", "lease_wait_s": 1})
        if path.endswith("/lease"):
            return httpx.Response(200, json=leases.pop(0) if leases else {"request": None})
        if path.endswith("/result"):
            import json

            posted.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)

    shop = Shop()
    monkeypatch.setattr(f, "_client", shop.factory)
    original = f.send

    async def send(lease, **kw):
        kw["client_factory"] = shop.factory
        return await original(lease, **kw)

    monkeypatch.setattr(f, "send", send)
    config = f.Config("http://broker.test/crawl/v1", "t" * 43, ALLOW)
    client = httpx.AsyncClient(base_url=config.broker_url, transport=httpx.MockTransport(broker))
    fetcher = f.Fetcher(config, broker=client)
    await fetcher.hello()
    assert await fetcher.once() is True
    assert await fetcher.once() is False
    assert len(shop.seen) == 1
    assert [p["id"] for p in posted] == ["a" * 32] and posted[0]["kind"] == f.RESPONSE


def test_the_kinds_match_the_relay():
    from makhzan_schemas import crawl_relay

    mine = {f.RESPONSE, f.CONNECT_ERROR, f.CONNECT_TIMEOUT, f.TIMEOUT, f.ERROR, f.TOO_LARGE}
    mine |= {f.EXPIRED, f.REFUSED}
    assert mine <= set(crawl_relay.KINDS)
    assert f.SEND_WITHIN_S == crawl_relay.SEND_WITHIN_SECONDS
    assert f.FETCH_S == crawl_relay.FETCH_SECONDS and f.MAX_BODY == crawl_relay.MAX_BODY


# Review of #114: a malformed lease is refused unsent, never kills the fetcher.


@pytest.mark.parametrize(
    "lease",
    [
        {"url": "https://shop.test:8443/", "method": "GET", "headers": []},
        {"url": "https://shop.test/", "headers": []},  # no method
        {"url": "https://shop.test/", "method": "GET", "headers": [], "body": "%%%"},
        {"url": "https://shop.test/", "method": "GET", "headers": [["X", "\u0101"]]},
    ],
)
async def test_a_malformed_lease_is_refused_unsent(lease):
    answer = await f.send(lease, received=time.monotonic(), allow_hosts=("shop.test",))
    assert answer["kind"] == f.REFUSED
