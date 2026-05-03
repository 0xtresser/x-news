"""Runtime config — full-fat counterpart to the lang-only `settings` route.

Reads the live in-process `settings`; PUT writes the touched keys back to
`.env` and updates the running process.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from src.runtime_config import (
    RuntimeSettings,
    RuntimeUpdatePayload,
    apply_runtime_updates,
    get_runtime_view,
)

router = APIRouter(prefix="/settings/runtime", tags=["settings"])


@router.get("", response_model=RuntimeSettings)
def get_runtime_settings() -> RuntimeSettings:
    return get_runtime_view()


@router.put("", response_model=RuntimeSettings)
def update_runtime_settings(payload: RuntimeUpdatePayload) -> RuntimeSettings:
    try:
        view, _ = apply_runtime_updates(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return view
