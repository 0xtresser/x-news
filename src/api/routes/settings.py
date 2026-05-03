"""API routes for application-level settings (UI lang preference)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.api.schemas import AppSettings
from src.db import crud
from src.db.engine import get_db

router = APIRouter(prefix="/settings", tags=["settings"])

_VALID_LANGS = {"zh", "en"}
_LANG_KEY = "lang"


def _db_session():
    db = get_db()
    try:
        yield db
    finally:
        db.close()


@router.get("", response_model=AppSettings)
def get_settings(db: Session = Depends(_db_session)) -> AppSettings:
    lang = crud.get_app_setting(db, _LANG_KEY) or "zh"
    if lang not in _VALID_LANGS:
        lang = "zh"
    return AppSettings(lang=lang)


@router.put("", response_model=AppSettings)
def update_settings(
    payload: AppSettings,
    db: Session = Depends(_db_session),
) -> AppSettings:
    if payload.lang not in _VALID_LANGS:
        raise HTTPException(400, f"Invalid lang '{payload.lang}', expected one of {sorted(_VALID_LANGS)}")
    crud.set_app_setting(db, _LANG_KEY, payload.lang)
    return AppSettings(lang=payload.lang)
