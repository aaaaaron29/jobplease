"""H-1B Data Hub: what's imported, and employer search for picking a job's match by hand."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend import h1b
from backend.db import get_db
from backend.models import Setting

router = APIRouter(prefix="/api/h1b", tags=["h1b"])


@router.get("/status")
def status(db: Session = Depends(get_db)):
    imported = db.query(Setting).filter_by(key="h1b_imported_at").first()
    return {"years": h1b.imported_years(db), "imported_at": imported.value if imported else "",
            "source": h1b.SOURCE_PAGE}


@router.get("/search")
def search(q: str = "", db: Session = Depends(get_db)):
    return h1b.search(db, q)
