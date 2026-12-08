"""/home/changes and /home/shelves: the homepage's product rows (app/home.py).

Each rule is pinned by a pair: the case it lets in beside the near miss it keeps
out (a 3% drop, a one-day outage, a shop's first crawl, a re-created listing).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from app import home
from factories import make_category, make_listing, make_product, make_source, make_supplier
from makhzan_schemas.enums import ListingStatus, ProductEventKind, StockSignal
from makhzan_schemas.models import PriceObservation, ProductEvent
from makhzan_schemas.search import DISPLAYED_ATTRIBUTES


@pytest.fixture(autouse=True)
def _no_cache():
    home.clear_cache()
    yield
    home.clear_cache()


def _ago(days: float) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


async def _observe(db, listing, days_ago, price, *, in_stock=True, available=True):
    db.add(
        PriceObservation(
            listing_id=listing.id,
            observed_at=_ago(days_ago),
            price=None if price is None else Decimal(price),
            currency="EGP",
            stock_signal=StockSignal.IN_STOCK if in_stock else StockSignal.OUT_OF_STOCK,
            in_stock=in_stock and available,
            available=available,
        )
    )
    await db.commit()


async def _offer(db, shop, *, price="10.00", first_seen=60, product=None, title=None, **kw):
    """A shown product with one in-stock offer from `shop`, first seen `first_seen` days ago."""
    if product is None:
        product = await make_product(
            db,
            title_en=title or f"Part {uuid.uuid4().hex[:6]}",
            min_price=price,
            max_price=price,
            last_verified_at=_ago(1),
            supplier_name=shop.name,
            min_price_supplier=shop,
        )
    listing = await make_listing(
        db,
        supplier=shop,
        product=product,
        price=price,
        title_en=title or product.title_en,
        source_url=f"https://{shop.slug}.test/{uuid.uuid4().hex}",
        last_verified_at=_ago(1),
        **kw,
    )
    listing.first_seen_at = _ago(first_seen)
    if product.min_price_listing_id is None:
        product.min_price_listing_id = listing.id
    await db.commit()
    return product, listing


async def _shop(db, slug, *, established=True):
    """A shop whose first crawl is long past (an old, archived listing says so)."""
    shop = await make_supplier(db, slug=slug, name=slug.title())
    if established:
        old = await make_listing(
            db,
            supplier=shop,
            title_en=f"{slug} old stock",
            source_url=f"https://{slug}.test/old",
            status=ListingStatus.ARCHIVED,
        )
        old.first_seen_at = _ago(120)
        await db.commit()
    return shop


async def _changes(client, kind, limit=12):
    response = await client.get("/home/changes", params={"kind": kind, "limit": limit})
    assert response.status_code == 200
    return response.json()


async def _ids(client, kind, limit=12):
    return [hit["id"] for hit in (await _changes(client, kind, limit))["hits"]]


# --------------------------------------------------------------------------- #
# Lower prices
# --------------------------------------------------------------------------- #


async def test_a_drop_of_five_percent_and_a_pound_is_shown(client, db):
    shop = await _shop(db, "shop-a")
    dropped, listing = await _offer(db, shop, price="80.00")
    await _observe(db, listing, 20, "100.00")
    await _observe(db, listing, 2, "80.00")
    small, listing = await _offer(db, shop, price="97.00")
    await _observe(db, listing, 20, "100.00")
    await _observe(db, listing, 2, "97.00")  # 3%
    cheap, listing = await _offer(db, shop, price="0.58")
    await _observe(db, listing, 20, "0.59")
    await _observe(db, listing, 2, "0.58")  # under a pound
    old, listing = await _offer(db, shop, price="50.00")
    await _observe(db, listing, 30, "100.00")
    await _observe(db, listing, 10, "50.00")  # before the week

    assert await _ids(client, "price_drop") == [str(dropped.id)]


async def test_a_cheaper_shop_joining_is_not_a_price_drop(client, db):
    """The lowest price fell, but no offer's price did."""
    a, b = await _shop(db, "shop-a"), await _shop(db, "shop-b")
    product, dear = await _offer(db, a, price="100.00")
    await _observe(db, dear, 20, "100.00")
    _, cheap = await _offer(db, b, price="60.00", product=product, first_seen=2)
    await _observe(db, cheap, 2, "60.00")
    product.min_price = Decimal("60.00")
    product.min_price_listing_id = cheap.id
    await db.commit()

    assert await _ids(client, "price_drop") == []


