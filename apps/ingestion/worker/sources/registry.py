"""Adapter registry, built from the `sources` table.

Which suppliers exist, and how each is crawled, is data: one `Source` row per
source, seeded from `sources.toml` (see worker/sources/sync.py). The adapters
here hold no supplier knowledge of their own — `build_adapter` turns a row into
one by picking the class and passing the row's settings as constructor
arguments, so adding or disabling a source never requires a code change.

The pipeline looks adapters up by `source_id`. `load_adapters` rebuilds the
registry from the table each time it is called, so the daily refresh picks up a
changed row without a restart.
"""

from __future__ import annotations

import importlib
from decimal import Decimal
import logging

from makhzan_schemas.db import SessionLocal
from makhzan_schemas.domains.crosswalks import load_crosswalk, normalize_category_name
from makhzan_schemas.models import Source
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from makhzan_schemas.botauth import signature_agent_header

from worker.egress import IPV4, SITE_PREFIX, check_egress
from worker.identity import BROWSER, IDENTITIES, MAKHZANBOT, site_url
from worker.sources.base import SourceAdapter, SupplierInfo

log = logging.getLogger(__name__)

#: Adapter types usable by name. Anything else in `Source.adapter` is read as an
#: import path, which is how an adapter kept in another package is wired in.
BUILTIN_ADAPTERS = {
    "fixture": "worker.sources.fixture:FixtureAdapter",
    "locafy": "worker.sources.locafy:LocafyAdapter",
    "magento": "worker.sources.magento:MagentoAdapter",
    "odoo": "worker.sources.odoo:OdooAdapter",
    "opencart": "worker.sources.opencart:OpenCartAdapter",
    "shopify": "worker.sources.shopify:ShopifyAdapter",
    "wix": "worker.sources.wix:WixStoresAdapter",
    "woocommerce": "worker.sources.woocommerce:WooCommerceAdapter",
    "woocommerce_html": "worker.sources.woocommerce_html:WooCommerceHtmlAdapter",
}

_REGISTRY: dict[str, SourceAdapter] = {}


def adapter_class(adapter: str) -> type[SourceAdapter]:
    """Resolve a built-in adapter name or a "package.module:Class" path."""
    target = BUILTIN_ADAPTERS.get(adapter, adapter)
    module_name, sep, class_name = target.partition(":")
    if not sep:
        raise ValueError(
            f"unknown adapter {adapter!r}: expected one of {sorted(BUILTIN_ADAPTERS)} "
            "or an import path like 'package.module:Class'"
        )
    cls = getattr(importlib.import_module(module_name), class_name)
    if not (isinstance(cls, type) and issubclass(cls, SourceAdapter)):
        raise TypeError(f"{target} is not a SourceAdapter")
    return cls


def check_crosswalk_targets(name: str, categories: dict[str, tuple[str, str]]) -> None:
    """Refuse a crosswalk that points at a category this code's taxonomy lacks.

    `load_crosswalk` checks only the `domain:slug` form. A ref to a slug that
    doesn't exist (a typo, or a crosswalk deployed before the taxonomy change
    it relies on) built fine and then filed every listing under it as
    uncategorized, silently, with no drift report. Called from
    `build_adapter`, so the deploy's sync fails instead.
    """
    import makhzan_schemas.domains  # noqa: F401  (registers every profile)
    from makhzan_schemas.domains.base import PROFILES

    leaves: dict[str, set[str]] = {}
    unknown: dict[str, str] = {}
    for source_name, (domain, slug) in categories.items():
        if domain not in leaves:
            # Not get_profile: it falls back to the default domain, which
            # would hide a misspelled one.
            profile = PROFILES.get(domain)
            taxonomy = profile.taxonomy if profile else []
            leaves[domain] = {leaf for leaf, _en, _ar, parent in taxonomy if parent}
        if slug not in leaves[domain]:
            unknown[source_name] = f"{domain}:{slug}"
    if unknown:
        sample = ", ".join(f"{k!r} -> {v}" for k, v in list(unknown.items())[:5])
        raise ValueError(
            f"crosswalk {name!r} points at {len(unknown)} categories this code does not "
            f"have (deploy the taxonomy first?): {sample}"
        )


