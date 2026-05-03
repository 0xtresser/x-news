"""API routes for scan-run history (BY SCAN ROUND view)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.api.schemas import ScanRunsResponse, ScanTriggerResponse, TweetsResponse
from src.db import crud
from src.db.engine import get_db

router = APIRouter(prefix="/scan-runs", tags=["scan-runs"])


def _db():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=ScanRunsResponse)
def list_scan_runs(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(_db),
) -> ScanRunsResponse:
    items = crud.query_recent_full_scan_runs(db, limit=limit)
    return ScanRunsResponse(items=items)


@router.get("/{run_id}/tweets", response_model=TweetsResponse)
def tweets_for_run(
    run_id: int,
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(_db),
) -> TweetsResponse:
    items, total = crud.query_tweets_for_scan_run(db, run_id=run_id, limit=limit)
    return TweetsResponse(items=items, total=total, limit=limit, offset=0)


@router.post("/trigger", response_model=ScanTriggerResponse)
def trigger_scan(target: str | None = Query(None)) -> ScanTriggerResponse:
    """Manually trigger one scan cycle right now.

    `target` accepts: empty/None (full cycle), `trending`, `timeline`,
    `discover:<topic>`, `list:<id>`.
    """
    from src.scheduler import trigger_manual_scan

    result = trigger_manual_scan(target)
    status = result.get("status", "")

    if status == "scheduled":
        return ScanTriggerResponse(status="scheduled", job_id=result.get("job_id"))
    if status == "invalid_target":
        raise HTTPException(status_code=400, detail=result.get("detail", "invalid target"))
    if status == "already_running":
        raise HTTPException(status_code=409, detail="A scan cycle is already running.")
    if status == "no_client":
        raise HTTPException(status_code=503, detail="Twitter client is not initialised yet.")
    if status == "scheduler_off":
        raise HTTPException(status_code=503, detail="Scheduler is not running.")
    raise HTTPException(status_code=500, detail=f"Unknown trigger result: {status}")
