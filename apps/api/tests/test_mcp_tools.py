"""The MCP server's five tools, called in-process through the SDK's client.

Real database, as the rest of the suite; only Meilisearch is faked
(`FakeSearch`), as in test_search_endpoint.py. Over HTTP: test_mcp_http.py.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from factories import make_category, make_listing, make_product, make_source, make_supplier
from makhzan_schemas.enums import StockSignal
from makhzan_schemas.models import Product
from mcp import Client
from mcp_support import FakeSearch, call, error_text, hit, make_server
from sqlalchemy import select

NOW = datetime.now(UTC)
RECENT = NOW - timedelta(days=2)
OLD = NOW - timedelta(days=60)


@pytest.fixture
def backend(monkeypatch):
    fake = FakeSearch()
    monkeypatch.setattr("app.search.search_products", fake)
    return fake


@pytest.fixture
def server():
    return make_server()


# --- the tool list ------------------------------------------------------------------------------


async def test_the_tools_are_annotated_read_only_and_listed_in_a_stable_order(server):
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert [t.name for t in tools] == [
        "search_products",
        "get_product",
        "list_categories",
        "list_shops",
        "get_shop",
    ]
    for tool in tools:
        assert len(tool.name) <= 64
        assert tool.title and tool.annotations.title
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.output_schema, tool.name
        assert tool.description
        assert "ctx" not in tool.input_schema.get("properties", {})


async def test_the_tool_list_stays_small(server):
    """Every agent loads tools/list before its first call: about 22 KB with full
    output schemas and generated titles, 4.4 KB without."""
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    listed = [t.model_dump(by_alias=True, exclude_none=True, mode="json") for t in tools]
    assert len(json.dumps(listed, separators=(",", ":"))) < 6_000
    for tool in listed:
        assert tool["outputSchema"] == {"type": "object"}
        assert "title" not in json.dumps(tool["inputSchema"])


async def test_the_server_describes_itself(server):
    async with Client(server) as client:
        assert "does not sell" in client.instructions
        assert client.server_info.name == "makhzan"


# --- search_products ----------------------------------------------------------------------------


async def test_search_applies_the_websites_defaults_and_says_so(server, backend):
    backend.results = [{"estimatedTotalHits": 37, "hits": [hit()]}]
    async with Client(server) as client:
        result = await call(client, "search_products", {"query": "LM358"})

    assert backend.calls[0] == {
        "query": "LM358",
        "category": None,
        "domain": None,
        "min_price": None,
        "max_price": None,
        "min_suppliers": None,
        "shop": None,
        "in_stock": True,
        "fresh": True,
        "condition": "all",
        "sort": None,
        "limit": 10,
        "offset": 0,
    }
    body = result.structured_content
    assert body["filters"] == {"in_stock": True, "fresh": True, "condition": "all"}
    assert body["identifier_query"] is True
    assert body["total"] == 37 and body["next_offset"] == 1
    [row] = body["results"]
    # The page's own address, slug and all, so the link does not redirect.
    assert row["url"] == (
        "https://makhzan.test/products/8f6a1f4e-1111-4a3b-9c1d-000000000001-lm358-dual-op-amp-dip-8"
        "?utm_source=mcp&utm_medium=ai-assistant"
    )
    assert row["category"] == {"ref": "electronics:ics", "name": "ICs"}
    assert row["cheapest_shop"] == "Shop A" and row["shops"] == 3
    assert row["last_verified_at"].startswith("2026-")
    # Compact: no photos, no index internals.
    assert "image" not in row and "supplier_slugs" not in row
    # The text is the same data, as compact JSON.
    assert json.loads(result.content[0].text)["results"][0]["id"] == row["id"]


async def test_search_filters_can_be_turned_off_and_arguments_map_to_the_api(server, backend):
    async with Client(server) as client:
        await call(
            client,
            "search_products",
            {
                "query": "multimeter",
                "department": "tools",
                "in_stock": False,
                "fresh": False,
                "min_price": 500,
                "max_price": 50,
                "min_shops": 2,
                "sort": "price_asc",
                "limit": 25,
                "offset": 25,
            },
        )
    call_ = backend.calls[0]
    assert call_["in_stock"] is False and call_["fresh"] is False
    assert call_["domain"] == "tools"
    assert (call_["min_price"], call_["max_price"]) == (50, 500)  # a reversed range is swapped
    assert call_["min_suppliers"] == 2
    assert call_["sort"] == "price:asc"
    assert (call_["limit"], call_["offset"]) == (25, 25)


async def test_within_a_shop_whose_data_is_old_stale_products_are_shown_by_default(
    server, backend, db
):
    stale = await make_supplier(db, slug="old-shop", name="Old")
    await make_listing(db, supplier=stale, last_verified_at=OLD)
    current = await make_supplier(db, slug="new-shop", name="New")
    await make_listing(db, supplier=current, last_verified_at=RECENT)
    backend.results = [{"estimatedTotalHits": 1, "hits": [hit()]}]

    async with Client(server) as client:
        old = await call(client, "search_products", {"shop": "old-shop"})
        new = await call(client, "search_products", {"shop": "new-shop"})
        pinned = await call(client, "search_products", {"shop": "old-shop", "fresh": True})

    assert old.structured_content["filters"] == {
        "in_stock": True,
        "fresh": False,
        "condition": "all",
    }
    assert new.structured_content["filters"] == {
        "in_stock": True,
        "fresh": True,
        "condition": "all",
    }
    assert pinned.structured_content["filters"]["fresh"] is True
    assert [c["shop"] for c in backend.calls] == ["old-shop", "new-shop", "old-shop"]


async def test_an_empty_search_says_how_many_the_defaults_hide(server, backend):
    backend.results = [
        {"estimatedTotalHits": 0, "hits": []},
        {"estimatedTotalHits": 4, "hits": [hit()]},
    ]
    async with Client(server) as client:
        result = await call(client, "search_products", {"query": "rare part"})
    assert "4 products match without the default filters" in result.structured_content["note"]
    assert backend.calls[1]["in_stock"] is False and backend.calls[1]["fresh"] is False
    # Only its count is read, so it skips the category intent's second query.
    assert backend.calls[1]["intent"] is False


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": "x" * 201},
        {"query": "lm358", "limit": 26},
        {"query": "lm358", "offset": 201},
        {"query": "lm358", "category": "ics"},  # a bare slug is ambiguous
        {"query": "lm358", "shop": 'a" OR 1'},
        {"query": "lm358", "department": "groceries"},
        {"query": "lm358", "sort": "random"},
        {},  # nothing to search for
    ],
)
async def test_search_refuses_bad_input(server, backend, arguments):
    async with Client(server) as client:
        result = await client.call_tool("search_products", arguments)
    assert result.is_error
    assert backend.calls == []


@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        ("search_products", {"query": "lm358", "limit": 26}, "limit must be between 1 and 25."),
        ("search_products", {"query": "lm358", "offset": -1}, "offset must be between 0 and 200."),
        (
            "search_products",
            {"query": "x" * 201},
            "query must be at most 200 characters.",
        ),
        (
            "search_products",
            {"query": "lm358", "category": "ics"},
            "category must be a ref like 'tools:measurement' from list_categories.",
        ),
        (
            "search_products",
            {"query": "lm358", "sort": "random"},
            "sort must be one of: relevance, price_asc, price_desc, most_shops, recently_checked.",
        ),
        (
            "search_products",
            {"query": "lm358", "limit": "many"},
            "limit must be a whole number.",
        ),
        (
            "search_products",
            {"query": "lm358", "min_price": 2e9},
            "min_price must be between 0 and 100000000.",
        ),
        (
            "get_product",
            {"product_id": 123},
            "product_id must be the id from search_products results or a makhzan product URL.",
        ),
        (
            "get_product",
            {},
            "product_id is required: the id from search_products results or a makhzan product URL.",
        ),
        (
            "get_product",
            {"product_id": "abc"},
            "'abc' is not a product id; ids come from search_products results.",
        ),
        (
            "get_product",
            {"product_id": "8f6a1f4e-1111-4a3b-9c1d-999999999999"},
            "No product with id 8f6a1f4e-1111-4a3b-9c1d-999999999999; ids come from "
            "search_products results.",
        ),
        ("get_shop", {"slug": "nope"}, "No shop 'nope'; shop slugs come from list_shops."),
        ("get_shop", {"slug": "a b"}, "slug must be a shop slug from list_shops."),
    ],
)
async def test_errors_are_one_plain_sentence(server, backend, tool, arguments, message):
    async with Client(server) as client:
        result = await client.call_tool(tool, arguments)
    assert error_text(result) == message


async def test_an_unknown_category_suggests_the_right_one(server, backend, db):
    await make_category(db, slug="measurement", domain="tools")
    async with Client(server) as client:
        result = await client.call_tool(
            "search_products", {"query": "caliper", "category": "tools:measurment"}
        )
    text = error_text(result)
    assert "tools:measurement" in text and "list_categories" in text


async def test_an_unknown_or_hidden_shop_is_an_error(server, backend, db):
    hidden = await make_supplier(db, slug="hidden-shop")
    await make_source(db, supplier=hidden, listed=False)
    async with Client(server) as client:
        for slug in ("no-such-shop", "hidden-shop"):
            result = await client.call_tool("search_products", {"query": "x", "shop": slug})
            assert "list_shops" in error_text(result)
    assert backend.calls == []


async def test_paging_stops_at_the_offset_cap(server, backend):
    backend.results = [{"estimatedTotalHits": 5000, "hits": [hit()] * 25}]
    async with Client(server) as client:
        result = await call(
            client, "search_products", {"query": "resistor", "limit": 25, "offset": 200}
        )
    assert result.structured_content["next_offset"] is None
    assert "narrow" in result.structured_content["note"]


async def test_a_search_at_its_largest_stays_within_the_size_budget(server, backend):
    long = "W" * 120
    backend.results = [
        {
            "estimatedTotalHits": 999,
            "hits": [
                hit(id=f"8f6a1f4e-1111-4a3b-9c1d-{i:012d}", title_en=long, title_ar="ع" * 120)
                for i in range(25)
            ],
        }
    ]
    async with Client(server) as client:
        result = await call(client, "search_products", {"query": "w", "limit": 25})
    assert len(result.content[0].text.encode()) < 24_000


# --- get_product --------------------------------------------------------------------------------


async def _product_with_offers(db):
    """Offers as the product page folds them: one listed, one out of stock, one
    stale, and one from a hidden shop that must never appear."""
    a = await make_supplier(db, slug="shop-a", name="Shop A", area="Bab El Louk")
    b = await make_supplier(db, slug="shop-b", name="Shop B")
    c = await make_supplier(db, slug="shop-c", name="Shop C")
    hidden = await make_supplier(db, slug="shop-h", name="Hidden")
    await make_source(db, supplier=hidden, listed=False)
    category = await make_category(db, slug="ics", name_en="ICs")
    product = await make_product(db, category=category, supplier_count=3, offer_count=3)
    listed = await make_listing(
        db,
        supplier=a,
        product=product,
        price="12.50",
        last_verified_at=RECENT,
        source_url="https://shop-a.test/lm358",
        attributes={"specs": {"Package": "DIP-8"}, "min_quantity": 5},
    )
    gone = await make_listing(
        db,
        supplier=b,
        product=product,
        price="9.00",
        stock_signal=StockSignal.OUT_OF_STOCK,
        last_verified_at=RECENT,
    )
    stale = await make_listing(db, supplier=c, product=product, price="8.00", last_verified_at=OLD)
    await make_listing(db, supplier=hidden, product=product, price="1.00", last_verified_at=RECENT)
    return product, listed, gone, stale


async def test_a_product_shows_the_offers_the_page_leads_with(server, db):
    product, listed, _, _ = await _product_with_offers(db)
    async with Client(server) as client:
        result = await call(client, "get_product", {"product_id": str(product.id)})

    body = result.structured_content
    assert body["url"] == (
        f"https://makhzan.test/products/{product.id}-lm358-op-amp"
        "?utm_source=mcp&utm_medium=ai-assistant"
    )
    assert body["category"] == {"ref": "electronics:ics", "name": "ICs"}
    assert body["filters"] == {"in_stock": True, "fresh": True}
    assert body["offer_count"] == 3
    assert body["hidden_offers"] == {"out_of_stock": 1, "stale": 1}
    [offer] = body["offers"]
    assert offer["shop"] == {
        "slug": "shop-a",
        "name": "Shop A",
        "area": "Bab El Louk",
        "governorate": None,
        "url": "https://makhzan.test/shops/shop-a?utm_source=mcp&utm_medium=ai-assistant",
    }
    # Tagged as the website tags it, with the medium that names an assistant.
    assert offer["shop_url"] == (
        "https://shop-a.test/lm358?ref=makhzan.merope.dev&utm_source=makhzan.merope.dev&utm_medium=ai-assistant&utm_campaign=makhzan"
    )
    assert offer["price"] == 12.5 and offer["price_note"] == "each, minimum order 5"
    assert offer["stock"] == "in_stock" and offer["stale"] is False
    assert offer["source"] == "makhzan"
    assert offer["details"] is None
    assert "include_out_of_stock" in body["note"]


async def test_folded_offers_can_be_asked_for_but_a_hidden_shop_never_appears(server, db):
    product, listed, gone, stale = await _product_with_offers(db)
    async with Client(server) as client:
        result = await call(
            client,
            "get_product",
            {
                "product_id": f"https://makhzan.test/products/{product.id}-lm358-op-amp",
                "include_out_of_stock": True,
                "include_stale": True,
                "include_details": True,
            },
        )
    body = result.structured_content
    shops = [o["shop"]["slug"] for o in body["offers"]]
    # Cheapest first, the API's order.
    assert shops == ["shop-c", "shop-b", "shop-a"]
    assert "shop-h" not in json.dumps(body)
    assert body["hidden_offers"] == {"out_of_stock": 0, "stale": 0}
    assert body["offers"][0]["stale"] is True
    assert body["offers"][2]["details"]["specs"] == {"Package": "DIP-8"}


async def test_a_merged_product_id_is_followed_without_recording_a_use(server, db):
    product, *_ = await _product_with_offers(db)
    old = await make_product(db)
    old.merged_into = product.id
    await db.commit()

    async with Client(server) as client:
        result = await call(client, "get_product", {"product_id": str(old.id)})
    assert result.structured_content["id"] == str(product.id)
    assert result.structured_content["moved_from"] == str(old.id)
    used = await db.scalar(select(Product.redirect_used_at).where(Product.id == old.id))
    assert used is None


@pytest.mark.parametrize("product_id", ["not-an-id", "8f6a1f4e-1111-4a3b-9c1d-999999999999"])
async def test_an_unknown_product_is_an_actionable_error(server, product_id):
    async with Client(server) as client:
        result = await client.call_tool("get_product", {"product_id": product_id})
    text = error_text(result)
    assert "search_products" in text


async def test_a_product_at_its_largest_stays_within_the_size_budget(server, db):
    product = await make_product(db)
    many = {f"Spec {i}": "v" * 60 for i in range(40)}
    for i in range(35):
        shop = await make_supplier(db, slug=f"shop-{i}", name=f"Shop {i}" * 5)
        await make_listing(
            db,
            supplier=shop,
            product=product,
            title_en="T" * 200,
            last_verified_at=RECENT,
            source_url=f"https://shop-{i}.test/" + "p" * 100,
            attributes={
                "specs": many,
                "variants": [{"title": f"Option {j}", "price": j} for j in range(20)],
                "compatible_with": [f"Model {j}" for j in range(30)],
            },
        )
    async with Client(server) as client:
        detailed = await call(
            client,
            "get_product",
            {"product_id": str(product.id), "max_offers": 30, "include_details": True},
        )
        plain = await call(client, "get_product", {"product_id": str(product.id), "max_offers": 30})
    assert len(detailed.structured_content["offers"]) == 10
    assert detailed.structured_content["offers"][0]["details"]["truncated"] is True
    assert len(plain.structured_content["offers"]) == 30
    # Under about 6k tokens; Claude Code warns from 10k.
    for result in (detailed, plain):
        assert len(result.content[0].text.encode()) < 24_000


# --- list_categories ----------------------------------------------------------------------------


async def test_categories_roll_counts_up_the_tree(server, db):
    components = await make_category(db, slug="components", name_en="Components")
    ics = await make_category(db, slug="ics", name_en="ICs", parent=components)
    empty = await make_category(db, slug="relays", name_en="Relays", parent=components)
    tools = await make_category(db, slug="measurement", domain="tools", name_en="Measurement")
    for category in (ics, ics, components, tools):
        await make_product(db, category=category, domain=category.domain)
    del empty

    async with Client(server) as client:
        top = (await call(client, "list_categories")).structured_content
        one = (
            await call(client, "list_categories", {"department": "electronics"})
        ).structured_content

    assert [(d["slug"], d["count"]) for d in top["departments"]] == [
        ("electronics", 3),
        ("tools", 1),
    ]
    assert top["departments"][0]["url"] == (
        "https://makhzan.test/departments/electronics?utm_source=mcp&utm_medium=ai-assistant"
    )
    assert {c["ref"]: c["count"] for c in top["categories"]} == {
        "electronics:components": 3,
        "tools:measurement": 1,
    }
    # The department's tree, empty categories left out.
    assert [(c["ref"], c["parent"], c["count"]) for c in one["categories"]] == [
        ("electronics:components", None, 3),
        ("electronics:ics", "electronics:components", 2),
    ]


# --- list_shops / get_shop ----------------------------------------------------------------------


async def test_shops_leave_out_hidden_and_empty_ones(server, db):
    a = await make_supplier(db, slug="shop-a", name="Shop A", website_url="https://shop-a.test")
    await make_listing(db, supplier=a, last_verified_at=RECENT)
    await make_supplier(db, slug="shop-empty", name="Empty")
    hidden = await make_supplier(db, slug="shop-h", name="Hidden")
    await make_source(db, supplier=hidden, listed=False)
    await make_listing(db, supplier=hidden, last_verified_at=RECENT)

    async with Client(server) as client:
        body = (await call(client, "list_shops")).structured_content
    [shop] = body["shops"]
    assert shop["website_url"] == (
        "https://shop-a.test?ref=makhzan.merope.dev&utm_source=makhzan.merope.dev&utm_medium=ai-assistant&utm_campaign=makhzan"
    )
    assert shop["slug"] == "shop-a"
    assert shop["listing_count"] == 1 and shop["in_stock_count"] == 1
    assert shop["stale"] is False
    assert shop["departments"] == [{"department": "electronics", "count": 1}]
    assert shop["url"] == "https://makhzan.test/shops/shop-a?utm_source=mcp&utm_medium=ai-assistant"


async def test_a_shop_profile_carries_its_contact_and_where_it_came_from(server, db):
    shop = await make_supplier(
        db,
        slug="shop-a",
        name="Shop A",
        phones=["+20225750000"],
        whatsapp="+201001234567",
        address="12 Example St",
        contact_sources=[
            {
                "url": "https://shop-a.test/contact",
                "checked_on": "2026-11-01",
                "fields": ["phones", "whatsapp", "address"],
            }
        ],
    )
    category = await make_category(db, slug="ics", name_en="ICs")
    await make_listing(db, supplier=shop, category=category, last_verified_at=OLD)

    async with Client(server) as client:
        body = (await call(client, "get_shop", {"slug": "shop-a"})).structured_content
        missing = await client.call_tool("get_shop", {"slug": "nope"})

    assert body["contact"]["phones"] == ["+20225750000"]
    assert body["contact"]["whatsapp"] == "+201001234567"
    # Where the details were published is a way to reach the shop: untagged, as on the site.
    assert body["contact"]["sources"][0]["url"] == "https://shop-a.test/contact"
    assert body["top_categories"] == [{"ref": "electronics:ics", "name": "ICs", "count": 1}]
    assert body["stale"] is True
    assert "list_shops" in error_text(missing)


async def test_a_hidden_shop_has_no_profile(server, db):
    hidden = await make_supplier(db, slug="shop-h", phones=["+20225750000"])
    await make_source(db, supplier=hidden, listed=False)
    async with Client(server) as client:
        result = await client.call_tool("get_shop", {"slug": "shop-h"})
    assert result.is_error and "+20225750000" not in error_text(result)


# --- the registry entry -------------------------------------------------------------------------


def test_the_registry_entry_matches_the_server():
    """app/mcp/server.json, for the official MCP Registry (published:
    docs/mcp.md). Its schema's limits that have bitten: a 100-character
    description, one slash in the name."""
    from pathlib import Path

    from app.mcp.main import DEFAULT_SITE_URL, PATH
    from app.mcp.server import VERSION

    entry = json.loads((Path(__file__).parents[1] / "app/mcp/server.json").read_text())
    assert entry["version"] == VERSION
    assert entry["remotes"] == [{"type": "streamable-http", "url": DEFAULT_SITE_URL + PATH}]
    assert entry["name"].count("/") == 1 and entry["name"].startswith("dev.merope.makhzan/")
    assert len(entry["description"]) <= 100 and len(entry["title"]) <= 100


async def test_the_chatgpt_plugin_matches_the_server(server):
    """app/mcp/chatgpt-plugin/, the ChatGPT plugin submission (docs/mcp.md): the
    server it names, no sign-in, every tool its test cases trigger, and the
    portal's limits on the listing's fields."""
    from pathlib import Path

    from app.mcp.main import DEFAULT_SITE_URL, PATH
    from app.mcp.server import VERSION

    root = Path(__file__).parents[1] / "app/mcp/chatgpt-plugin"
    plugin = json.loads((root / "plugin.json").read_text())
    servers = json.loads((root / "mcp.json").read_text())["mcpServers"]
    assert plugin["version"] == VERSION
    assert list(servers.values()) == [
        {
            "type": "streamable-http",
            "url": DEFAULT_SITE_URL + PATH,
            "extensions": {"com.openai": {"auth": {"type": "none"}}},
        }
    ]
    openai = plugin["extensions"]["com.openai"]
    face = openai["interface"]
    assert len(face["displayName"]) <= 30 and len(face["shortDescription"]) <= 30
    assert len(face["longDescription"]) <= 4000 and len(plugin["description"]) <= 4000
    assert all(len(p) <= 128 for p in face["defaultPrompt"]) and len(face["defaultPrompt"]) <= 3
    assert (root / face["logo"]).is_file()
    for field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        assert face[field].startswith(DEFAULT_SITE_URL), field
    cases = openai["review"]["test_cases"]
    assert len(cases["positive"]) >= 5 and len(cases["negative"]) >= 3
    async with Client(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
    for case in cases["positive"]:
        # One string, the tools comma-separated: the portal refuses a list.
        assert isinstance(case["tools_triggered"], str), case["prompt"]
        assert set(case["tools_triggered"].split(", ")) <= tools, case["prompt"]
        assert case["expected_behavior"]


@pytest.mark.parametrize(
    ("url", "tagged"),
    [
        (
            "https://shop-a.test/p?id=12&variant=3#specs",
            "https://shop-a.test/p?id=12&variant=3&ref=makhzan.merope.dev"
            "&utm_source=makhzan.merope.dev&utm_medium=ai-assistant&utm_campaign=makhzan#specs",
        ),
        (
            "https://shop-a.test/p?utm_source=facebook&ref=x",
            "https://shop-a.test/p?ref=makhzan.merope.dev&utm_source=makhzan.merope.dev&utm_medium=ai-assistant&utm_campaign=makhzan",
        ),
        ("not a url", "not a url"),
        ("mailto:sales@shop-a.test", "mailto:sales@shop-a.test"),
        (None, None),
    ],
)
def test_links_to_shops_carry_our_tags(url, tagged):
    from app.mcp.shapes import shop_link

    assert shop_link(url) == tagged


# --- product addresses: the page's own, as apps/web/lib/routes.ts builds them -------------------

UUID = "0b9e6d1c-3f2a-4b5c-8d7e-1f2a3b4c5d6e"


@pytest.mark.parametrize(
    ("title", "slug"),
    [  # apps/web/tests/routes.test.ts's cases: the two slugify must agree
        ("MG90S Metal Gear Servo (180°)", "mg90s-metal-gear-servo-180"),
        ("Résistance 10kΩ ±5%", "resistance-10k-5"),
        ("فلتر زيت", ""),
        (None, ""),
    ],
)
def test_slugify_matches_the_website(title, slug):
    from app.mcp.shapes import slugify

    assert slugify(title) == slug


def test_a_long_title_is_cut_at_a_word():
    from app.mcp.shapes import MAX_SLUG, slugify

    slug = slugify("word " * 40)
    assert len(slug) <= MAX_SLUG and slug.endswith("-word")


def test_product_links_are_the_pages_own_address():
    from app.mcp.shapes import Links

    links = Links("https://makhzan.example")
    tags = "?utm_source=mcp&utm_medium=ai-assistant"
    assert (
        links.product(UUID, "Transformer 3A")
        == f"https://makhzan.example/products/{UUID}-transformer-3a{tags}"
    )
    assert links.product(UUID, "فلتر") == f"https://makhzan.example/products/{UUID}{tags}"
    assert links.product(UUID) == f"https://makhzan.example/products/{UUID}{tags}"
    assert (
        links.product("p-multi", "ESP32 Board") == f"https://makhzan.example/products/p-multi{tags}"
    )


def test_links_to_our_own_pages_are_tagged_for_our_analytics():
    """Umami counts the visits assistants send: "mcp / ai-assistant"."""
    from app.mcp.server import parse_product_id
    from app.mcp.shapes import Links

    links = Links("https://makhzan.example/")
    tags = "?utm_source=mcp&utm_medium=ai-assistant"
    assert links.shop("ram-electronics") == f"https://makhzan.example/shops/ram-electronics{tags}"
    assert links.department("tools") == f"https://makhzan.example/departments/tools{tags}"
    assert (
        links.category("tools:measurement")
        == f"https://makhzan.example/departments/tools/measurement{tags}"
    )
    # A tagged link handed back to get_product still names its product.
    assert str(parse_product_id(links.product(UUID, "Transformer 3A"))) == UUID


async def test_search_shows_every_condition_unless_asked_and_marks_what_is_not_new(server, backend):
    backend.results = [{"estimatedTotalHits": 1, "hits": [hit(condition="used")]}]
    async with Client(server) as client:
        default = await call(client, "search_products", {"query": "rtx 3060"})
        new = await call(client, "search_products", {"query": "rtx 3060", "condition": "new"})

    assert [c["condition"] for c in backend.calls] == ["all", "new"]
    assert default.structured_content["filters"]["condition"] == "all"
    assert new.structured_content["filters"]["condition"] == "new"
    [row] = default.structured_content["results"]
    assert row["condition"] == "used"


async def test_an_empty_search_for_one_condition_counts_only_that_condition(server, backend):
    """The note's count is what its retry would find, so it keeps the condition."""
    backend.results = [
        {"estimatedTotalHits": 0, "hits": []},
        {"estimatedTotalHits": 2, "hits": [hit(condition="used")]},
    ]
    async with Client(server) as client:
        await call(client, "search_products", {"query": "rare part", "condition": "used"})
    assert [c["condition"] for c in backend.calls] == ["used", "used"]
