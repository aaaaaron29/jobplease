"""Settings endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.db import get_db
from backend import config, crud, schemas

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_all(db: Session = Depends(get_db)):
    return {
        "follow_up_days": int(crud.get_setting(db, "follow_up_days", "14")),
        # The browser shows dates and times in this zone, whatever the device's own setting.
        "timezone": config.APP_TIMEZONE,
    }


@router.put("/{key}")
def update(key: str, data: schemas.SettingUpdate, db: Session = Depends(get_db)):
    crud.set_setting(db, key, data.value)
    return {"ok": True}
