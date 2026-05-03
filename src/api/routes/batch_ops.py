"""Batch follow / unfollow / add-to-list — kicks off a background job, then
serves progress polls. Job state lives in-memory; on process restart all jobs
are forgotten (acceptable for a single-user local app)."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config import settings, log


router = APIRouter(prefix="/batch", tags=["batch"])


Operation = Literal["follow", "unfollow", "add_to_list"]


class BatchJobRequest(BaseModel):
    op: Operation
    handles: list[str] = Field(..., min_length=1, max_length=200)
    list_id: str | None = None  # required for add_to_list


class BatchProgressItem(BaseModel):
    handle: str
    status: str  # pending | done | skipped | failed | deferred


class BatchJobInfo(BaseModel):
    job_id: str
    op: Operation
    list_id: str | None = None
    started_at: str
    finished_at: str | None = None
    state: str  # running | done | failed
    total: int
    completed: int
    progress: list[BatchProgressItem]
    error: str | None = None


_JOBS: dict[str, dict[str, Any]] = {}


def _job_to_model(j: dict[str, Any]) -> BatchJobInfo:
    return BatchJobInfo(
        job_id=j["job_id"],
        op=j["op"],
        list_id=j.get("list_id"),
        started_at=j["started_at"],
        finished_at=j.get("finished_at"),
        state=j["state"],
        total=j["total"],
        completed=sum(1 for p in j["progress"] if p["status"] != "pending"),
        progress=[BatchProgressItem(**p) for p in j["progress"]],
        error=j.get("error"),
    )


async def _run_job(job_id: str) -> None:
    job = _JOBS.get(job_id)
    if job is None:
        return

    from src.api.app import _get_twitter_client
    from src.twitter import batch_add_to_list, batch_follow, batch_unfollow

    client = _get_twitter_client()
    if client is None:
        job["state"] = "failed"
        job["error"] = "Twitter client is not initialised"
        job["finished_at"] = datetime.now(timezone.utc).isoformat()
        return

    progress_index: dict[str, dict[str, Any]] = {p["handle"]: p for p in job["progress"]}

    def _on_progress(handle: str, status: str) -> None:
        entry = progress_index.get(handle)
        if entry is not None:
            entry["status"] = status

    op = job["op"]
    handles = [p["handle"] for p in job["progress"]]
    try:
        if op == "follow":
            await batch_follow(client, handles, delay=settings.delay_follow, on_progress=_on_progress)
        elif op == "unfollow":
            await batch_unfollow(client, handles, delay=settings.delay_follow, on_progress=_on_progress)
        elif op == "add_to_list":
            list_id = job.get("list_id") or ""
            if not list_id:
                raise ValueError("list_id is required for add_to_list")
            await batch_add_to_list(client, list_id, handles, delay=settings.delay_list, on_progress=_on_progress)
        else:
            raise ValueError(f"unknown op: {op}")
        job["state"] = "done"
    except Exception as exc:
        log.warning(f"[batch] job {job_id} failed: {exc}")
        job["state"] = "failed"
        job["error"] = str(exc)[:300]
    finally:
        job["finished_at"] = datetime.now(timezone.utc).isoformat()


@router.post("/jobs", response_model=BatchJobInfo, status_code=202)
async def create_job(payload: BatchJobRequest) -> BatchJobInfo:
    handles = [h.strip().lstrip("@") for h in payload.handles if h.strip()]
    if not handles:
        raise HTTPException(status_code=400, detail="no handles provided")
    if payload.op == "add_to_list" and not payload.list_id:
        raise HTTPException(status_code=400, detail="list_id required for add_to_list")

    job_id = uuid.uuid4().hex[:12]
    _JOBS[job_id] = {
        "job_id": job_id,
        "op": payload.op,
        "list_id": payload.list_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
        "state": "running",
        "total": len(handles),
        "progress": [{"handle": h, "status": "pending"} for h in handles],
        "error": None,
    }
    asyncio.create_task(_run_job(job_id))
    return _job_to_model(_JOBS[job_id])


@router.get("/jobs/{job_id}", response_model=BatchJobInfo)
def get_job(job_id: str) -> BatchJobInfo:
    j = _JOBS.get(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _job_to_model(j)


@router.get("/jobs", response_model=list[BatchJobInfo])
def list_jobs() -> list[BatchJobInfo]:
    return [
        _job_to_model(j)
        for j in sorted(
            _JOBS.values(), key=lambda j: j["started_at"], reverse=True
        )[:20]
    ]