async def test_a_drop_is_measured_against_the_products_lowest_price(client, db):
    """One shop cutting 100 to 90 while another sells at 85 lowers nothing."""
    a, b = await _shop(db, "shop-a"), await _shop(db, "shop-b")
    product, cut = await _offer(db, a, price="90.00")
    await _observe(db, cut, 20, "100.00")
    await _observe(db, cut, 2, "90.00")
    _, other = await _offer(db, b, price="85.00", product=product)
    await _observe(db, other, 20, "85.00")
    product.min_price = Decimal("85.00")
    product.min_price_listing_id = other.id
    await db.commit()

    assert await _ids(client, "price_drop") == []


# --------------------------------------------------------------------------- #
# Back in stock
# --------------------------------------------------------------------------- #


async def test_back_after_three_days_out_is_shown_a_one_day_flicker_is_not(client, db):
    shop = await _shop(db, "shop-a")
    back, listing = await _offer(db, shop)
    await _observe(db, listing, 30, "10.00")
    await _observe(db, listing, 8, "10.00", in_stock=False)
    await _observe(db, listing, 2, "10.00")
    flicker, listing = await _offer(db, shop)
    await _observe(db, listing, 30, "10.00")
    await _observe(db, listing, 3, "10.00", in_stock=False)
    await _observe(db, listing, 2.5, "10.00")
    archived, listing = await _offer(db, shop)
    await _observe(db, listing, 30, "10.00")
    await _observe(db, listing, 9, "10.00", available=False)
    await _observe(db, listing, 1, "10.00")

    assert await _ids(client, "back_in_stock") == [str(archived.id), str(back.id)]


async def test_not_back_when_another_shop_had_it_all_along(client, db):
    a, b = await _shop(db, "shop-a"), await _shop(db, "shop-b")
    product, listing = await _offer(db, a)
    await _observe(db, listing, 30, "10.00")
    await _observe(db, listing, 8, "10.00", in_stock=False)
    await _observe(db, listing, 2, "10.00")
    _, other = await _offer(db, b, product=product)
    await _observe(db, other, 30, "12.00")

    assert await _ids(client, "back_in_stock") == []


async def test_not_back_when_it_went_out_again(client, db):
    shop = await _shop(db, "shop-a")
    _, listing = await _offer(db, shop)
    await _observe(db, listing, 30, "10.00")
    await _observe(db, listing, 8, "10.00", in_stock=False)
    await _observe(db, listing, 4, "10.00")
    await _observe(db, listing, 1, "10.00", in_stock=False)

    assert await _ids(client, "back_in_stock") == []


# --------------------------------------------------------------------------- #
# Newly listed
# --------------------------------------------------------------------------- #


async def test_a_product_first_seen_this_week_in_an_established_shop_is_new(client, db):
    shop = await _shop(db, "shop-a")
    new, listing = await _offer(db, shop, first_seen=2)
    await _observe(db, listing, 2, "10.00")
    old, listing = await _offer(db, shop, first_seen=40)
    await _observe(db, listing, 40, "10.00")

    assert await _ids(client, "new") == [str(new.id)]


async def test_a_new_shops_first_crawl_is_not_newly_listed(client, db):
    shop = await _shop(db, "new-shop", established=False)
    for _ in range(3):
        _, listing = await _offer(db, shop, first_seen=2)
        await _observe(db, listing, 2, "10.00")

    assert await _ids(client, "new") == []


