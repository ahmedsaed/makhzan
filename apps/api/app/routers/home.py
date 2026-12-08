"""The homepage's product rows (app/home.py): what changed this week, and shelves.

Read-only, and the same for every visitor, so each answer is cached in process
and marked cacheable for an hour: the data behind it changes once a day.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from app import home
from app.deps import get_session
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/home", tags=["home"])

_CACHE_CONTROL = f"public, max-age={home.CACHE_SECONDS}"


@router.get("/changes")
async def changes(
    response: Response,
    kind: Literal["price_drop", "back_in_stock", "new"] = Query(
        ..., description="price_drop, back_in_stock or new (newly listed)"
    ),
    limit: int = Query(12, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Products whose price fell, that came back into stock, or that makhzan
    listed for the first time, in the 7 days up to its latest reading, newest
    first, at most two per shop. Each hit is shaped as a `/search` hit."""
    response.headers["Cache-Control"] = _CACHE_CONTROL
    key = ("changes", kind, limit)
    return home.cached(key) or home.remember(key, await home.changes(session, kind, limit))


@router.get("/shelves")
async def shelves(
    response: Response,
    count: int = Query(3, ge=1, le=6),
    limit: int = Query(12, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """This ISO week's category shelves, chosen by rule (app/home.py), each with
    its products, at most two per shop."""
    response.headers["Cache-Control"] = _CACHE_CONTROL
    today = datetime.now(UTC).date()
    key = ("shelves", today.isocalendar()[:2], count, limit)
    return home.cached(key) or home.remember(key, await home.shelves(session, today, count, limit))