def build_adapter(source: Source) -> SourceAdapter:
    """Construct the adapter a Source row describes.

    `config` is passed through as keyword arguments, so a key the adapter does
    not accept is a TypeError here rather than a setting silently ignored. The
    one key resolved on the way is `crosswalk`, a file name, which becomes the
    `categories` table — and, for a source browsed by category, the
    `partition_keys` to sweep, and its `prefer` order: a tag-cloud source's
    constructor takes it, and a source that records the categories it saw a
    listing under gets it as `preferred_categories`.
    `identity` is read by the pipeline, never the adapter, and must name one
    of `worker.identity.IDENTITIES`; so is `egress`, one of
    `worker.egress.EGRESSES`.
    """
    options = dict(source.config or {})
    crosswalk = options.pop("crosswalk", None)
    identity = options.pop("identity", BROWSER)
    if identity not in IDENTITIES:
        raise ValueError(f"identity must be one of {IDENTITIES}, got {identity!r}")
    if identity == MAKHZANBOT:
        # Its User-Agent and Signature-Agent name the site: refuse it here, in
        # the deploy's sync step, rather than failing every daily run.
        try:
            signature_agent_header(site_url())
        except (RuntimeError, ValueError) as exc:
            raise ValueError(
                f"identity = 'makhzanbot' needs SITE_URL set to the public https:// origin: {exc}"
            ) from exc
    egress = check_egress(options.pop("egress", IPV4))
    if egress.startswith(SITE_PREFIX) and identity != MAKHZANBOT:
        # Owner, 2026-12-07: a shop read from another site's address is read as
        # makhzanbot, signed, never in browser headers.
        raise ValueError(f"egress = {egress!r} needs identity = 'makhzanbot', got {identity!r}")
    target_cycle_days = options.pop("target_cycle_days", None)
    if target_cycle_days is not None and (
        isinstance(target_cycle_days, bool)
        or not isinstance(target_cycle_days, int | float)
        or target_cycle_days <= 0
    ):
        raise ValueError(f"target_cycle_days must be a positive number, got {target_cycle_days!r}")
    if target_cycle_days is not None and options.get("max_pages_per_run") is None:
        # The target computes each run's budget; the ceiling is what keeps a
        # source that fell behind from being asked for its whole remaining
        # cycle in one run. Without one there is no upper bound at all.
        raise ValueError("target_cycle_days needs max_pages_per_run as its ceiling")
    skip_categories = options.pop("skip_categories", None)
    if skip_categories is not None and (
        not isinstance(skip_categories, list | tuple)
        or not all(isinstance(name, str) and name.strip() for name in skip_categories)
    ):
        raise ValueError(f"skip_categories must be a list of names, got {skip_categories!r}")
    skip_titles = options.pop("skip_titles", None)
    if skip_titles is not None and (
        not isinstance(skip_titles, list | tuple)
        or not all(isinstance(title, str) and title.strip() for title in skip_titles)
    ):
        raise ValueError(f"skip_titles must be a list of titles, got {skip_titles!r}")
    placeholder_prices = options.pop("placeholder_prices", None)
    if placeholder_prices is not None and (
        not isinstance(placeholder_prices, list | tuple)
        or any(
            isinstance(p, bool) or not isinstance(p, int | float) or p < 0
            for p in placeholder_prices
        )
    ):
        raise ValueError(
            f"placeholder_prices must be a list of amounts, got {placeholder_prices!r}"
        )
    max_requests = options.pop("max_requests_per_run", None)
    if max_requests is not None and (
        isinstance(max_requests, bool) or not isinstance(max_requests, int) or max_requests < 1
    ):
        raise ValueError(f"max_requests_per_run must be a positive integer, got {max_requests!r}")
    if crosswalk is not None:
        loaded = load_crosswalk(crosswalk)
        check_crosswalk_targets(
            crosswalk,
            {
                **loaded.categories,
                **{
                    f"{name} (title rule {i})": rule.target
                    for name, rules in loaded.title_rules.items()
                    for i, rule in enumerate(rules, 1)
                },
            },
        )
        options["categories"] = loaded.categories
        if loaded.partitions:
            options["partition_keys"] = loaded.partitions
        if loaded.prefer and not adapter_class(source.adapter).records_categories_seen:
            # Only a source that reads several tags per listing takes this; any
            # other adapter refuses the keyword, which is the right failure.
            # A source that records the categories it saw a listing under ranks
            # them with it too (set below, as the rule's step 4).
            options["prefer"] = loaded.prefer
    if source.base_url is not None:
        options["base_url"] = source.base_url
    adapter = adapter_class(source.adapter)(
        source_id=source.source_id,
        supplier=SupplierInfo(**source.supplier),
        enabled=source.enabled,
        **options,
    )
    if crosswalk is not None and loaded.prefer and adapter.records_categories_seen:
        # Read by `categories_seen.choose`, never by the adapter itself.
        adapter.preferred_categories = loaded.prefer
    if crosswalk is not None and loaded.title_rules:
        # Read by the pipeline (`refine_by_title`), never by the adapter itself.
        adapter.title_rules = {
            normalize_category_name(name): rules for name, rules in loaded.title_rules.items()
        }
    if crosswalk is not None and loaded.condition is not None:
        # Read by the pipeline (`condition_of`), never by the adapter itself.
        adapter.condition_rules = loaded.condition
    if crosswalk is not None and loaded.ignore:
        # Read only by the drift check, so set here rather than passed in:
        # every adapter has it, a bespoke one kept elsewhere included.
        adapter.ignored_categories = loaded.ignore
    if target_cycle_days is not None:
        # Read by the pipeline, never by the adapter: set rather than passed in.
        adapter.target_cycle_days = float(target_cycle_days)
    if skip_categories and not adapter.categories_on_every_pass:
        raise ValueError(
            f"skip_categories needs an adapter whose every pass names a product's"
            f" categories; {type(adapter).__name__} has passes that carry none"
        )
    if skip_categories:
        # Read by the pipeline, never by the adapter.
        adapter.skip_categories = frozenset(normalize_category_name(n) for n in skip_categories)
    if skip_titles:
        # Likewise.
        adapter.skip_titles = frozenset(normalize_category_name(t) for t in skip_titles)
    if placeholder_prices:
        adapter.placeholder_prices = frozenset(Decimal(str(p)) for p in placeholder_prices)
    if max_requests is not None:
        # Read by the pipeline (the run's request log), never by the adapter.
        if adapter.cycle_data_parts():
            # Reference data is fetched whole, outside the sweep's share: a
            # part bigger than the cap would be re-fetched, and cut off, daily.
            raise ValueError("max_requests_per_run is not supported with cycle data yet")
        details = getattr(adapter, "details", None)
        if details is not None and details.enabled:
            reserve = details.per_run * adapter.details_requests_each
            if reserve >= max_requests:
                raise ValueError(
                    f"max_requests_per_run ({max_requests}) leaves no list page beside"
                    f" the details stage's {reserve}"
                )
        adapter.max_requests_per_run = max_requests
    # Likewise: the pipeline sends the whole run as this identity.
    adapter.identity = identity
    # And over this egress (worker/egress.py).
    adapter.egress = egress
    return adapter


