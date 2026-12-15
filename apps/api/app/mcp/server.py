"""The MCP server: five read-only tools over makhzan's catalogue (docs/mcp.md).

Every tool reads through the API's own code, never the models directly: the
search reader (`app.search`) and the router coroutines, called with a session
of their own. That is what keeps a hidden shop (`listed = false`) as invisible
here as on the site, an archived listing out of the offers, and a product's
photo from a hidden shop unshown, with no second copy of those filters.

Tool and argument names are a public interface: agents are built against them,
so add, never rename.

Defaults follow the website's (apps/web/lib/results-query.ts): results are in
stock and recently checked unless asked otherwise, except within a shop whose
own data is out of date, where the site shows its products anyway; a product's
offers fold the out-of-stock and out-of-date ones (lib/product.ts
`splitOffers`). Each tool says which filters it applied, and takes the same
switches the site's chips are.
"""

from __future__ import annotations

import difflib
import logging
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import anyio
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from makhzan_schemas.contracts import ProductRead
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.domains import PROFILES
from makhzan_schemas.freshness import STALE_AFTER_DAYS
from makhzan_schemas.search import looks_like_identifier
from mcp.server import CacheHint, MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.types import CallToolResult, Icon, TextContent, ToolAnnotations
from mcp.types import Tool as MCPTool
from pydantic import BaseModel, Field, ValidationError

from app import search as search_backend
from app.client_ip import client_address, rate_limit_key
from app.mcp import shapes
from app.mcp.cache import PRODUCT_TTL, SEARCH_TTL, SHOPS_TTL, TAXONOMY_TTL, TTLCache
from app.mcp.ratelimit import Limiter, RateLimited
from app.routers import categories as categories_router
from app.routers import products as products_router
from app.routers import suppliers as suppliers_router

log = logging.getLogger(__name__)

VERSION = "1.0.1"

#: Input caps: an agent pages through a handful of results, it does not walk
#: the catalogue (robots.txt says ai-train=no; docs/mcp.md).
MAX_QUERY = 200
MAX_LIMIT = 25
MAX_OFFSET = 200
MAX_OFFERS = 30
#: Offers with details are several times longer: fewer of them per call.
MAX_DETAILED_OFFERS = 10
#: Seconds a search may take before the tool gives up on Meilisearch.
SEARCH_TIMEOUT = 5.0

DEPARTMENTS = tuple(sorted(PROFILES))
Department = Literal[DEPARTMENTS]  # type: ignore[valid-type]

SORTS = {
    "relevance": None,
    "price_asc": "price:asc",
    "price_desc": "price:desc",
    "most_shops": "supplier_count:desc",
    "recently_checked": "last_verified_at:desc",
}

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

INSTRUCTIONS = f"""\
makhzan is a directory of hardware sold by Egyptian shops: electronic components, \
tools, electrical, computer hardware and more. It does not sell anything, take \
orders or hold stock; buyers order from the shop.

Data: makhzan's crawler reads each shop's public catalogue, usually daily. Prices \
are in EGP as the shop lists them, and every product and offer carries \
last_verified_at. An offer not checked for over {STALE_AFTER_DAYS} days is \
marked stale.

Defaults are the website's: search returns new, in-stock, recently checked \
products, and get_product shows the offers the product page leads with. Each \
result says which filters were applied; condition=all, in_stock=false, fresh=false, \
include_out_of_stock and include_stale widen them.

Condition: every product and offer says new, used, refurbished or open_box. A \
product's offers share one condition, so a used price is never a new product's \
lowest; say when a price is for used stock.

Links: `url` is the makhzan page; an offer's `shop_url` is the product on the \
shop's own site, where it is bought. A price is the shop's, with its shop name \
and check date. Categories are named `department:slug` (list_categories).\
"""

READ_ONLY = dict(read_only_hint=True, destructive_hint=False, idempotent_hint=True)


def _annotations(title: str) -> ToolAnnotations:
    # openWorldHint false: the tools read makhzan's own database, never the web.
    return ToolAnnotations(title=title, open_world_hint=False, **READ_ONLY)


