"""The MCP server's ASGI app: `uvicorn app.mcp.main:app` (docs/mcp.md).

Its own process and compose service, from the API image, like the AI broker:
an agent flood cannot take the website's API workers, and `docker compose stop
mcp` takes it down alone. The web app rewrites `/mcp` here
(apps/web/next.config.ts), so the public endpoint is `<SITE_URL>/mcp`.

Streamable HTTP, stateless, plain JSON responses (no SSE): every request
stands alone, which suits the Next.js rewrite in front and any number of
workers, and serves both the 2026-07-28 protocol and the older
`initialize`-handshake clients from the one endpoint.

In front of the SDK's app, outermost first:

- the kill switch: unless `MCP_ENABLED` is true, everything but `/health` and
  the two ownership proofs (`/.well-known/mcp-registry-auth`,
  `/.well-known/openai-apps-challenge`) answers 503;
- a body cap on every POST (`MCP_MAX_BODY`, 32 KiB): a tool call is a few
  hundred bytes;
- the per-visitor request limit, 429 with `Retry-After` (app/mcp/ratelimit.py).

Configuration, from the environment: `MCP_ENABLED`, `SITE_URL` (links and the
allowed Host/Origin), `MCP_ALLOWED_HOSTS` / `MCP_ALLOWED_ORIGINS` (added to
the defaults), `REDIS_URL`, the `MCP_RATE_*` limits, `DATABASE_URL`,
`MEILI_URL`, `MEILI_MASTER_KEY`, `MCP_REGISTRY_PUBLIC_KEY` /
`MCP_REGISTRY_KEY_TYPE` (the registry proof; 404 while unset),
`OPENAI_APPS_CHALLENGE` (ChatGPT's domain-verification token; 404 while unset).
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
from contextlib import AbstractAsyncContextManager
from urllib.parse import urlsplit

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.body_limit import BodyLimit
from app.client_ip import client_address, rate_limit_key
from app.mcp.ratelimit import Limiter
from app.mcp.server import create_server

DEFAULT_SITE_URL = "https://makhzan.merope.dev"
#: The MCP Registry's HTTP ownership proof (docs/mcp.md, "Publishing").
REGISTRY_AUTH_PATH = "/.well-known/mcp-registry-auth"
#: ChatGPT's domain verification for a plugin submission (docs/mcp.md,
#: "Claude's and ChatGPT's directories"): the token the portal shows, as plain text.
OPENAI_CHALLENGE_PATH = "/.well-known/openai-apps-challenge"
#: Answered even while switched off: the proofs let the owner verify the domain
#: before the endpoint is opened.
ALWAYS_SERVED = {"/health", REGISTRY_AUTH_PATH, OPENAI_CHALLENGE_PATH}
#: What a verification token may hold: the portal's token is an opaque string;
#: anything else (a pasted line of JSON, a space) is refused rather than served.
_TOKEN = re.compile(r"[A-Za-z0-9._~+/=-]{8,512}")
#: Raw public key length per algorithm, as `mcp-publisher` and the registry use them.
_KEY_BYTES = {"ed25519": 32, "ecdsap384": 49}
MAX_BODY = int(os.getenv("MCP_MAX_BODY", str(32 * 1024)))
PATH = "/mcp"


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str) -> list[str]:
    return [v.strip() for v in os.getenv(name, "").split(",") if v.strip()]


def registry_proof() -> str | None:
    """`v=MCPv1; k=<type>; p=<base64 public key>`, from MCP_REGISTRY_PUBLIC_KEY
    (and MCP_REGISTRY_KEY_TYPE, default ed25519); None when unset or malformed.

    Only the public key is configured here: the private key stays with whoever
    runs `mcp-publisher login http`, never in the repository or on the server.
    """
    key = os.getenv("MCP_REGISTRY_PUBLIC_KEY", "").strip()
    kind = os.getenv("MCP_REGISTRY_KEY_TYPE", "ed25519").strip().lower()
    if not key or kind not in _KEY_BYTES:
        return None
    try:
        raw = base64.b64decode(key, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) != _KEY_BYTES[kind]:
        return None
    return f"v=MCPv1; k={kind}; p={key}"


def openai_challenge() -> str | None:
    """The token from OPENAI_APPS_CHALLENGE, or None when unset or not a token."""
    token = os.getenv("OPENAI_APPS_CHALLENGE", "").strip()
    return token if _TOKEN.fullmatch(token) else None


def security_settings(site_url: str) -> TransportSecuritySettings:
    """DNS-rebinding protection: which Host and Origin headers are ours.

    Behind the web app's rewrite the Host is this service's internal name
    (`mcp:8000`), as it is for the API (app/routers/wellknown.py); reached
    directly, the public one. No Origin is the usual case (agents are not
    browsers); a browser's must be the site's or a local tool's (the MCP
    Inspector).
    """
    site = urlsplit(site_url)
    hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "mcp", "mcp:*"]
    origins = ["http://localhost:*", "http://127.0.0.1:*"]
    if site.hostname:
        hosts += [site.netloc, f"{site.hostname}:*"]
        origins.append(f"{site.scheme}://{site.netloc}")
    return TransportSecuritySettings(
        allowed_hosts=hosts + _list("MCP_ALLOWED_HOSTS"),
        allowed_origins=origins + _list("MCP_ALLOWED_ORIGINS"),
    )


class _KillSwitch:
    def __init__(self, app: ASGIApp, enabled: bool) -> None:
        self.app, self.enabled = app, enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.enabled or scope["type"] != "http" or scope["path"] in ALWAYS_SERVED:
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            {"error": "makhzan's MCP server is turned off. Try again later."},
            status_code=503,
            headers={"Retry-After": "3600"},
        )
        await response(scope, receive, send)


class _RequestLimit:
    def __init__(self, app: ASGIApp, limiter: Limiter) -> None:
        self.app, self.limiter = app, limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "POST":
            key = rate_limit_key(client_address(Request(scope)))
            wait = await self.limiter.check_request(key)
            if wait is not None:
                body = json.dumps({"error": "Too many requests.", "retry_after": wait})
                await Response(
                    body,
                    status_code=429,
                    media_type="application/json",
                    headers={"Retry-After": str(wait)},
                )(scope, receive, send)
                return
        await self.app(scope, receive, send)


class MCPApp:
    """The ASGI app, and the MCP server it serves (for the tests' lifespan)."""

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        site_url: str | None = None,
        limiter: Limiter | None = None,
    ) -> None:
        self.enabled = _flag("MCP_ENABLED") if enabled is None else enabled
        self.site_url = (site_url or os.getenv("SITE_URL") or DEFAULT_SITE_URL).rstrip("/")
        self.limiter = limiter or Limiter.from_env()
        self.server: MCPServer = create_server(site_url=self.site_url, limiter=self.limiter)

        @self.server.custom_route("/health", methods=["GET"])
        async def health(_: Request) -> JSONResponse:
            return JSONResponse({"status": "ok", "enabled": self.enabled})

        @self.server.custom_route(REGISTRY_AUTH_PATH, methods=["GET"])
        async def registry_auth(_: Request) -> Response:
            # A plain 200 at exactly this path: the registry follows no redirect
            # and reads at most 4096 bytes (modelcontextprotocol.io/registry/authentication).
            proof = registry_proof()
            if proof is None:
                return PlainTextResponse("no registry key is configured\n", status_code=404)
            return PlainTextResponse(proof + "\n", headers={"Cache-Control": "public, max-age=300"})

        @self.server.custom_route(OPENAI_CHALLENGE_PATH, methods=["GET"])
        async def openai_challenge_token(_: Request) -> Response:
            # Only the token, as plain text, not JSON (developers.openai.com/plugins/deploy/submission).
            token = openai_challenge()
            if token is None:
                return PlainTextResponse("no challenge token is configured\n", status_code=404)
            return PlainTextResponse(token, headers={"Cache-Control": "no-store"})

        inner = self.server.streamable_http_app(
            streamable_http_path=PATH,
            stateless_http=True,
            json_response=True,
            max_request_body_size=MAX_BODY,
            transport_security=security_settings(self.site_url),
        )
        app: ASGIApp = _RequestLimit(inner, self.limiter)
        app = BodyLimit(app, limit=MAX_BODY, guards=lambda method, _path: method == "POST")
        self._app = _KillSwitch(app, self.enabled)

    def lifespan(self) -> AbstractAsyncContextManager[None]:
        """What the ASGI lifespan runs; the tests enter it themselves."""
        return self.server.session_manager.run()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._app(scope, receive, send)


app = MCPApp()
