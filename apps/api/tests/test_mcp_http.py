"""The MCP server over HTTP: the app `uvicorn app.mcp.main:app` serves.

End to end through the SDK's Streamable HTTP client, once over a real socket
(uvicorn, on this test's event loop, so the database engine is shared) and
otherwise in-process over an ASGI transport; then the guards in front of the
SDK: Host check, body cap, kill switch, rate limits. Only Meilisearch is
faked.
"""

from __future__ import annotations

import asyncio
import base64
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
import uvicorn
from app.mcp.main import MCPApp
from app.mcp.ratelimit import Limiter, Limits, RateLimited
from factories import make_listing, make_supplier
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_support import SITE, FakeSearch, hit, memory_limiter

MODERN = "2026-07-28"
LEGACY = "2025-11-25"


@pytest.fixture
def backend(monkeypatch):
    fake = FakeSearch()
    fake.results = [{"estimatedTotalHits": 1, "hits": [hit()]}]
    monkeypatch.setattr("app.search.search_products", fake)
    return fake


def make_app(*, enabled: bool = True, **limits) -> MCPApp:
    return MCPApp(enabled=enabled, site_url=SITE, limiter=memory_limiter(**limits))


@asynccontextmanager
async def serving(app: MCPApp, *, visitor: str = "203.0.113.7", host: str = "localhost"):
    """The app in-process. The ASGI transport's peer is loopback, one of our
    proxies, so `X-Forwarded-For` names the visitor as the web app's would."""
    async with app.lifespan():
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url=f"http://{host}",
            headers={"x-forwarded-for": visitor},
        ) as http:
            yield http


def client_over(http: httpx2.AsyncClient, mode: str = "auto") -> Client:
    return Client(
        streamable_http_client(str(http.base_url).rstrip("/") + "/mcp", http_client=http),
        mode=mode,
        cache=None,
    )