def _result(model: BaseModel) -> CallToolResult:
    """The structured result, and the same data as compact JSON text (the spec's
    backward-compatible form, and what most clients hand the model)."""
    return CallToolResult(
        content=[TextContent(type="text", text=model.model_dump_json(exclude_none=True))],
        structured_content=model.model_dump(mode="json"),
    )


def _client_key(ctx: Context) -> str | None:
    """Who is calling, for the limits; None in-process (no HTTP request)."""
    try:
        request = ctx.request_context.request
    except ValueError:
        return None
    if request is None or not hasattr(request, "headers"):
        return None
    return rate_limit_key(client_address(request))


def _user_agent(ctx: Context) -> str | None:
    try:
        request = ctx.request_context.request
    except ValueError:
        return None
    headers = getattr(request, "headers", None)
    return headers.get("user-agent", "")[:120] if headers is not None else None


def parse_product_id(value: str) -> uuid.UUID:
    """An id, or any makhzan product URL containing one."""
    match = _UUID.search(value or "")
    if match is None:
        raise ToolError(
            f"'{value[:80]}' is not a product id; ids come from search_products results."
        )
    return uuid.UUID(match.group(0))


#: A short hint for each argument, used when a value of the wrong kind is sent.
_ARG_HINTS = {
    "product_id": "the id from search_products results or a makhzan product URL",
    "category": "a ref like 'tools:measurement' from list_categories",
    "shop": "a shop slug from list_shops",
    "slug": "a shop slug from list_shops",
    "query": "text: a part number, name or brand",
}

_TYPE_WORDS = {
    "string_type": "text",
    "int_type": "a whole number",
    "int_parsing": "a whole number",
    "int_from_float": "a whole number",
    "float_type": "a number",
    "float_parsing": "a number",
    "bool_type": "true or false",
    "bool_parsing": "true or false",
}


def _bounds(prop: dict) -> tuple[Any, Any]:
    low = prop.get("minimum", prop.get("exclusiveMinimum"))
    high = prop.get("maximum", prop.get("exclusiveMaximum"))
    for option in prop.get("anyOf", []):
        low = option.get("minimum", low)
        high = option.get("maximum", high)
    return low, high


def _number(value: Any) -> str:
    return f"{value:,}".replace(",", "") if isinstance(value, int) else f"{value:g}"


def friendly_validation_error(error: ValidationError, schema: dict) -> str:
    """One plain sentence for a tool's rejected arguments, instead of Pydantic's dump."""
    props = schema.get("properties", {})
    parts = []
    for err in error.errors():
        field = ".".join(str(p) for p in err["loc"]) or "arguments"
        name = str(err["loc"][0]) if err["loc"] else field
        prop = props.get(name, {})
        kind, ctx = err["type"], err.get("ctx") or {}
        hint = _ARG_HINTS.get(name)
        if kind == "missing":
            parts.append(f"{field} is required" + (f": {hint}" if hint else ""))
        elif kind in {"less_than_equal", "greater_than_equal", "less_than", "greater_than"}:
            low, high = _bounds(prop)
            if low is not None and high is not None:
                parts.append(f"{field} must be between {_number(low)} and {_number(high)}")
            else:
                parts.append(f"{field} {err['msg'].lower().replace('input should', 'must')}")
        elif kind == "string_too_long":
            parts.append(f"{field} must be at most {ctx.get('max_length')} characters")
        elif kind == "string_too_short":
            parts.append(f"{field} must not be empty")
        elif kind == "string_pattern_mismatch":
            parts.append(f"{field} must be {hint}" if hint else f"{field} has a wrong format")
        elif kind in {"literal_error", "enum"}:
            options = [str(o) for o in _choices(prop)]
            parts.append(f"{field} must be one of: {', '.join(options)}")
        elif kind in _TYPE_WORDS:
            parts.append(f"{field} must be {hint or _TYPE_WORDS[kind]}")
        else:
            parts.append(f"{field} is not valid")
    return "; ".join(dict.fromkeys(parts)) + "."


def _choices(prop: dict) -> list:
    if "enum" in prop:
        return prop["enum"]
    for option in prop.get("anyOf", []):
        if "enum" in option:
            return option["enum"]
    return []


