"""Product endpoint — a canonical product with all its supplier offers."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from app.deps import get_session
from fastapi import APIRouter, Depends, HTTPException, Query
from makhzan_schemas.contracts import OfferRead, ProductRead, ProductSummary
from makhzan_schemas.grouping import representative, representative_key
from makhzan_schemas.matching import matched_by
from makhzan_schemas.models import Listing, Product, ProductRedirect, Supplier
from makhzan_schemas.pricing import unit_price
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

logger = logging.getLogger(__name__)

router = APIRouter(tags=["products"])


@router.get("/products/{product_id}", response_model=ProductRead)
async def get_product(
    product_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> ProductRead:
    """A product and its active offers.

    Ids are permanent (docs/decisions/0004-stable-product-ids.md). A product
    every shop has withdrawn is still a product: `status = "delisted"`, no
    offers, and the last price range seen. One merged into another is a 404
    here; `/products/{id}/redirect` says where it went.
    """
    product = await session.get(
        Product,
        product_id,
        options=[
            selectinload(Product.category),
            selectinload(Product.image_supplier),
            selectinload(Product.min_price_supplier),
        ],
    )
    if product is None or product.merged_into is not None:
        raise HTTPException(status_code=404, detail="product not found")

    offers = (
        (
            await session.execute(
                select(Listing)
                # An archived listing keeps its product, which is how a withdrawn
                # product still knows its last price; it is not an offer any more.
                # Nor is a hidden source's (`listed = false`), which keeps the
                # product it offered before it was hidden in the same way.
                .where(Listing.product_id == product_id, Listing.is_public())
                .options(selectinload(Listing.supplier))
            )
        )
        .scalars()
        .all()
    )

    # Cheapest first by the price of one, an in-stock option's included
    # (makhzan_schemas.pricing, as min_price is); priceless offers last.
    def cheapest(offer: Listing) -> tuple:
        unit = unit_price(offer)
        return (unit is None, unit[0] if unit else 0)

    offers = sorted(offers, key=cheapest)

    # The low end names an offer as of the last rebuild. If that offer is no
    # longer among these (archived since), what it said about it is not said:
    # the range itself stays, as on a withdrawn product.
    names_an_offer = product.min_price_listing_id in {o.id for o in offers}

    # The offer the product's title came from, which the page picks on a plain
    # load: the one the last rebuild chose, while it is still an offer. Else (a
    # product not rebuilt since the column came, or that offer archived since)
    # the same ranking over the offers there are (grouping.representative_key,
    # never a second copy), and only among the offers sharing its top score
    # does the one carrying the product's title win. The ranking has no
    # tie-break and these come in another order than the rebuild's, so a tie
    # could otherwise name a listing whose title is not the product's; the
    # title never outranks the key (an in-stock offer beats the product-title
    # one out of stock).
    rep_id = product.representative_listing_id
    if rep_id not in {o.id for o in offers}:
        rep_id = None
        if offers:
            best = min(map(representative_key, offers))
            top = [o for o in offers if representative_key(o) == best]
            titled = [
                o for o in top if (o.title_en, o.title_ar) == (product.title_en, product.title_ar)
            ]
            rep_id = representative(titled or top).id

    # Which offers AI matching merged here (makhzan_schemas.matching, the one
    # place that answers): read from each listing's `matched_via`, which only
    # the regroup writes, so no query. "rules" until AI matching goes live.
    how = matched_by(offers)
    reads = [
        OfferRead.model_validate(o).model_copy(update={"matched_by": how[o.id]}) for o in offers
    ]

    # A product emptied because its only shop was hidden (`listed = false`)
    # keeps that shop's photo, which would name the hidden shop on its badge
    # and hotlink its site: neither is shown while the shop is hidden.
    image, image_shop = product.image, product.image_supplier if product.image else None
    if image_shop is not None:
        shown = await session.scalar(
            select(Supplier.is_shown()).where(Supplier.id == product.image_supplier_id)
        )
        if not shown:
            image, image_shop = None, None

    return ProductRead(
        id=product.id,
        part_number=product.part_number,
        title_en=product.title_en,
        title_ar=product.title_ar,
        brand=product.brand,
        image=image,
        image_shop=image_shop,
        supplier_count=product.supplier_count,
        offer_count=product.offer_count,
        min_price=product.min_price,
        max_price=product.max_price,
        min_price_offer_id=product.min_price_listing_id if names_an_offer else None,
        min_price_shop=product.min_price_supplier if names_an_offer else None,
        min_price_option=product.min_price_option if names_an_offer else None,
        min_price_quantity=product.min_price_quantity if names_an_offer else None,
        price_each=product.price_each,
        on_request_count=product.on_request_count,
        currency=product.currency,
        in_stock=product.in_stock,
        last_verified_at=product.last_verified_at,
        category=product.category,
        status="delisted" if product.delisted_at is not None else "listed",
        delisted_at=product.delisted_at,
        offers=reads,
        ai_matched_count=sum(read.matched_by == "ai" for read in reads),
        representative_offer_id=rep_id,
    )


#: How often a redirect's "last used" is written: at most once a day per row,
#: so following a redirect costs a read, not a write, almost every time.
USE_GRANULARITY = timedelta(days=1)


async def redirect_target(
    session: AsyncSession, product_id: uuid.UUID
) -> tuple[uuid.UUID, bool] | None:
    """Where a product id without a page of its own leads, read only: the
    target and whether it was a merge (`Product.merged_into`) rather than an id
    deleted before ids became permanent (`ProductRedirect`). None for anything
    else. The route below also records the use; the MCP server reads the target
    without that write, so an agent following an old id does not keep a
    redirect alive (docs/mcp.md)."""
    target = await session.scalar(
        select(Product.merged_into).where(
            Product.id == product_id, Product.merged_into.is_not(None)
        )
    )
    if target is not None:
        return target, True
    target = await session.scalar(
        select(ProductRedirect.new_id).where(ProductRedirect.old_id == product_id)
    )
    return None if target is None else (target, False)


@router.get("/products/{product_id}/redirect")
async def product_redirect(
    product_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> dict:
    """Where a product id that has no page of its own leads, as `{"id": …}`.

    Two kinds (docs/decisions/0005-url-retirement.md): a product merged into
    another (`Product.merged_into`), and an id deleted before ids became
    permanent (`ProductRedirect`). 404 for anything else, a listed or
    withdrawn product included: those have a page of their own.

    Records that the redirect was used, at most once a day, so that one nobody
    follows can be retired after a year. The API's only write.
    """
    now = datetime.now(UTC)
    stale = now - USE_GRANULARITY
    found = await redirect_target(session, product_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no redirect for this product")
    target, merged = found
    if merged:
        touch = (
            update(Product)
            .where(
                Product.id == product_id,
                or_(Product.redirect_used_at.is_(None), Product.redirect_used_at < stale),
            )
            .values(redirect_used_at=now)
        )
    else:
        touch = (
            update(ProductRedirect)
            .where(
                ProductRedirect.old_id == product_id,
                or_(ProductRedirect.last_used_at.is_(None), ProductRedirect.last_used_at < stale),
            )
            .values(last_used_at=now)
        )
    try:
        await session.execute(touch.execution_options(synchronize_session=False))
        await session.commit()
    except SQLAlchemyError:
        # Bookkeeping: a failed write must never cost a reader the redirect.
        await session.rollback()
        logger.warning("could not record a use of redirect %s", product_id, exc_info=True)
    return {"id": str(target)}


@router.get("/products/{product_id}/similar", response_model=list[ProductSummary])
async def similar_products(
    product_id: uuid.UUID,
    limit: int = Query(8, ge=1, le=24),
    session: AsyncSession = Depends(get_session),
) -> list[Product]:
    """Other products a buyer looking at this one might mean instead.

    Same category, nearest price first. Category is the strongest signal we have:
    the taxonomy is curated per domain, so "same leaf" already means "same kind of
    thing" far more reliably than any title similarity we could compute here.
    Price then separates a 9g hobby servo from an industrial one.

    Deliberately not a recommender. There is no behavioural data to build one
    from, and a wrong "similar" on a parts catalogue sends someone to the wrong
    component.

    Listed products only, whoever asks: a withdrawn product's page leans on this
    rail to send its reader somewhere that still sells the thing.
    """
    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="product not found")

    # Uncategorized products fall back to their vertical — weaker, but a page
    # with nothing on it is worse than a page with loosely related stock.
    scope = (
        Product.category_id == product.category_id
        if product.category_id is not None
        else Product.domain == product.domain
    )

    if product.min_price is None:
        # No price to be near; lead with the products most suppliers carry.
        order = (Product.supplier_count.desc(), Product.offer_count.desc())
    else:
        # NULLs last: an unpriced product is not "close" to any price.
        distance = func.abs(Product.min_price - product.min_price)
        order = (Product.min_price.is_(None), distance.asc())

    rows = (
        (
            await session.execute(
                select(Product)
                # Of the same condition: a new product's page does not point at a
                # used one as an alternative near its price, nor the reverse.
                .where(
                    scope,
                    Product.id != product_id,
                    Product.is_listed(),
                    Product.condition == product.condition,
                )
                .options(
                    selectinload(Product.category),
                    selectinload(Product.image_supplier),
                    selectinload(Product.min_price_supplier),
                )
                .order_by(*order)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return list(rows)
