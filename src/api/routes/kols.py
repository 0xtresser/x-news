"""API routes for KOL evaluations."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from src.db.engine import get_db
from src.db import crud
from src.api.schemas import KolsResponse, TrendingKolsResponse

router = APIRouter(prefix="/kols", tags=["kols"])

TIME_PRESETS = {"1h": 1, "4h": 4, "12h": 12, "1d": 24, "7d": 168}


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=KolsResponse)
def list_kols(
    time: str | None = Query(None, description="Time preset: 1h, 4h, 12h, 1d, 7d"),
    min_score: float | None = Query(None, ge=0, le=10),
    recommendation: str | None = Query(None),
    topic: int | None = Query(None, description="Topic ID for keyword filtering"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(_db_session),
):
    hours = TIME_PRESETS.get(time) if time else None
    items, total = crud.query_kols(
        db,
        hours=hours,
        min_overall_score=min_score,
        recommendation=recommendation,
        topic_id=topic,
        limit=limit,
        offset=offset,
    )
    return KolsResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/trending", response_model=TrendingKolsResponse)
def list_trending_kols(
    period: str = Query("30d", description="Trending period: all, 30d, 7d"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(_db_session),
):
    days = None
    if period == "30d":
        days = 30
    elif period == "7d":
        days = 7
    elif period != "all":
        days = 30
    items, total = crud.query_trending_kols(
        db,
        days=days,
        limit=limit,
        offset=offset,
    )
    return TrendingKolsResponse(total=total, limit=limit, offset=offset, items=items)