def register(adapter: SourceAdapter) -> SourceAdapter:
    if adapter.source_id in _REGISTRY:
        raise ValueError(f"duplicate source_id: {adapter.source_id}")
    _REGISTRY[adapter.source_id] = adapter
    return adapter


def get(source_id: str) -> SourceAdapter:
    return _REGISTRY[source_id]


def all_enabled() -> list[SourceAdapter]:
    return [a for a in _REGISTRY.values() if a.enabled]


async def load_adapters(session: AsyncSession | None = None) -> dict[str, str]:
    """Rebuild the registry from the `sources` table.

    Disabled sources are built too, so one can still be run by hand; the
    scheduler skips them via `all_enabled`. A row that fails to build is skipped
    and logged rather than taking every other source down with it, and returned
    as {source_id: error} so callers can report it. A source that is skipped
    simply has no run, and archiving is cycle-gated, so nothing is lost.
    """
    if session is None:
        async with SessionLocal() as own:
            return await load_adapters(own)

    rows = (await session.execute(select(Source).order_by(Source.source_id))).scalars().all()
    _REGISTRY.clear()
    errors: dict[str, str] = {}
    for row in rows:
        try:
            register(build_adapter(row))
        except Exception as exc:  # noqa: BLE001 — one bad row must not stop the rest
            errors[row.source_id] = f"{type(exc).__name__}: {exc}"
            log.error("source %s not loaded: %s", row.source_id, errors[row.source_id])
    if not rows:
        log.warning("the sources table is empty; run `python -m worker.sources.sync`")
    return errors
