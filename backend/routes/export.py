"""CSV export endpoint."""

import csv
import io
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from backend.db import get_db
from backend import crud, timeutil

router = APIRouter(prefix="/api/export", tags=["export"])

COLUMNS = [
    "id", "title", "company", "location", "work_mode", "salary",
    "status", "date_applied", "priority", "url", "resume_version",
    "notes", "summary", "date_posted", "created_at", "updated_at",
]


@router.get("/csv")
def export_csv(db: Session = Depends(get_db)):
    jobs = crud.list_jobs(db)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for j in jobs:
        row = {c: getattr(j, c, "") for c in COLUMNS}
        # Local time with its offset (e.g. 2026-11-24T21:55:00-05:00), readable in a spreadsheet.
        row["created_at"] = timeutil.to_local(j.created_at).isoformat(timespec="seconds") if j.created_at else ""
        row["updated_at"] = timeutil.to_local(j.updated_at).isoformat(timespec="seconds") if j.updated_at else ""
        writer.writerow(row)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jobs.csv"},
    )