async def test_a_re_created_listing_is_not_new(client, db):
    """A shop re-keys a product: a new listing (and product), the same page."""
    shop = await _shop(db, "shop-a")
    gone = await make_listing(
        db,
        supplier=shop,
        title_en="Arduino Uno R3",
        source_url="https://shop-a.test/uno",
        status=ListingStatus.ARCHIVED,
    )
    gone.first_seen_at = _ago(60)
    await db.commit()
    _, listing = await _offer(db, shop, first_seen=2, title="Arduino UNO R3")
    await _observe(db, listing, 2, "10.00")

    assert await _ids(client, "new") == []


async def test_new_reads_every_listing_the_product_ever_had(client, db):
    """An archived offer, or one on a product merged into it, came first."""
    a, b = await _shop(db, "shop-a"), await _shop(db, "shop-b")
    product, listing = await _offer(db, a, first_seen=2)
    await _observe(db, listing, 2, "10.00")
    old = await make_listing(
        db, supplier=b, product=product, status=ListingStatus.ARCHIVED, title_en="Other words"
    )
    old.first_seen_at = _ago(50)
    await db.commit()

    merged, listing = await _offer(db, a, first_seen=3)
    absorbed = await make_product(db, title_en="absorbed")
    absorbed.merged_into = merged.id
    old = await make_listing(
        db, supplier=b, product=absorbed, status=ListingStatus.ARCHIVED, title_en="Other again"
    )
    old.first_seen_at = _ago(50)
    await db.commit()

    assert await _ids(client, "new") == []


async def test_a_split_off_is_not_new(client, db):
    shop = await _shop(db, "shop-a")
    product, listing = await _offer(db, shop, first_seen=2)
    db.add(ProductEvent(product_id=uuid.uuid4(), kind=ProductEventKind.SPLIT, other_id=product.id))
    await db.commit()

    assert await _ids(client, "new") == []


# --------------------------------------------------------------------------- #
# What every row shares
# --------------------------------------------------------------------------- #


async def test_at_most_two_per_shop_newest_first(client, db):
    a, b = await _shop(db, "shop-a"), await _shop(db, "shop-b")
    made = []
    for days in (1, 1.5, 2, 2.5):
        product, _ = await _offer(db, a, first_seen=days)
        made.append(product)
    other, _ = await _offer(db, b, first_seen=3)

    assert await _ids(client, "new") == [str(made[0].id), str(made[1].id), str(other.id)]
    assert await _ids(client, "new", limit=1) == [str(made[0].id)]


async def test_hidden_stale_and_out_of_stock_products_are_left_out(client, db):
    shown, hidden = await _shop(db, "shop-a"), await _shop(db, "hidden")
    await make_source(db, supplier=hidden, listed=False)
    await _offer(db, hidden, first_seen=2)
    stale, _ = await _offer(db, shown, first_seen=2)
    stale.last_verified_at = _ago(60)
    out, _ = await _offer(db, shown, first_seen=2)
    out.in_stock = False
    await db.commit()

    assert await _ids(client, "new") == []


async def test_a_hit_is_shaped_like_a_search_hit(client, db):
    shop = await _shop(db, "shop-a")
    cat = await make_category(db, slug="sensors", name_en="Sensors")
    product, _ = await _offer(db, shop, first_seen=2)
    product.category_id = cat.id
    await db.commit()

    response = await client.get("/home/changes", params={"kind": "new"})
    body = response.json()
    assert response.headers["cache-control"] == f"public, max-age={home.CACHE_SECONDS}"
    [hit] = body["hits"]
    assert list(hit) == DISPLAYED_ATTRIBUTES
    assert hit["category_ref"] == "electronics:sensors"
    assert hit["supplier_slugs"] == ["shop-a"]
    assert hit["min_price_shop"] == {"slug": "shop-a", "name": "Shop-A"}
    assert {"kind", "since", "until"} <= body.keys()


async def test_an_unknown_kind_is_refused(client):
    response = await client.get("/home/changes", params={"kind": "popular"})
    assert response.status_code == 422


async def test_the_answer_is_cached(client, db):
    shop = await _shop(db, "shop-a")
    assert await _ids(client, "new") == []
    await _offer(db, shop, first_seen=2)
    assert await _ids(client, "new") == []
    home.clear_cache()
    assert len(await _ids(client, "new")) == 1


