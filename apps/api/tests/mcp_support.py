"""Shared pieces of the MCP tests (test_mcp_*.py)."""

from __future__ import annotations

from app.mcp import shapes
from app.mcp.ratelimit import Limiter, Limits, MemoryCounter
from app.mcp.server import create_server

SITE = "https://makhzan.test"


class FakeSearch:
    """Stands in for app.search.search_products, recording how it was called.

    `results` answers in turn; the last one repeats."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.results: list[dict] = [{"estimatedTotalHits": 0, "hits": []}]

    def __call__(self, query: str, **kwargs) -> dict:
        self.calls.append({"query": query, **kwargs})
        return self.results[min(len(self.calls), len(self.results)) - 1]


def hit(**overrides) -> dict:
    """A search document as the index returns it (DISPLAYED_ATTRIBUTES)."""
    doc = {
        "id": "8f6a1f4e-1111-4a3b-9c1d-000000000001",
        "domain": "electronics",
        "part_number": "LM358",
        "title_en": "LM358 Dual Op-Amp DIP-8",
        "title_ar": None,
        "brand": "TI",
        "category_slug": "ics",
        "category_ref": "electronics:ics",
        "category_refs": ["electronics:components", "electronics:ics"],
        "category_name": "ICs",
        "supplier_name": "Shop A",
        "supplier_count": 3,
        "supplier_slugs": ["shop-a", "shop-b", "shop-c"],
        "offer_count": 3,
        "min_price": 8.0,
        "max_price": 15.0,
        "min_price_offer_id": "8f6a1f4e-2222-4a3b-9c1d-000000000001",
        "min_price_shop": {"slug": "shop-a", "name": "Shop A"},
        "min_price_option": None,
        "min_price_quantity": None,
        "price_each": False,
        "on_request_count": 0,
        "price_on_request": None,
        "currency": "EGP",
        "in_stock": True,
        "image": "https://shop-a.test/lm358.jpg",
        "image_shop": {"slug": "shop-a", "name": "Shop A"},
        "last_verified_at": 1_796_000_000,
    }
    doc.update(overrides)
    return doc


def memory_limiter(**limits) -> Limiter:
    return Limiter(MemoryCounter(), Limits(**limits))


def make_server(**limits):
    return create_server(site_url=SITE, limiter=memory_limiter(**limits))


#: The full shape of each tool's result (tools/list advertises only "an object").
MODELS = {
    "search_products": shapes.SearchResult,
    "get_product": shapes.Product,
    "list_categories": shapes.CategoryList,
    "list_shops": shapes.ShopList,
    "get_shop": shapes.Shop,
}


async def call(client, name: str, arguments: dict | None = None):
    """Call a tool; check a successful result against its full output model."""
    result = await client.call_tool(name, arguments or {})
    if not result.is_error:
        MODELS[name].model_validate(result.structured_content)
    return result


def error_text(result) -> str:
    assert result.is_error, result
    return result.content[0].text
