"""The crawl's fetch relay: requests a run sends from another site (docs/crawler-fetch-broker.md).

A source whose `egress` names a site (`egress = "site:eg"`) still runs entirely
in production: scheduling, cursors, the per-host pace gate, robots.txt,
parsing and the database. Only the sending is elsewhere. Each request the run
makes is handed, through Redis, to the broker (`app.broker.main`, the `/crawl`
endpoints), which leases it to a **fetcher** registered for that site: a small
service on a machine there (`apps/fetcher`) that sends exactly that request
and posts back what came back. The ingestion worker waits for the answer and
hands it to httpx as an ordinary response (`worker/relay.py`), so adapters
cannot tell the difference.

Both sides of Redis are here, so the worker and the broker agree on the keys,
the envelope and the answer, and the tests can drive both:

- `crawlrelay:queue:<site>`: a list of request ids, pushed by the worker and
  popped by the broker's lease (BLPOP, so the oldest is sent first).
- `crawlrelay:req:<id>`: the envelope (method, URL, headers, body, whether
  to sign, the time by which it must be leased), with a TTL.
- `crawlrelay:lease:<id>`: which fetcher holds it and when it was leased,
  set once (NX); read and deleted by the one result that may answer it.
- `crawlrelay:result:<id>`: a list holding the one answer, which the worker
  BLPOPs; with a TTL, so an answer nobody waits for disappears.

Request and response bodies live only here, never in Postgres, and expire.

**Never sent twice.** A request is popped from its queue at most once (BLPOP
is atomic), and once popped it is never queued again: a fetcher that dies
after leasing it, or an answer that never comes, fails that request (the
worker raises, as for a timeout), it is not re-leased. A request the worker
gives up on before any fetcher popped it is withdrawn with LREM, which
succeeds only if it was still queued; if LREM finds nothing, a broker popped
it, and the worker waits for that lease's answer instead. A request popped
after its lease deadline is answered `expired` and never handed out.

**The broker signs.** For a signed identity, the worker sends the request
unsigned with `sign` and the key id it expects; the broker adds
`Signature-Agent`, `Signature-Input` and `Signature` at lease time
(`sign_request`) with its own key, so the signature's 60-second life starts
when the request is handed to the fetcher, not when it was queued, and the key
never leaves the cloud server. A key id that differs from the worker's is
refused (`sign_failed`), never sent unsigned or with another key.

**When the request was sent.** `stats.pacing` is published as the gaps a shop
saw, so the worker records the time the fetcher sent it, not the time it was
queued. The fetcher measures, on its own monotonic clock, the delay from
receiving the lease to sending (`lease_to_send_ms`); the broker adds it to the
time it leased the request on its own wall clock, which is the cloud server's,
the same clock the worker reads. That puts the send time on the worker's clock
without trusting the fetcher's wall clock (which is also recorded, as
`fetcher_sent_at`, for comparison only). The estimate is early by the lease
response's one-way latency, milliseconds over Tailscale.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field

#: `egress = "site:<name>"`: a site is lowercase letters, digits and dashes.
SITE_PREFIX = "site:"
_SITE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")

PREFIX = "crawlrelay"


def check_site(name: object) -> str:
    """A site name, refusing anything that is not one (so a typo is an error, not a site)."""
    if not isinstance(name, str) or not _SITE_RE.match(name):
        raise ValueError(f"a site is lowercase letters, digits and dashes, got {name!r}")
    return name


def site_of(egress: str | None) -> str | None:
    """The site an egress names (`"site:eg"` -> `"eg"`), or None for ipv4/ipv6."""
    if isinstance(egress, str) and egress.startswith(SITE_PREFIX):
        return check_site(egress[len(SITE_PREFIX) :])
    return None


def queue_key(site: str) -> str:
    return f"{PREFIX}:queue:{site}"


def request_key(request_id: str) -> str:
    return f"{PREFIX}:req:{request_id}"


def lease_key(request_id: str) -> str:
    return f"{PREFIX}:lease:{request_id}"


def result_key(request_id: str) -> str:
    return f"{PREFIX}:result:{request_id}"


def _seconds(env: str, default: float) -> float:
    try:
        return float(os.environ.get(env, "") or default)
    except ValueError:
        return default


#: Seconds a queued request waits for a fetcher to lease it. Past this the
#: site has no fetcher taking work: the worker withdraws the request and the
#: run stops (`worker.relay.FetcherUnavailable`), cursors kept. A site's
#: requests take turns at one fetcher, so this covers a few requests of other
#: sources ahead in the queue.
LEASE_SECONDS = _seconds("CRAWL_RELAY_LEASE_SECONDS", 120.0)
#: Seconds a fetcher may spend on one request, connection to last byte
#: (`asyncio.wait_for` around the send). httpx's own timeout is per operation.
FETCH_SECONDS = 90.0
#: Seconds the worker waits for the answer once a request was leased:
#: the fetcher's bound and a margin for posting it back.
ANSWER_SECONDS = FETCH_SECONDS + 30.0
#: A fetcher must send within this many seconds of receiving its lease, or
#: report it `expired` unsent: the signature lives `botauth.REQUEST_LIFETIME`.
SEND_WITHIN_SECONDS = 20.0
#: How long the keys live: long enough for every wait above, then gone.
KEY_TTL = int(LEASE_SECONDS + ANSWER_SECONDS + 60)
#: Answers nobody collects expire sooner.
RESULT_TTL = 120
#: The largest response body a fetcher returns (bytes). A larger one is
#: answered `too_large`: it was sent, so the request is not retried.
MAX_BODY = 16 * 1024 * 1024

# --- the answer's kinds --------------------------------------------------------------------- #

#: The shop answered: status, headers, body.
RESPONSE = "response"
#: Sent (or possibly sent), no usable answer: the worker raises an httpx error of the kind.
CONNECT_ERROR = "connect_error"
CONNECT_TIMEOUT = "connect_timeout"
TIMEOUT = "timeout"
ERROR = "error"
TOO_LARGE = "too_large"
#: Never sent: the request did not reach the shop. The worker stops the run.
EXPIRED = "expired"
REFUSED = "refused"
SIGN_FAILED = "sign_failed"
UNSENT = (EXPIRED, REFUSED, SIGN_FAILED)
KINDS = (RESPONSE, CONNECT_ERROR, CONNECT_TIMEOUT, TIMEOUT, ERROR, TOO_LARGE, *UNSENT)

#: Signature headers a request must not carry into the broker's signing.
_SIGNATURE_HEADERS = {"signature", "signature-input", "signature-agent"}


def b64(data: bytes | None) -> str | None:
    return base64.b64encode(data).decode("ascii") if data else None


def unb64(text: str | None) -> bytes:
    return base64.b64decode(text) if text else b""


@dataclass
class Envelope:
    """One request to relay, as the worker built it (before any signature)."""

    site: str
    method: str
    url: str
    #: In the order httpx would send them, names as written.
    headers: list[tuple[str, str]]
    body: bytes = b""
    #: Seconds httpx would allow each operation (connect, read, write).
    timeout: float = 30.0
    #: Sign with the broker's key at lease time, as `keyid`, naming `signature_agent`.
    sign: bool = False
    keyid: str | None = None
    signature_agent: str | None = None
    #: Wall-clock time (the cloud server's) by which it must be leased.
    lease_by: float = 0.0
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def to_json(self) -> str:
        return json.dumps(
            {
                "id": self.id,
                "site": self.site,
                "method": self.method,
                "url": self.url,
                "headers": [list(h) for h in self.headers],
                "body": b64(self.body),
                "timeout": self.timeout,
                "sign": self.sign,
                "keyid": self.keyid,
                "signature_agent": self.signature_agent,
                "lease_by": self.lease_by,
            }
        )

    @classmethod
    def from_json(cls, text: str | bytes) -> Envelope:
        data = json.loads(text)
        return cls(
            id=data["id"],
            site=data["site"],
            method=data["method"],
            url=data["url"],
            headers=[(str(k), str(v)) for k, v in data["headers"]],
            body=unb64(data.get("body")),
            timeout=float(data.get("timeout") or 30.0),
            sign=bool(data.get("sign")),
            keyid=data.get("keyid"),
            signature_agent=data.get("signature_agent"),
            lease_by=float(data.get("lease_by") or 0.0),
        )


class _Headers:
    """Case-insensitive `.get` over header pairs: what `botauth.Signer` reads."""

    def __init__(self, pairs: list[tuple[str, str]]) -> None:
        self._map = {k.lower(): v for k, v in pairs}

    def get(self, name: str, default=None):
        return self._map.get(name.lower(), default)


class SignFailed(Exception):
    """The broker cannot sign this request as asked: it is answered unsent."""


def sign_request(envelope: Envelope, signer, *, now: float | None = None) -> list[tuple[str, str]]:
    """The envelope's headers with a fresh Web Bot Auth signature, for the fetcher to send.

    `signer` is a `botauth.Signer` with the broker's key, or None when the
    broker holds none. Any signature headers already present are dropped, then
    `Signature-Agent`, `Signature-Input` and `Signature` are appended, as
    `worker.botauth.WebBotAuth` appends them to a request sent directly.
    """
    headers = [(k, v) for k, v in envelope.headers if k.lower() not in _SIGNATURE_HEADERS]
    if not envelope.sign:
        return headers
    if signer is None:
        raise SignFailed("the broker has no signing key (MAKHZANBOT_SIGNING_KEY)")
    if envelope.keyid and signer.keyid != envelope.keyid:
        raise SignFailed(
            f"the broker's key is {signer.keyid[:12]}…, the worker's {envelope.keyid[:12]}…"
        )
    if not envelope.signature_agent:
        raise SignFailed("no Signature-Agent to sign with")
    headers.append(("Signature-Agent", envelope.signature_agent))
    signed = signer.sign_request(envelope.method, envelope.url, _Headers(headers), now=now)
    headers.extend(signed.items())
    return headers


# --- the worker's side ------------------------------------------------------------------------ #


async def enqueue(redis, envelope: Envelope) -> None:
    """Queue a request for the site's fetchers: the envelope first, then its id."""
    await redis.set(request_key(envelope.id), envelope.to_json(), ex=KEY_TTL)
    await redis.rpush(queue_key(envelope.site), envelope.id)


