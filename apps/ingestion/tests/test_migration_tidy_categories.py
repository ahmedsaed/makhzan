"""Migration 4c2d7a542167 (the category tidy-up) moves listings and products off
the retired leaves, renames and regroups the survivors, and deletes the retired
rows, leaving the table exactly as the profiles' seed would write it.

Runs alembic itself (in a subprocess, so its env.py reads its own
DATABASE_URL) against a scratch database of its own, created and dropped
here, as test_migration_ai_review.py does.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import subprocess
import sys
import uuid
from pathlib import Path

import asyncpg
from makhzan_schemas.domains import PROFILES

_PREFIX, _, TEST_DATABASE_NAME = os.environ["DATABASE_URL"].rpartition("/")

SCHEMAS = Path(__file__).resolve().parents[3] / "packages" / "schemas"
BEFORE, AFTER = "9c4e2a7b1f60", "4c2d7a542167"


def _migration():
    path = next((SCHEMAS / "migrations" / "versions").glob(f"{AFTER}_*.py"))
    spec = importlib.util.spec_from_file_location("tidy_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _migration()


async def _admin(statement: str) -> None:
    dsn = _PREFIX.replace("postgresql+asyncpg://", "postgresql://") + "/postgres"
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(statement)
    finally:
        await conn.close()


def _alembic(url: str, *args: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(SCHEMAS / "alembic.ini"), *args],
        cwd=SCHEMAS,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
        capture_output=True,
    )


def _profiles_tree() -> dict[tuple[str, str], tuple[str, str, str | None]]:
    return {
        (p.slug, slug): (en, ar, parent)
        for p in PROFILES.values()
        for slug, en, ar, parent in p.taxonomy
    }


def test_the_migration_agrees_with_the_profiles():
    tree = _profiles_tree()
    for domain, old, new in MIGRATION.MERGED_LEAVES:
        assert (domain, old) not in tree, f"{domain}:{old} is still in its profile"
        assert (domain, new) in tree, f"{domain}:{new} is not in its profile"
    for domain, group, into in MIGRATION.RETIRED_GROUPS:
        assert (domain, group) not in tree
        assert tree[(domain, into)][2] is None, f"{domain}:{into} is not a group"
    for domain, slug, en, ar, parent in MIGRATION.SURVIVORS:
        assert tree[(domain, slug)] == (en, ar, parent), f"{domain}:{slug}"


async def _seed_old_tree(conn: asyncpg.Connection) -> dict[tuple[str, str], uuid.UUID]:
    """The categories as the previous profiles seeded them: today's tree plus
    every retired row, each retired leaf under its old group."""
    tree = {k: (en, ar, parent) for k, (en, ar, parent) in _profiles_tree().items()}
    old_parent = {
        ("automotive", "alignment"): "vehicle-diagnostics",
        ("automotive", "body-shop"): "vehicle-service",
        ("automotive", "vehicle-cleaning"): "vehicle-service",
        ("seals-bearings", "gaskets"): "sealing",
        ("seals-bearings", "sealing-tape"): "sealing-materials",
    }
    for domain, group, _ in MIGRATION.RETIRED_GROUPS:
        tree[(domain, group)] = (group.title(), None, None)
    for domain, old, new in MIGRATION.MERGED_LEAVES:
        tree[(domain, old)] = (
            old.title(),
            None,
            old_parent.get((domain, old), tree[(domain, new)][2]),
        )
    # The survivors under their old names and groups.
    tree[("automotive", "oil-service")] = ("Oil & Fluid Service", None, "vehicle-service")
    tree[("seals-bearings", "ptfe-stock")] = ("PTFE Sheet & Rod", None, "sealing-materials")
    ids = {k: uuid.uuid4() for k in tree}
    for (domain, slug), (en, ar, parent) in tree.items():
        await conn.execute(
            "INSERT INTO categories (id, domain, slug, name_en, name_ar, path, position) "
            "VALUES ($1, $2, $3, $4, $5, $6, 0)",
            ids[(domain, slug)], domain, slug, en, ar, f"/{slug}",
        )  # fmt: skip
    for (domain, slug), (_, _, parent) in tree.items():
        if parent:
            await conn.execute(
                "UPDATE categories SET parent_id = $1, path = $2 WHERE id = $3",
                ids[(domain, parent)], f"/{parent}/{slug}", ids[(domain, slug)],
            )  # fmt: skip
    return ids


async def _listing(conn, supplier: uuid.UUID, category: uuid.UUID, domain: str) -> uuid.UUID:
    product = uuid.uuid4()
    await conn.execute(
        "INSERT INTO products (id, group_key, domain, currency, in_stock, offer_count, "
        "supplier_count, category_id) VALUES ($1, $2, $3, 'EGP', true, 1, 1, $4)",
        product, f"single:{product}", domain, category,
    )  # fmt: skip
    listing = uuid.uuid4()
    await conn.execute(
        "INSERT INTO listings (id, supplier_id, category_id, product_id, domain, source, "
        "source_type, status, stock_signal, currency, confidence, attributes, images) "
        "VALUES ($1, $2, $3, $4, $5, 'test', 'SCRAPED', 'ACTIVE', 'IN_STOCK', 'EGP', 1.0, "
        "'{}', '[]')",
        listing, supplier, category, product, domain,
    )  # fmt: skip
    return listing


async def test_the_upgrade_moves_listings_and_deletes_the_retired_rows():
    name = f"{TEST_DATABASE_NAME}_tidy"[:63]
    url = f"{_PREFIX}/{name}"
    dsn = url.replace("postgresql+asyncpg://", "postgresql://")
    await _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    await _admin(f'CREATE DATABASE "{name}"')
    try:
        await asyncio.to_thread(_alembic, url, "upgrade", BEFORE)
        conn = await asyncpg.connect(dsn)
        try:
            ids = await _seed_old_tree(conn)
            supplier = uuid.uuid4()
            await conn.execute(
                "INSERT INTO suppliers (id, slug, name, source_type, status, domain, is_active) "
                "VALUES ($1, 'shop', 'Shop', 'SCRAPED', 'UNVERIFIED', 'automotive', true)",
                supplier,
            )
            on_retired = {
                (domain, old): await _listing(conn, supplier, ids[(domain, old)], domain)
                for domain, old, _ in MIGRATION.MERGED_LEAVES
            }
            on_survivor = await _listing(
                conn, supplier, ids[("automotive", "wiper-blades")], "automotive"
            )
        finally:
            await conn.close()

        await asyncio.to_thread(_alembic, url, "upgrade", AFTER)

        conn = await asyncpg.connect(dsn)
        try:
            rows = await conn.fetch(
                "SELECT c.domain, c.slug, c.name_en, c.name_ar, p.slug AS parent, c.path "
                "FROM categories c LEFT JOIN categories p ON p.id = c.parent_id"
            )
            tree = {(r["domain"], r["slug"]): r for r in rows}
            # Exactly the profiles' tree: what the next seed would write, so it
            # changes nothing.
            assert {
                k: (r["name_en"], r["name_ar"], r["parent"]) for k, r in tree.items()
            } == _profiles_tree()
            for (domain, slug), r in tree.items():
                assert r["path"] == (f"/{r['parent']}/{slug}" if r["parent"] else f"/{slug}")
            # A survivor kept its row, so its id (and every listing on it) stayed.
            assert (
                await conn.fetchval(
                    "SELECT id FROM categories WHERE domain = 'automotive' AND slug = 'oil-service'"
                )
                == ids[("automotive", "oil-service")]
            )
            merged_into = {(d, old): new for d, old, new in MIGRATION.MERGED_LEAVES}
            for key, listing in on_retired.items():
                row = await conn.fetchrow(
                    "SELECT c.domain, c.slug, pc.slug AS product_slug FROM listings l "
                    "JOIN categories c ON c.id = l.category_id "
                    "JOIN products p ON p.id = l.product_id "
                    "JOIN categories pc ON pc.id = p.category_id WHERE l.id = $1",
                    listing,
                )
                assert (row["domain"], row["slug"]) == (key[0], merged_into[key])
                assert row["product_slug"] == merged_into[key]
            assert (
                await conn.fetchval(
                    "SELECT c.slug FROM listings l JOIN categories c ON c.id = l.category_id "
                    "WHERE l.id = $1",
                    on_survivor,
                )
                == "wiper-blades"
            )
        finally:
            await conn.close()

        await asyncio.to_thread(_alembic, url, "downgrade", BEFORE)  # changes nothing
        await asyncio.to_thread(_alembic, url, "upgrade", AFTER)  # and back, as a no-op
    finally:
        await _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