def _slim_schema(node: Any) -> Any:
    """A JSON schema without what an agent does not need: generated titles, and the
    `anyOf: [X, null]` of an optional argument (omitting it is how to say null)."""
    if not isinstance(node, dict):
        return node
    out = {k: v for k, v in node.items() if k != "title"}
    options = out.get("anyOf")
    if isinstance(options, list):
        kept = [o for o in options if o != {"type": "null"}]
        if len(kept) == 1:
            del out["anyOf"]
            out = {**kept[0], **out}
            if out.get("default") is None:
                out.pop("default", None)
    if "properties" in out:
        out["properties"] = {k: _slim_schema(v) for k, v in out["properties"].items()}
    for key in ("items", "additionalProperties"):
        if isinstance(out.get(key), dict):
            out[key] = _slim_schema(out[key])
    return {k: _slim_schema(v) if k == "anyOf" else v for k, v in out.items()}


#: What tools/list says about each result: an object. The full shape is in
#: app/mcp/shapes.py and every result is still validated against it before it
#: is sent; listing it cost about 17 KB of every agent's context.
OUTPUT_SCHEMA = {"type": "object"}


class MakhzanServer(MCPServer):
    """MCPServer with a compact tools/list and plain-sentence errors."""

    async def list_tools(self) -> list[MCPTool]:
        tools = await super().list_tools()
        return [
            tool.model_copy(
                update={
                    "input_schema": _slim_schema(tool.input_schema),
                    "output_schema": OUTPUT_SCHEMA if tool.output_schema else None,
                }
            )
            for tool in tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        try:
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError as exc:
            raise UnexpectedToolError(
                "makhzan could not answer this call; try again shortly."
            ) from exc.__cause__
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, ValidationError):
                tool = self._tool_manager.get_tool(name)
                schema = tool.parameters if tool is not None else {}
                raise ToolError(friendly_validation_error(cause, schema)) from None
            if isinstance(cause, ToolError):
                raise ToolError(str(cause)) from None
            raise