async def wait_answer(redis, request_id: str, timeout: float) -> dict | None:
    """The request's answer, or None after `timeout` seconds."""
    got = await redis.blpop([result_key(request_id)], timeout=max(1, int(round(timeout))))
    if got is None:
        return None
    return json.loads(got[1])


async def withdraw(redis, envelope: Envelope) -> bool:
    """Take a request out of its queue. True if it was still queued (so never sent)."""
    removed = await redis.lrem(queue_key(envelope.site), 1, envelope.id)
    if removed:
        await redis.delete(request_key(envelope.id))
    return bool(removed)


# --- the broker's side ------------------------------------------------------------------------ #


@dataclass
class Lease:
    envelope: Envelope
    leased_at: float
    headers: list[tuple[str, str]]


async def _answer(redis, request_id: str, answer: dict) -> None:
    await redis.rpush(result_key(request_id), json.dumps(answer))
    await redis.expire(result_key(request_id), RESULT_TTL)
    await redis.delete(request_key(request_id))


async def lease_next(
    redis, site: str, fetcher: str, wait: float, *, signer=None, clock=time.time
) -> Lease | None:
    """The oldest request queued for `site`, leased to `fetcher`; None after `wait` seconds.

    A request whose `lease_by` has passed is answered `expired` and skipped: its
    worker has stopped waiting for a lease. One the broker cannot sign as asked
    is answered `sign_failed`. Either way it was never sent.
    """
    deadline = time.monotonic() + wait
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        got = await redis.blpop([queue_key(site)], timeout=max(1, int(remaining)))
        if got is None:
            return None
        request_id = got[1].decode() if isinstance(got[1], bytes) else str(got[1])
        text = await redis.get(request_key(request_id))
        if text is None:
            continue  # expired with its TTL: nobody waits for it
        envelope = Envelope.from_json(text)
        now = clock()
        if envelope.lease_by and now > envelope.lease_by:
            await _answer(redis, request_id, {"kind": EXPIRED, "error": "not leased in time"})
            continue
        try:
            headers = sign_request(envelope, signer, now=now)
        except (SignFailed, ValueError) as exc:
            await _answer(redis, request_id, {"kind": SIGN_FAILED, "error": str(exc)})
            continue
        lease = json.dumps({"fetcher": fetcher, "leased_at": now})
        if not await redis.set(lease_key(request_id), lease, ex=KEY_TTL, nx=True):
            continue  # cannot happen (popped once); never hand out a request twice
        return Lease(envelope=envelope, leased_at=now, headers=headers)


