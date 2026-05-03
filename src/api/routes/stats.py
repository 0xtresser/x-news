"""API routes for dashboard statistics."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.scheduler import get_next_scan_time
from src.db.engine import get_db
from src.db import crud
from src.api.schemas import DashboardStats

router = APIRouter(prefix="/stats", tags=["stats"])


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=DashboardStats)
def get_stats(db: Session = Depends(_db_session)):
    stats = crud.get_dashboard_stats(db)
    next_scan_at = get_next_scan_time()
    stats["next_scan_at"] = next_scan_at.isoformat() if next_scan_at else None
    return stats