def create_server(*, site_url: str, limiter: Limiter, cache: TTLCache | None = None) -> MCPServer:
    links = shapes.Links(site_url)
    cache = cache or TTLCache()
    server = MakhzanServer(
        "makhzan",
        title="makhzan",
        description="Search hardware sold by Egyptian shops; compare prices and stock; link to buy.",
        instructions=INSTRUCTIONS,
        website_url=links.site,
        # The site's own icons, as server.json lists them for the registry.
        icons=[
            Icon(src=f"{links.site}/icon-512.png", mime_type="image/png", sizes=["512x512"]),
            Icon(src=f"{links.site}/icon.svg", mime_type="image/svg+xml", sizes=["any"]),
        ],
        version=VERSION,
        cache_hints={
            "tools/list": CacheHint(ttl_ms=86_400_000, scope="public"),
            "server/discover": CacheHint(ttl_ms=86_400_000, scope="public"),
        },
    )

    async def guarded(ctx: Context, tool: str, work: Any) -> Any:
        """Count the call against the limits, run it, and log it: the tool, how
        it ended, how long it took, the client's User-Agent. Never the address."""
        key = _client_key(ctx)
        started = time.monotonic()
        outcome = "ok"
        try:
            try:
                await limiter.check_tool(key)
                limiter.acquire(key)
            except RateLimited as exc:
                outcome = "limited"
                raise ToolError(str(exc)) from None
            try:
                return await work()
            except ToolError:
                outcome = "error"
                raise
            except Exception:
                outcome = "failed"
                raise
            finally:
                limiter.release(key)
        finally:
            log.info(
                "mcp tool=%s outcome=%s ms=%d agent=%r",
                tool,
                outcome,
                (time.monotonic() - started) * 1000,
                _user_agent(ctx),
            )

    # --- shared reads (cached) ---------------------------------------------------------------

    async def category_rows() -> list[dict]:
        async def produce() -> list[dict]:
            async with SessionLocal() as session:
                return await categories_router.list_categories(domain=None, session=session)

        return await cache.get_or_set(("categories",), TAXONOMY_TTL, produce)

    async def shop_profile(slug: str) -> dict:
        async def produce() -> dict:
            async with SessionLocal() as session:
                try:
                    return await suppliers_router.get_supplier(slug, session)
                except HTTPException as exc:
                    if exc.status_code == 404:
                        raise ToolError(
                            f"No shop '{slug}'; shop slugs come from list_shops."
                        ) from None
                    raise

        return await cache.get_or_set(("shop", slug), SHOPS_TTL, produce)

    async def check_category(ref: str) -> None:
        refs = [row["ref"] for row in await category_rows()]
        if ref in refs:
            return
        close = difflib.get_close_matches(ref, refs, n=3, cutoff=0.6)
        hint = f"; did you mean {' or '.join(repr(c) for c in close)}?" if close else ""
        raise ToolError(f"Unknown category '{ref}'{hint} Category refs come from list_categories.")

    async def run_search(query: str, **kwargs: Any) -> dict:
        def call() -> dict:
            return search_backend.search_products(query, **kwargs)

        try:
            with anyio.fail_after(SEARCH_TIMEOUT):
                return await run_in_threadpool(call)
        except TimeoutError:
            raise ToolError("Search timed out. Try again, or narrow the query.") from None

    # --- tools -------------------------------------------------------------------------------

    @server.tool(
        name="search_products",
        title="Search products",
        description=(
            "Search hardware sold by Egyptian shops by part number, name or brand: lowest "
            "price (EGP), shop count, stock, condition, last check, page URL. Defaults to new, "
            "in-stock, recently checked products, as the website does. get_product has each "
            "shop's offer."
        ),
        annotations=_annotations("Search products"),
    )
    async def search_products(
        ctx: Context,
        query: Annotated[
            str,
            Field(
                max_length=MAX_QUERY,
                description="Part number, name or brand; may be empty with a filter",
            ),
        ] = "",
        department: Annotated[
            Department | None,
            Field(description="Limit to one department"),
        ] = None,
        category: Annotated[
            str | None,
            Field(
                max_length=120,
                pattern=r"^[a-z0-9_-]+:[a-z0-9_-]+$",
                description="Ref `department:slug` from list_categories",
            ),
        ] = None,
        shop: Annotated[
            str | None,
            Field(
                max_length=120,
                pattern=r"^[A-Za-z0-9_-]+$",
                description="Shop slug from list_shops",
            ),
        ] = None,
        in_stock: Annotated[
            bool | None,
            Field(description="Default true; false includes out-of-stock products"),
        ] = None,
        fresh: Annotated[
            bool | None,
            Field(
                description=f"Checked within {STALE_AFTER_DAYS} days. Default true "
                "(false within a stale shop)"
            ),
        ] = None,
        condition: Annotated[
            shapes.ConditionFilter,
            Field(description="Default new; used, refurbished, open_box, or all of them"),
        ] = "new",
        min_price: Annotated[float | None, Field(ge=0, le=100_000_000, description="EGP")] = None,
        max_price: Annotated[float | None, Field(ge=0, le=100_000_000, description="EGP")] = None,
        min_shops: Annotated[
            int | None,
            Field(ge=1, le=50, description="Only products sold by at least this many shops"),
        ] = None,
        sort: Annotated[
            Literal["relevance", "price_asc", "price_desc", "most_shops", "recently_checked"],
            Field(
                description=(
                    "Result order; price sorts use each product's lowest price. Any sort "
                    "lists results matching every query word first, then the rest"
                )
            ),
        ] = "relevance",
        limit: Annotated[int, Field(ge=1, le=MAX_LIMIT, description="Results per page")] = 10,
        offset: Annotated[
            int, Field(ge=0, le=MAX_OFFSET, description="Results to skip, for the next page")
        ] = 0,
    ) -> Annotated[CallToolResult, shapes.SearchResult]:
        async def work() -> CallToolResult:
            q = query.strip()
            if not (q or category or department or shop):
                raise ToolError("Give a query, or a category, department or shop to browse.")
            if category:
                await check_category(category)
            shop_stale = False
            if shop:
                profile = await shop_profile(shop)
                shop_stale = not shapes.is_fresh(shapes.parse_time(profile.get("last_verified_at")))
            stock = True if in_stock is None else in_stock
            recent = (not shop_stale) if fresh is None else fresh
            lo, hi = min_price, max_price
            if lo is not None and hi is not None and lo > hi:
                lo, hi = hi, lo  # a reversed range is a slip (as the website reads it)
            args = dict(
                category=category,
                domain=department,
                min_price=lo,
                max_price=hi,
                min_suppliers=min_shops,
                shop=shop,
            )

            async def produce() -> shapes.SearchResult:
                raw = await run_search(
                    q,
                    **args,
                    in_stock=stock,
                    fresh=recent,
                    condition=condition,
                    sort=SORTS[sort],
                    limit=limit,
                    offset=offset,
                )
                hits = raw.get("hits", [])
                total = raw.get("estimatedTotalHits")
                end = offset + len(hits)
                more = total is not None and end < total
                note = None
                if more and end > MAX_OFFSET:
                    note = f"Paging stops at offset {MAX_OFFSET}; narrow the search instead."
                widen = [
                    f"{name}={value}"
                    for name, value, on in (
                        ("in_stock", "false", stock),
                        ("fresh", "false", recent),
                        ("condition", "all", condition == "new"),
                    )
                    if on
                ]
                if not hits and offset == 0 and widen:
                    wide = await run_search(
                        q,
                        **args,
                        in_stock=False,
                        fresh=False,
                        condition="all",
                        limit=1,
                        intent=False,
                    )
                    hidden = wide.get("estimatedTotalHits") or 0
                    if hidden:
                        note = (
                            f"{hidden} products match without the default filters: "
                            f"retry with {', '.join(widen[:-1])}"
                            f"{' and ' if len(widen) > 1 else ''}{widen[-1]}."
                        )
                return shapes.SearchResult(
                    query=q,
                    identifier_query=looks_like_identifier(q),
                    filters=shapes.SearchFilters(in_stock=stock, fresh=recent, condition=condition),
                    total=total,
                    offset=offset,
                    limit=limit,
                    next_offset=end if more and end <= MAX_OFFSET else None,
                    results=[shapes.search_hit(hit, links) for hit in hits],
                    note=note,
                )

            key = (
                "search",
                q,
                tuple(sorted(args.items())),
                stock,
                recent,
                condition,
                sort,
                limit,
                offset,
            )
            return _result(await cache.get_or_set(key, SEARCH_TTL, produce))

        return await guarded(ctx, "search_products", work)

    @server.tool(
        name="get_product",
        title="Get product offers",
        description=(
            "A product's offers, cheapest first: each shop's price (EGP), stock, last check "
            "and shop_url to buy. Out-of-stock and stale offers are hidden by default, as on "
            "the website; hidden_offers counts them."
        ),
        annotations=_annotations("Get product offers"),
    )
    async def get_product(
        ctx: Context,
        product_id: Annotated[
            str,
            Field(
                min_length=1,
                max_length=300,
                description="Id from search_products, or a makhzan product URL",
            ),
        ],
        max_offers: Annotated[
            int, Field(ge=1, le=MAX_OFFERS, description="Most offers to return, cheapest first")
        ] = 10,
        include_out_of_stock: Annotated[
            bool, Field(description="Also return offers that are out of stock")
        ] = False,
        include_stale: Annotated[
            bool,
            Field(description=f"Also return offers not checked for over {STALE_AFTER_DAYS} days"),
        ] = False,
        include_details: Annotated[
            bool,
            Field(
                description=f"Specs, datasheets, options, quantity prices; "
                f"max {MAX_DETAILED_OFFERS} offers"
            ),
        ] = False,
    ) -> Annotated[CallToolResult, shapes.Product]:
        async def work() -> CallToolResult:
            pid = parse_product_id(product_id)

            async def produce() -> tuple[ProductRead, str | None]:
                async with SessionLocal() as session:
                    try:
                        return await products_router.get_product(pid, session), None
                    except HTTPException as exc:
                        if exc.status_code != 404:
                            raise
                    # Merged into another product, or an id from before ids were
                    # permanent: follow it once, without recording a use.
                    found = await products_router.redirect_target(session, pid)
                    if found is not None:
                        try:
                            return await products_router.get_product(found[0], session), str(pid)
                        except HTTPException:
                            pass
                raise ToolError(
                    f"No product with id {pid}; ids come from search_products results."
                ) from None

            read, moved_from = await cache.get_or_set(("product", pid), PRODUCT_TTL, produce)
            return _result(
                shapes.product(
                    read,
                    links,
                    max_offers=min(max_offers, MAX_DETAILED_OFFERS)
                    if include_details
                    else max_offers,
                    include_out_of_stock=include_out_of_stock,
                    include_stale=include_stale,
                    include_details=include_details,
                    moved_from=moved_from,
                    now=datetime.now(UTC),
                )
            )

        return await guarded(ctx, "get_product", work)

    @server.tool(
        name="list_categories",
        title="List categories",
        description=(
            "Departments and categories with product counts: top level by default, one "
            "department's whole tree when given. A `ref` is search_products' `category`."
        ),
        annotations=_annotations("List categories"),
    )
    async def list_categories(
        ctx: Context,
        department: Annotated[
            Department | None,
            Field(description="One department's whole category tree; omit for every department"),
        ] = None,
    ) -> Annotated[CallToolResult, shapes.CategoryList]:
        async def work() -> CallToolResult:
            rows = await category_rows()
            return _result(_category_list(rows, department, links))

        return await guarded(ctx, "list_categories", work)

    @server.tool(
        name="list_shops",
        title="List shops",
        description=(
            "The shops listed, largest first: product and in-stock counts, departments, "
            "last check, website and page URL."
        ),
        annotations=_annotations("List shops"),
    )
    async def list_shops(ctx: Context) -> Annotated[CallToolResult, shapes.ShopList]:
        async def work() -> CallToolResult:
            async def produce() -> shapes.ShopList:
                async with SessionLocal() as session:
                    rows = await suppliers_router.list_suppliers(session)
                now = datetime.now(UTC)
                return shapes.ShopList(
                    shops=[shapes.shop_row(r, links, now) for r in rows if r["listing_count"] > 0]
                )

            return _result(await cache.get_or_set(("shops",), SHOPS_TTL, produce))

        return await guarded(ctx, "list_shops", work)

    @server.tool(
        name="get_shop",
        title="Get shop",
        description=(
            "One shop: phone, WhatsApp, email, address, map, hours, branches (with where "
            "each was published), top categories, counts and last check."
        ),
        annotations=_annotations("Get shop"),
    )
    async def get_shop(
        ctx: Context,
        slug: Annotated[
            str,
            Field(
                min_length=1,
                max_length=120,
                pattern=r"^[A-Za-z0-9_-]+$",
                description="Slug from list_shops or an offer",
            ),
        ],
    ) -> Annotated[CallToolResult, shapes.Shop]:
        async def work() -> CallToolResult:
            profile = await shop_profile(slug)
            return _result(shapes.shop(profile, links, datetime.now(UTC)))

        return await guarded(ctx, "get_shop", work)

    return server


