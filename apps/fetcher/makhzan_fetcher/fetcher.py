"""The crawl fetcher: lease a request from the broker, send exactly it, post back the answer.

A machine on another site runs this so that some shops' requests leave from
there (docs/crawler-fetch-broker.md). It holds no database, no configuration
of the crawl and no adapter code: production decides what to send and when
(the pace gate, robots.txt, redirects, the identity), and the broker signs
each request as it leases it. The fetcher only sends:

- **exactly the request handed to it**: method, URL, headers in their order,
  body. Nothing is added but what httpx adds for any request it sends (it
  already did, on the worker that built it), redirects are not followed (the
  worker follows each hop as a request of its own), and no cookie is kept
  between requests: a fresh client per request, as the worker makes one.
- **with the worker's own HTTP stack**: the same httpx, httpcore, h11 and CA
  bundle as `apps/ingestion/poetry.lock` (requirements.txt, tested), on the
  same Python base image, over IPv4 (bound to 0.0.0.0) so it leaves from the
  site's IPv4 address.
- **only to hosts it is allowed**: `FETCHER_ALLOW_HOSTS` here, whatever the
  broker hands it. A request for any other host is answered `refused`
  without being sent, and the run that asked stops.
- **once.** A request is sent at most once, and only within
  `send_within_s` of its lease (its signature lives a minute); later, it is
  answered `expired` unsent. A request whose answer cannot be posted is
  dropped, never sent again.

One request at a time. The answer says how it ended: `response` (status,
headers, the body as received, still encoded, HTTP version) or
`connect_error`, `connect_timeout`, `timeout`, `error`, `too_large`, and the
milliseconds from receiving the lease to sending (`lease_to_send_ms`), by
which the broker places the send on the server's clock.

    python -m makhzan_fetcher           # run (configuration from the environment)
    python -m makhzan_fetcher --check   # check the configuration and print versions; sends nothing

Environment: `FETCHER_BROKER_URL` (`http://<broker tailscale ip>:8100/crawl/v1`),
`FETCHER_TOKEN_FILE` (default /run/secrets/makhzan-fetcher-token),
`FETCHER_ALLOW_HOSTS` (comma-separated host names; `*.example.com` for its
subdomains), `FETCHER_LOCAL_ADDRESS` (default 0.0.0.0), `FETCHER_REVISION`
(baked into the image).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import logging
import os
import signal
import ssl
import sys
import time
from dataclasses import dataclass
from importlib import metadata
from urllib.parse import urlsplit

import httpx

log = logging.getLogger("makhzan_fetcher")

# The answer's kinds: `makhzan_schemas.crawl_relay`'s, which a test keeps equal.
RESPONSE = "response"
CONNECT_ERROR = "connect_error"
CONNECT_TIMEOUT = "connect_timeout"
TIMEOUT = "timeout"
ERROR = "error"
TOO_LARGE = "too_large"
EXPIRED = "expired"
REFUSED = "refused"

#: Defaults until the broker's hello says otherwise.
LEASE_WAIT_S = 25
SEND_WITHIN_S = 20.0
FETCH_S = 90.0
MAX_BODY = 16 * 1024 * 1024
#: Seconds between tries when the broker cannot be reached, doubling to the cap.
RETRY_S, RETRY_CAP_S = 5.0, 60.0
#: Tries to post one answer before it is dropped (never re-sent).
POST_TRIES = 3


class ConfigError(Exception):
    pass


@dataclass
class Config:
    broker_url: str
    token: str
    allow_hosts: tuple[str, ...]
    local_address: str = "0.0.0.0"
    revision: str = "unknown"


def parse_allow_hosts(value: str) -> tuple[str, ...]:
    """`FETCHER_ALLOW_HOSTS`: host names, lowercased; `*.example.com` for subdomains."""
    out = []
    for item in value.split(","):
        item = item.strip().lower().rstrip(".")
        if not item:
            continue
        name = item[2:] if item.startswith("*.") else item
        if not name or "/" in name or ":" in name or "*" in name or "." not in name:
            raise ConfigError(f"FETCHER_ALLOW_HOSTS: {item!r} is not a host name")
        out.append(item)
    return tuple(sorted(set(out)))


def host_allowed(host: str | None, allowed: tuple[str, ...]) -> bool:
    if not host:
        return False
    host = host.lower().rstrip(".")
    for entry in allowed:
        if entry.startswith("*."):
            if host.endswith(entry[1:]):
                return True
        elif host == entry:
            return True
    return False


def load_config(env: dict | None = None) -> Config:
    env = os.environ if env is None else env
    url = (env.get("FETCHER_BROKER_URL") or "").strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise ConfigError("FETCHER_BROKER_URL must be the broker's /crawl/v1 URL")
    path = env.get("FETCHER_TOKEN_FILE") or "/run/secrets/makhzan-fetcher-token"
    try:
        with open(path, encoding="utf-8") as handle:
            token = handle.read().strip()
    except OSError as exc:
        raise ConfigError(f"cannot read the token file {path}: {exc}") from None
    if not 16 <= len(token) <= 256:
        raise ConfigError(f"the token in {path} is not a fetcher token")
    allow = parse_allow_hosts(env.get("FETCHER_ALLOW_HOSTS") or "")
    if not allow:
        raise ConfigError("FETCHER_ALLOW_HOSTS is empty: this fetcher would refuse everything")
    return Config(
        broker_url=url,
        token=token,
        allow_hosts=allow,
        local_address=(env.get("FETCHER_LOCAL_ADDRESS") or "0.0.0.0").strip(),
        revision=(env.get("FETCHER_REVISION") or "unknown").strip(),
    )


def versions() -> dict[str, str]:
    """What the hello reports: the stack a shop's server sees, for `make status` to compare."""
    out = {"python": sys.version.split()[0], "openssl": ssl.OPENSSL_VERSION}
    for name in ("httpx", "httpcore", "h11", "certifi"):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "missing"
    return out