# --------------------------------------------------------------------------- #
# Shelves
# --------------------------------------------------------------------------- #


def _c(ref: str) -> home.ShelfCandidate:
    return home.ShelfCandidate(ref, ref.split(":")[0])


CANDIDATES = [
    _c("electronics:sensors"),
    _c("electronics:modules"),
    _c("electronics:leds"),
    _c("tools:calipers"),
    _c("tools:drills"),
    _c("electrical:breakers"),
    _c("chemicals:glue"),
]


def test_shelves_come_from_three_departments_and_turn_weekly():
    monday = date(2026, 12, 7)
    weeks = [home.choose_shelves(CANDIDATES, monday + timedelta(weeks=i)) for i in range(8)]
    for picked in weeks:
        assert len(picked) == 3
        assert len({ref.split(":")[0] for ref in picked}) == 3
    # The same all week, different the next.
    assert home.choose_shelves(CANDIDATES, monday + timedelta(days=6)) == weeks[0]
    assert weeks[1] != weeks[0]
    # Every qualifying category comes round.
    assert {ref for picked in weeks for ref in picked} == {c.ref for c in CANDIDATES}
    # The order the candidates arrive in does not matter.
    assert home.choose_shelves(list(reversed(CANDIDATES)), monday) == weeks[0]


def test_fewer_departments_mean_fewer_shelves_never_two_from_one():
    picked = home.choose_shelves(CANDIDATES[:3], date(2026, 12, 7))
    assert len(picked) == 1
    assert home.choose_shelves([], date(2026, 12, 7)) == []


def test_week_number_runs_on_across_a_year_end():
    assert home.week_number(date(2027, 1, 4)) == home.week_number(date(2026, 12, 28)) + 1
    assert home.week_number(date(2027, 1, 3)) == home.week_number(date(2026, 12, 28))


def test_shelf_fill_counts_after_the_cap():
    a, b = uuid.uuid4(), uuid.uuid4()
    assert home.shelf_fill([a] * 5 + [b] * 5) == 4
    assert home.shelf_fill([a, a, a, b, None, None]) == 5


async def _stock(db, cat, shops, per_shop):
    for shop in shops:
        for _ in range(per_shop):
            product, _ = await _offer(db, shop)
            product.category_id = cat.id
    await db.commit()


async def test_a_category_qualifies_with_three_shops_and_six_cards(client, db):
    shops = [await _shop(db, f"shop-{n}") for n in range(4)]
    full = await make_category(db, slug="sensors", name_en="Sensors")
    await _stock(db, full, shops[:3], 2)
    two_shops = await make_category(db, slug="leds", name_en="LEDs", domain="tools")
    await _stock(db, two_shops, shops[:2], 5)
    thin = await make_category(db, slug="fuses", name_en="Fuses", domain="chemicals")
    await _stock(db, thin, shops, 1)  # four shops, four cards

    response = await client.get("/home/shelves")
    body = response.json()
    assert response.headers["cache-control"] == f"public, max-age={home.CACHE_SECONDS}"
    [shelf] = body["shelves"]
    assert shelf["ref"] == "electronics:sensors"
    assert shelf["name"] == "Sensors"
    assert len(shelf["hits"]) == 6
    assert list(shelf["hits"][0]) == DISPLAYED_ATTRIBUTES
    assert body["week"].startswith(str(date.today().isocalendar()[0]))


async def test_a_shelf_holds_at_most_two_per_shop(client, db):
    shops = [await _shop(db, f"shop-{n}") for n in range(3)]
    cat = await make_category(db, slug="sensors", name_en="Sensors")
    await _stock(db, cat, shops, 4)

    [shelf] = (await client.get("/home/shelves", params={"limit": 50})).json()["shelves"]
    slugs = [hit["min_price_shop"]["slug"] for hit in shelf["hits"]]
    assert sorted(slugs) == ["shop-0", "shop-0", "shop-1", "shop-1", "shop-2", "shop-2"]