async def unlease(redis, site: str, request_id: str) -> None:
    """Put back a request leased to a fetcher that never received it.

    For a fetcher gone (its long poll's connection closed) or revoked during the
    wait: the request goes back to the head of its site's queue, unsent, and
    its worker is still waiting for it as if it had never been popped.
    """
    await redis.delete(lease_key(request_id))
    await redis.lpush(queue_key(site), request_id)


class NotLeased(Exception):
    """A result for a request this fetcher does not hold (or already answered)."""


async def post_result(redis, request_id: str, fetcher: str, result: Mapping, *, clock=time.time):
    """Record a fetcher's answer for the worker waiting on it; returns the answer stored.

    Only the fetcher holding the lease may answer, and only once (the lease
    key is read and deleted together). The send time is put on the broker's
    clock: the lease time plus the fetcher's own measured delay.
    """
    held = await redis.getdel(lease_key(request_id))
    if held is None:
        raise NotLeased(request_id)
    lease = json.loads(held)
    if lease.get("fetcher") != fetcher:
        # Not this fetcher's: put the lease back untouched.
        await redis.set(lease_key(request_id), held, ex=KEY_TTL)
        raise NotLeased(request_id)
    kind = result.get("kind")
    if kind not in KINDS:
        kind = ERROR
    answer = dict(result)
    answer["kind"] = kind
    answer["fetcher"] = fetcher
    answer["leased_at"] = lease["leased_at"]
    answer["received_at"] = clock()
    delay = result.get("lease_to_send_ms")
    if kind not in UNSENT and isinstance(delay, int | float) and delay >= 0:
        answer["sent_at"] = lease["leased_at"] + delay / 1000.0
    await _answer(redis, request_id, answer)
    return answer