def _b64(data: bytes) -> str | None:
    return base64.b64encode(data).decode("ascii") if data else None


def _client(local_address: str) -> httpx.AsyncClient:
    """A fresh client per request, as the worker builds one: no cookies, no redirects."""
    return httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(local_address=local_address),
        follow_redirects=False,
        trust_env=False,
    )


async def send(
    lease: dict,
    *,
    received: float,
    allow_hosts: tuple[str, ...],
    local_address: str = "0.0.0.0",
    send_within: float = SEND_WITHIN_S,
    fetch_s: float = FETCH_S,
    max_body: int = MAX_BODY,
    client_factory=_client,
    clock=time.monotonic,
) -> dict:
    """Send one leased request; the answer to post. `received` is when the lease arrived (`clock`)."""
    url = str(lease.get("url") or "")
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = -1
    if (
        parts.scheme not in ("http", "https")
        or parts.username
        or parts.password
        or port not in (None, 80, 443)
    ):
        return {"kind": REFUSED, "error": "only plain http(s) URLs on ports 80 and 443 are sent"}
    if not host_allowed(parts.hostname, allow_hosts):
        return {"kind": REFUSED, "error": f"{parts.hostname} is not in FETCHER_ALLOW_HOSTS"}
    if clock() - received > send_within:
        return {"kind": EXPIRED, "error": f"not sent within {send_within:.0f} s of the lease"}

    timeout = float(lease.get("timeout") or 30.0)
    try:
        # Header values as bytes: a cookie the worker read as latin-1 goes back
        # as it came, where httpx would refuse a non-ASCII str.
        request = httpx.Request(
            str(lease["method"]),
            url,
            headers=[
                (str(k).encode("latin-1"), str(v).encode("latin-1"))
                for k, v in lease.get("headers") or []
            ],
            content=base64.b64decode(lease["body"]) if lease.get("body") else None,
        )
    except Exception as exc:  # noqa: BLE001 — a malformed lease is refused, never sent
        return {"kind": REFUSED, "error": f"malformed request: {type(exc).__name__}: {exc}"[:300]}
    # Built by hand, so the per-operation timeouts httpx's client would attach.
    request.extensions["timeout"] = httpx.Timeout(timeout).as_dict()

    answer: dict = {}
    started = clock()
    answer["lease_to_send_ms"] = round((started - received) * 1000, 1)
    answer["fetcher_sent_at"] = time.time()
    try:
        async with client_factory(local_address) as client:
            async with asyncio.timeout(fetch_s):
                response = await client.send(request, stream=True)
                try:
                    chunks, size = [], 0
                    async for chunk in response.aiter_raw():
                        size += len(chunk)
                        if size > max_body:
                            answer.update(
                                kind=TOO_LARGE,
                                status=response.status_code,
                                error=f"body over {max_body} bytes",
                            )
                            return answer
                        chunks.append(chunk)
                finally:
                    await response.aclose()
    except httpx.ConnectTimeout as exc:
        answer.update(kind=CONNECT_TIMEOUT, error=_why(exc))
    except httpx.ConnectError as exc:
        answer.update(kind=CONNECT_ERROR, error=_why(exc))
    except (httpx.TimeoutException, TimeoutError) as exc:
        answer.update(kind=TIMEOUT, error=_why(exc) or f"over {fetch_s:.0f} s")
    except httpx.HTTPError as exc:
        answer.update(kind=ERROR, error=_why(exc))
    else:
        answer.update(
            kind=RESPONSE,
            status=response.status_code,
            http_version=response.http_version,
            reason=response.reason_phrase,
            headers=[(k.decode("latin-1"), v.decode("latin-1")) for k, v in response.headers.raw],
            body=_b64(b"".join(chunks)),
        )
    answer["elapsed_ms"] = round((clock() - started) * 1000, 1)
    return answer