def _category_list(
    rows: list[dict], department: str | None, links: shapes.Links
) -> shapes.CategoryList:
    """Counts rolled up the tree: a group's count is its products and its children's,
    which is what searching its ref finds (the index files a product under its leaf
    and every ancestor)."""
    children: dict[str | None, list[dict]] = {}
    for row in rows:
        children.setdefault(row["parent"], []).append(row)

    rolled: dict[str, int] = {}

    def total(row: dict) -> int:
        if row["ref"] not in rolled:
            rolled[row["ref"]] = row["count"] + sum(total(c) for c in children.get(row["ref"], []))
        return rolled[row["ref"]]

    for row in rows:
        total(row)

    departments = []
    for slug in DEPARTMENTS:
        tops = [r for r in rows if r["domain"] == slug and r["parent"] is None]
        count = sum(rolled[r["ref"]] for r in tops)
        if count:
            departments.append(
                shapes.Department(
                    slug=slug, name=PROFILES[slug].name_en, count=count, url=links.department(slug)
                )
            )
    departments.sort(key=lambda d: -d.count)

    if department is None:
        picked = [r for r in rows if r["parent"] is None]
        note = "Top-level categories only; pass `department` for one department's whole tree."
    else:
        picked = [r for r in rows if r["domain"] == department]
        note = None
    return shapes.CategoryList(
        department=department,
        departments=departments,
        categories=[
            shapes.CategoryRow(
                ref=r["ref"], name=r["name_en"], parent=r["parent"], count=rolled[r["ref"]]
            )
            for r in picked
            if rolled[r["ref"]] > 0
        ],
        note=note,
    )