# --- a Redis in memory, for the tests and a laptop without Redis ------------------------------- #


class MemoryRedis:
    """The handful of Redis commands the relay uses, in memory, for one event loop.

    TTLs are not enforced (nothing in a test lives long enough to need them),
    but BLPOP blocks and wakes exactly as Redis does.
    """

    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.lists: dict[str, list[bytes]] = {}
        self._changed = asyncio.Condition()

    @staticmethod
    def _b(value) -> bytes:
        return value if isinstance(value, bytes) else str(value).encode()

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self.values:
            return None
        self.values[key] = self._b(value)
        return True

    async def get(self, key):
        return self.values.get(key)

    async def getdel(self, key):
        return self.values.pop(key, None)

    async def delete(self, *keys):
        n = 0
        for key in keys:
            n += (self.values.pop(key, None) is not None) + (self.lists.pop(key, None) is not None)
        return n

    async def expire(self, key, seconds):
        return key in self.values or key in self.lists

    async def rpush(self, key, *values):
        async with self._changed:
            self.lists.setdefault(key, []).extend(self._b(v) for v in values)
            self._changed.notify_all()
            return len(self.lists[key])

    async def lpush(self, key, *values):
        async with self._changed:
            items = self.lists.setdefault(key, [])
            for v in values:
                items.insert(0, self._b(v))
            self._changed.notify_all()
            return len(items)

    async def lrem(self, key, count, value):
        items = self.lists.get(key, [])
        value = self._b(value)
        if value in items:
            items.remove(value)
            return 1
        return 0

    async def llen(self, key):
        return len(self.lists.get(key, []))

    async def blpop(self, keys, timeout=0):
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout if timeout else None
        async with self._changed:
            while True:
                for key in keys:
                    if self.lists.get(key):
                        return key.encode(), self.lists[key].pop(0)
                remaining = None if end is None else end - loop.time()
                if remaining is not None and remaining <= 0:
                    return None
                try:
                    await asyncio.wait_for(self._changed.wait(), remaining)
                except TimeoutError:
                    return None