def rpc(method: str, params: dict | None = None, id_: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


def modern_headers(method: str, name: str | None = None) -> dict:
    headers = {
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
        "mcp-protocol-version": MODERN,
        "mcp-method": method,
    }
    if name:
        headers["mcp-name"] = name
    return headers


def modern_meta() -> dict:
    return {
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": MODERN,
            "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    }


# --- end to end ---------------------------------------------------------------------------------


async def test_over_a_real_socket_with_the_sdk_client(backend, db):
    shop = await make_supplier(db, slug="shop-a", name="Shop A", phones=["+20225750000"])
    await make_listing(db, supplier=shop, last_verified_at=datetime.now(UTC) - timedelta(days=1))

    app = make_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=0, lifespan="on", log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        for _ in range(500):
            if server.started:
                break
            await asyncio.sleep(0.01)
        assert server.started
        port = server.servers[0].sockets[0].getsockname()[1]
        url = f"http://127.0.0.1:{port}/mcp"
        for mode in ("auto", "legacy"):
            async with Client(url, mode=mode, cache=None) as client:
                assert client.protocol_version == (MODERN if mode == "auto" else LEGACY)
                names = [t.name for t in (await client.list_tools()).tools]
                assert "search_products" in names
                found = await client.call_tool("search_products", {"query": "LM358"})
                assert not found.is_error
                assert found.structured_content["results"][0]["url"].startswith(SITE)
                profile = await client.call_tool("get_shop", {"slug": "shop-a"})
                assert profile.structured_content["contact"]["phones"] == ["+20225750000"]
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 10)


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_both_protocol_eras_are_served_statelessly(backend, mode):
    async with serving(make_app()) as http, client_over(http, mode) as client:
        result = await client.call_tool("search_products", {"query": "LM358"})
    assert not result.is_error
    assert result.structured_content["filters"] == {
        "in_stock": True,
        "fresh": True,
        "condition": "new",
    }


async def test_a_legacy_initialize_needs_no_session(backend):
    async with serving(make_app()) as http:
        init = await http.post(
            "/mcp",
            json=rpc(
                "initialize",
                {
                    "protocolVersion": LEGACY,
                    "capabilities": {},
                    "clientInfo": {"name": "raw", "version": "1"},
                },
            ),
            headers={"accept": "application/json, text/event-stream"},
        )
        assert init.status_code == 200
        assert "mcp-session-id" not in init.headers
        assert init.headers["content-type"].startswith("application/json")
        assert init.json()["result"]["serverInfo"]["name"] == "makhzan"


async def test_a_modern_request_whose_headers_disagree_with_its_body_is_refused(backend):
    body = rpc(
        "tools/call", {"name": "search_products", "arguments": {"query": "x"}, **modern_meta()}
    )
    async with serving(make_app()) as http:
        ok = await http.post(
            "/mcp", json=body, headers=modern_headers("tools/call", "search_products")
        )
        bad = await http.post("/mcp", json=body, headers=modern_headers("tools/list"))
    assert ok.status_code == 200 and "error" not in ok.json()
    assert bad.status_code == 400
    assert "does not match" in bad.json()["error"]["message"]
    assert len(backend.calls) == 1


# --- guards in front of the SDK ----------------------------------------------------------------


async def test_a_foreign_host_is_refused_and_ours_are_accepted(backend):
    body = rpc("ping")
    headers = {"accept": "application/json, text/event-stream"}
    for host, status in [
        ("evil.test", 421),
        ("makhzan.test", 200),
        ("mcp:8000", 200),
        ("localhost:8001", 200),
    ]:
        async with serving(make_app(), host=host) as http:
            response = await http.post("/mcp", json=body, headers=headers)
        assert response.status_code == status, host


async def test_a_foreign_browser_origin_is_refused(backend):
    async with serving(make_app()) as http:
        response = await http.post(
            "/mcp",
            json=rpc("ping"),
            headers={"accept": "application/json", "origin": "https://evil.test"},
        )
    assert response.status_code == 403


async def test_an_oversized_body_is_refused_before_parsing(backend):
    async with serving(make_app()) as http:
        response = await http.post(
            "/mcp",
            content=json.dumps(rpc("ping", {"pad": "x" * 40_000})),
            headers={"content-type": "application/json", "accept": "application/json"},
        )
    assert response.status_code == 413


async def test_switched_off_it_answers_503_and_health_still_answers(backend):
    async with serving(make_app(enabled=False)) as http:
        off = await http.post("/mcp", json=rpc("ping"))
        health = await http.get("/health")
    assert off.status_code == 503 and "turned off" in off.json()["error"]
    assert health.json() == {"status": "ok", "enabled": False}


async def test_a_request_flood_gets_429_with_retry_after(backend):
    async with serving(make_app(requests_per_minute=3)) as http:
        statuses = []
        for _ in range(5):
            response = await http.post(
                "/mcp", json=rpc("ping"), headers={"accept": "application/json"}
            )
            statuses.append(response.status_code)
    assert statuses == [200, 200, 200, 429, 429]
    assert int(response.headers["retry-after"]) > 0
    # Another visitor is counted apart.
    async with serving(make_app(requests_per_minute=3), visitor="198.51.100.9") as http:
        other = await http.post("/mcp", json=rpc("ping"), headers={"accept": "application/json"})
    assert other.status_code == 200


async def test_too_many_tool_calls_is_a_tool_error_an_agent_can_act_on(backend):
    app = make_app(per_minute=2)
    async with serving(app) as http, client_over(http) as client:
        results = [await client.call_tool("search_products", {"query": "LM358"}) for _ in range(3)]
    assert [r.is_error for r in results] == [False, False, True]
    assert "Retry after" in results[2].content[0].text


# --- the limiter itself -------------------------------------------------------------------------


async def test_the_limiter_counts_visitors_apart_and_the_global_ceiling_over_all():
    limiter = memory_limiter(per_minute=2, global_per_second=1000)
    await limiter.check_tool("203.0.113.7")
    await limiter.check_tool("203.0.113.7")
    with pytest.raises(RateLimited):
        await limiter.check_tool("203.0.113.7")
    await limiter.check_tool("198.51.100.9")

    ceiling = memory_limiter(global_per_second=2)
    await ceiling.check_tool("a")
    await ceiling.check_tool("b")
    with pytest.raises(RateLimited, match="busy"):
        await ceiling.check_tool("c")


async def test_the_limiter_fails_open_when_its_counter_is_down():
    class Down:
        async def incr(self, windows):
            raise ConnectionError("redis is down")

    limiter = Limiter(Down(), Limits(per_minute=1, global_per_second=1))
    for _ in range(5):
        await limiter.check_tool("203.0.113.7")
        assert await limiter.check_request("203.0.113.7") is None


async def test_the_limiter_caps_calls_in_flight_per_visitor():
    limiter = memory_limiter(concurrent=2)
    limiter.acquire("a")
    limiter.acquire("a")
    with pytest.raises(RateLimited):
        limiter.acquire("a")
    limiter.acquire("b")
    limiter.release("a")
    limiter.acquire("a")


async def test_no_address_is_written_to_the_counters():
    limiter = memory_limiter()
    await limiter.check_tool("203.0.113.7")
    await limiter.check_request("203.0.113.7")
    keys = list(limiter.counter._counts)
    assert keys and not any("203.0.113.7" in key for key in keys)


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_over_http_errors_are_plain_and_the_tool_list_is_small(backend, mode):
    async with serving(make_app()) as http, client_over(http, mode) as client:
        bad = await client.call_tool("search_products", {"query": "lm358", "limit": 99})
        wrong = await client.call_tool("get_product", {"product_id": 7})
    assert bad.is_error and bad.content[0].text == "limit must be between 1 and 25."
    assert wrong.content[0].text.startswith("product_id must be the id from search_products")
    async with serving(make_app()) as http:
        listed = await http.post(
            "/mcp",
            json=rpc("tools/list", modern_meta()),
            headers=modern_headers("tools/list"),
        )
    assert listed.status_code == 200
    assert len(listed.content) < 8_000, len(listed.content)


# --- the MCP Registry's ownership proof ----------------------------------------------------------

ED25519_KEY = "CmELkdW27Q+pySZRD1ezkXAG/SbeDhGWAjtuKKMKixg="  # 32 bytes, the docs' example


@pytest.mark.parametrize("enabled", [True, False])
async def test_the_registry_proof_is_a_plain_200_at_exactly_its_path(monkeypatch, enabled):
    monkeypatch.setenv("MCP_REGISTRY_PUBLIC_KEY", ED25519_KEY)
    async with serving(make_app(enabled=enabled)) as http:
        response = await http.get(
            "/.well-known/mcp-registry-auth",
            headers={"accept": "text/plain", "user-agent": "mcp-registry/1.0"},
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text.strip() == f"v=MCPv1; k=ed25519; p={ED25519_KEY}"
    assert len(response.content) <= 4096


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"MCP_REGISTRY_PUBLIC_KEY": "not base64!"},
        {"MCP_REGISTRY_PUBLIC_KEY": "c2hvcnQ="},  # decodes, but not 32 bytes
        {"MCP_REGISTRY_PUBLIC_KEY": ED25519_KEY, "MCP_REGISTRY_KEY_TYPE": "rsa"},
    ],
)
async def test_without_a_valid_public_key_the_proof_is_404(monkeypatch, env):
    monkeypatch.delenv("MCP_REGISTRY_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("MCP_REGISTRY_KEY_TYPE", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    async with serving(make_app()) as http:
        response = await http.get("/.well-known/mcp-registry-auth")
    assert response.status_code == 404
    assert "MCPv1" not in response.text


async def test_an_ecdsa_p384_key_is_named_as_such(monkeypatch):
    key = base64.b64encode(b"\x02" + b"\x11" * 48).decode()
    monkeypatch.setenv("MCP_REGISTRY_PUBLIC_KEY", key)
    monkeypatch.setenv("MCP_REGISTRY_KEY_TYPE", "ecdsap384")
    async with serving(make_app()) as http:
        response = await http.get("/.well-known/mcp-registry-auth")
    assert response.text.strip() == f"v=MCPv1; k=ecdsap384; p={key}"


# --- ChatGPT's domain verification -------------------------------------------------------------

OPENAI_TOKEN = "test-token-not-a-secret"  # a stand-in, not a real token


@pytest.mark.parametrize("enabled", [True, False])
async def test_the_openai_challenge_is_the_bare_token(monkeypatch, enabled):
    monkeypatch.setenv("OPENAI_APPS_CHALLENGE", f"  {OPENAI_TOKEN}\n")
    async with serving(make_app(enabled=enabled)) as http:
        response = await http.get("/.well-known/openai-apps-challenge")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == OPENAI_TOKEN


@pytest.mark.parametrize("value", [None, "", "short", '{"token": "abc12345"}', "two words here"])
async def test_without_a_token_the_challenge_is_404(monkeypatch, value):
    monkeypatch.delenv("OPENAI_APPS_CHALLENGE", raising=False)
    if value is not None:
        monkeypatch.setenv("OPENAI_APPS_CHALLENGE", value)
    async with serving(make_app()) as http:
        response = await http.get("/.well-known/openai-apps-challenge")
    assert response.status_code == 404
