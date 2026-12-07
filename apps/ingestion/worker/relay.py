"""Sending a run's requests from another site: the httpx transport that relays them.

A source with `egress = "site:<name>"` (worker/egress.py) gets this transport
on every client the run builds (`worker.http.make_client`, robots.txt, the
details stage, a bespoke adapter). Everything up to the send is unchanged:
the request's turn at the host's pace gate, robots.txt, redirects followed
hop by hop in `worker.http._request`, the identity's headers. The transport
then queues the request in Redis for the broker, which leases it to a
fetcher of that site; the fetcher sends exactly it and posts back the answer,
which comes back here as an ordinary `httpx.Response`. The protocol, and why
a request is never sent twice, is `makhzan_schemas.crawl_relay`; the design is
docs/crawler-fetch-broker.md.

Three things differ from sending directly, all on purpose:

- **Signing** happens at the broker, when the request is leased, so the
  signature's minute starts when it is sent. The client sends it unsigned,
  with what the broker needs to sign it as this identity
  (`worker.http.make_client` leaves the client's `auth` off).
- **The time it was sent** is the fetcher's, put on this server's clock by
  the broker. The request log (`stats.pacing`) and the pace gate take that
  time instead of the time the turn was claimed (`worker.http.sent_at`).
- **No fetcher, no request.** A request no fetcher leases within
  `crawl_relay.LEASE_SECONDS`, or one the broker or fetcher refused before
  sending, raises `FetcherUnavailable`: a `HostBackingOff`, so the run stops
  as it does when its host asks it to wait, cursors kept, `stats.stopped`
  saying why. It is never sent from here instead. A request leased but never
  answered may have been sent, so it is not retried: it fails as a timeout.

Counted per host in the run's `stats.egress` (`relayed`, and `relay` by how
each ended); never in `stats.pacing`, which is published.
"""

from __future__ import annotations

import asyncio
import os
import time

import httpx
from makhzan_schemas import crawl_relay as relay

from worker import http
from worker.identity import current_identity

#: How `stats.stopped` begins for a run its site's fetchers did not serve
#: (`pipeline._halt_reason` keeps it apart from a shop refusing us).
RELAY_STOP = "not sent: "

#: The wall clock the broker stamps leases with: the cloud server's.
_wall = time.time


class FetcherUnavailable(http.HostBackingOff):
    """No fetcher of the site sent the request: nothing reached the shop.

    A `HostBackingOff` so the pipeline stops the run as for a host that asked
    us to wait (`pipeline._refused_by_own_host`), keeps its cursors, and
    counts no page as sent.
    """

    def __init__(self, host: str, site: str, reason: str) -> None:
        Exception.__init__(self, f"{RELAY_STOP}site {site}: {reason}")
        self.host = host
        self.seconds = 0.0
        self.site = site
        self.reason = reason


class RelayLost(httpx.ReadTimeout):
    """A fetcher leased the request and no answer came: it may have been sent, so not retried."""


class RelayError(httpx.TransportError):
    """The fetcher sent the request and could not return an answer (an error, a body too large)."""


_REDIS: dict[int, object] = {}


def set_redis(client) -> None:
    """Use `client` for every relayed request (a test's `MemoryRedis`); None to reset."""
    _REDIS.clear()
    if client is not None:
        _REDIS[0] = client


def _redis():
    """The worker's Redis (arq's, `REDIS_URL`), one client per event loop."""
    if 0 in _REDIS:
        return _REDIS[0]
    loop = id(asyncio.get_running_loop())
    if loop not in _REDIS:
        from redis.asyncio import Redis

        _REDIS[loop] = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379"))
    return _REDIS[loop]


class RelayTransport(httpx.AsyncBaseTransport):
    """Sends each request through a fetcher of `site`, by way of the broker."""

    def __init__(self, site: str) -> None:
        self.site = relay.check_site(site)
        identity = current_identity()
        auth = identity.auth
        #: What the broker needs to sign as this identity (worker/botauth.py).
        self.sign = auth is not None
        self.keyid = identity.keyid
        self.signature_agent = getattr(auth, "signature_agent", None)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = http.host_of(request.url)
        turn = http.claimed_turn(host)
        log = http.current_request_log()
        timeout = (request.extensions.get("timeout") or {}).get("read") or 30.0
        envelope = relay.Envelope(
            site=self.site,
            method=request.method,
            url=str(request.url),
            headers=[(k.decode("latin-1"), v.decode("latin-1")) for k, v in request.headers.raw],
            body=await request.aread(),
            timeout=float(timeout),
            sign=self.sign,
            keyid=self.keyid,
            signature_agent=self.signature_agent,
            lease_by=_wall() + relay.LEASE_SECONDS,
        )
        redis = _redis()
        queued_wall, queued_at = _wall(), http._now()
        await relay.enqueue(redis, envelope)
        try:
            answer = await relay.wait_answer(redis, envelope.id, relay.LEASE_SECONDS)
        except asyncio.CancelledError:
            # A deploy or a timeout cancelled the run: take the request back so
            # no fetcher sends it on behalf of a run that no longer logs it.
            if await asyncio.shield(relay.withdraw(redis, envelope)):
                http.never_sent(turn)
            raise
        if answer is None:
            if await relay.withdraw(redis, envelope):
                http.never_sent(turn)
                if log is not None:
                    log.note_relay(host, "unleased")
                raise FetcherUnavailable(
                    host,
                    self.site,
                    f"no fetcher took the request within {relay.LEASE_SECONDS:.0f} s",
                )
            # A broker popped it: wait for that lease's answer, never re-queue it.
            answer = await relay.wait_answer(redis, envelope.id, relay.ANSWER_SECONDS)
            if answer is None:
                if log is not None:
                    log.note_relay(host, "lost")
                raise RelayLost(
                    f"site {self.site}: leased, no answer within {relay.ANSWER_SECONDS:.0f} s",
                    request=request,
                )

        kind = answer.get("kind", relay.ERROR)
        if log is not None:
            log.note_relay(host, kind)
        if kind in relay.UNSENT:
            http.never_sent(turn)
            raise FetcherUnavailable(host, self.site, f"{kind}: {answer.get('error') or ''}")
        sent = answer.get("sent_at")
        if isinstance(sent, int | float):
            # The broker's clock is this server's: place it on the gate's clock.
            when = queued_at + (sent - queued_wall)
            http.sent_at(turn, min(max(when, queued_at), http._now()))

        error = f"site {self.site} ({answer.get('fetcher')}): {answer.get('error') or kind}"
        if kind == relay.CONNECT_ERROR:
            raise httpx.ConnectError(error, request=request)
        if kind == relay.CONNECT_TIMEOUT:
            raise httpx.ConnectTimeout(error, request=request)
        if kind == relay.TIMEOUT:
            raise httpx.ReadTimeout(error, request=request)
        if kind != relay.RESPONSE:
            raise RelayError(error, request=request)
        # The body as the shop sent it, still encoded: the client decodes it
        # from the headers, as it does for a response it received itself.
        return httpx.Response(
            status_code=int(answer["status"]),
            headers=[(k.encode("latin-1"), v.encode("latin-1")) for k, v in answer["headers"]],
            stream=httpx.ByteStream(relay.unb64(answer.get("body"))),
            extensions={
                "http_version": str(answer.get("http_version") or "HTTP/1.1").encode("ascii"),
                "reason_phrase": str(answer.get("reason") or "").encode("latin-1"),
            },
            request=request,
        )