def _why(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


class Fetcher:
    """The loop: hello, then lease, send, answer, one request at a time, until stopped."""

    def __init__(self, config: Config, broker: httpx.AsyncClient | None = None) -> None:
        self.config = config
        self.broker = broker or httpx.AsyncClient(
            base_url=config.broker_url,
            headers={"Authorization": f"Bearer {config.token}"},
            timeout=httpx.Timeout(15.0, read=LEASE_WAIT_S + 20.0),
            trust_env=False,
        )
        self.stopping = asyncio.Event()
        self.lease_wait = LEASE_WAIT_S
        self.send_within = SEND_WITHIN_S
        self.fetch_s = FETCH_S
        self.max_body = MAX_BODY

    async def hello(self) -> dict:
        body = {
            "version": self.config.revision,
            "image": os.environ.get("FETCHER_IMAGE", ""),
            "allow_hosts": list(self.config.allow_hosts),
            **versions(),
        }
        response = await self.broker.post("/hello", json=body)
        response.raise_for_status()
        said = response.json()
        self.lease_wait = int(said.get("lease_wait_s") or LEASE_WAIT_S)
        self.send_within = float(said.get("send_within_s") or SEND_WITHIN_S)
        self.fetch_s = float(said.get("fetch_s") or FETCH_S)
        self.max_body = int(said.get("max_body") or MAX_BODY)
        log.info("fetcher %s for site %s", said.get("name"), said.get("site"))
        return said

    async def once(self) -> bool:
        """Lease one request and answer it; False when there was none."""
        response = await self.broker.post("/lease", json={"wait_s": self.lease_wait})
        response.raise_for_status()
        received = time.monotonic()
        lease = response.json().get("request")
        if not lease:
            return False
        answer = await send(
            lease,
            received=received,
            allow_hosts=self.config.allow_hosts,
            local_address=self.config.local_address,
            send_within=self.send_within,
            fetch_s=self.fetch_s,
            max_body=self.max_body,
        )
        log.info(
            "%s %s -> %s %s",
            lease.get("method"),
            urlsplit(lease.get("url") or "").hostname,
            answer["kind"],
            answer.get("status", ""),
        )
        await self.post(lease["id"], answer)
        return True

    async def post(self, request_id: str, answer: dict) -> None:
        """Post an answer, a few tries; past them it is dropped, never sent again."""
        for attempt in range(POST_TRIES):
            try:
                response = await self.broker.post("/result", json={"id": request_id, **answer})
                if response.status_code == 409:
                    log.warning("answer for %s refused: no longer leased", request_id)
                    return
                response.raise_for_status()
                return
            except httpx.HTTPError as exc:
                log.warning("posting the answer for %s failed: %s", request_id, exc)
                if attempt + 1 < POST_TRIES:
                    await asyncio.sleep(RETRY_S)
        log.error("dropped the answer for %s; its run fails that request", request_id)

    async def run(self) -> None:
        delay = RETRY_S
        said = None
        while not self.stopping.is_set():
            try:
                if said is None:
                    said = await self.hello()
                await self.once()
                delay = RETRY_S
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 401:
                    log.error("the broker refused this fetcher's token")
                log.warning("broker: %s; again in %.0f s", exc, delay)
                said = None
                await self._pause(delay)
                delay = min(RETRY_CAP_S, delay * 2)
            except httpx.HTTPError as exc:
                log.warning("broker unreachable: %s; again in %.0f s", exc, delay)
                said = None
                await self._pause(delay)
                delay = min(RETRY_CAP_S, delay * 2)
            except Exception:  # noqa: BLE001 — one bad lease must not stop the fetcher
                log.exception("unexpected error; again in %.0f s", delay)
                said = None
                await self._pause(delay)
                delay = min(RETRY_CAP_S, delay * 2)
        await self.broker.aclose()

    async def _pause(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self.stopping.wait(), seconds)
        except TimeoutError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m makhzan_fetcher", description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="check the configuration; send nothing"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"configuration: {exc}", file=sys.stderr)
        return 2
    if args.check:
        print(f"broker {config.broker_url}; allowed hosts: {', '.join(config.allow_hosts)}")
        for name, version in versions().items():
            print(f"{name} {version}")
        return 0

    async def _run() -> None:
        fetcher = Fetcher(config)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            # A stop lets the request in flight finish and its answer be posted.
            loop.add_signal_handler(sig, fetcher.stopping.set)
        await fetcher.run()

    asyncio.run(_run())
    return 0
