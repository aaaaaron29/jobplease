"""Job CRUD + scrape + bulk endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from backend.db import get_db
from backend import crud, email_ingest, schemas
from backend.refs import ref_from_url
from backend.scraper import scrape_job
from backend.scraper.url_guard import BlockedURLError, check_url

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("", response_model=list[schemas.JobOut])
def list_jobs(db: Session = Depends(get_db)):
    return crud.list_jobs(db)


@router.post("", response_model=schemas.JobOut)
def create_job(data: schemas.JobCreate, db: Session = Depends(get_db)):
    return crud.create_job(db, data)


@router.get("/{job_id}", response_model=schemas.JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = crud.get_job(db, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.patch("/{job_id}", response_model=schemas.JobOut)
def update_job(job_id: int, data: schemas.JobUpdate, db: Session = Depends(get_db)):
    job = crud.update_job(db, job_id, data)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.delete("/{job_id}")
def delete_job(job_id: int, db: Session = Depends(get_db)):
    if not crud.delete_job(db, job_id):
        raise HTTPException(404, "Job not found")
    return {"ok": True}


@router.post("/scrape")
def scrape(req: schemas.ScrapeRequest, db: Session = Depends(get_db)):
    """Scrape a posting, plus any existing jobs it may belong to (`matches`), best first."""
    url = req.url.strip()
    if not url:
        raise HTTPException(400, "URL required")
    try:
        check_url(url)
    except BlockedURLError as e:
        raise HTTPException(400, f"URL not allowed: {e}")
    result = scrape_job(url)
    result["ref_id"] = ref_from_url(url)
    result["matches"] = email_ingest.posting_matches(
        db, url, result.get("company", ""), result.get("title", ""), result["ref_id"]
    )
    return result


@router.post("/matches")
def matches(data: schemas.PostingFill, db: Session = Depends(get_db)):
    """Existing jobs that a job about to be created may duplicate (e.g. one an email created first)."""
    return email_ingest.posting_matches(db, data.url, data.company, data.title, ref_from_url(data.url))


@router.post("/{job_id}/fill", response_model=schemas.JobOut)
def fill(job_id: int, data: schemas.PostingFill, db: Session = Depends(get_db)):
    """Fill an existing job's blank fields from a scraped posting; never overwrites."""
    job = crud.get_job(db, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return email_ingest.fill_from_posting(db, job, data.model_dump())


@router.post("/{job_id}/merge", response_model=schemas.JobOut)
def merge(job_id: int, data: schemas.MergeRequest, db: Session = Depends(get_db)):
    """Merge this job (a duplicate, e.g. one an email created) into another job and delete it."""
    src, dst = crud.get_job(db, job_id), crud.get_job(db, data.into_id)
    if not src or not dst:
        raise HTTPException(404, "Job not found")
    try:
        return email_ingest.merge_jobs(db, src, dst)
    except email_ingest.MergeError as e:
        raise HTTPException(400, str(e))


@router.post("/bulk/status")
def bulk_status(req: schemas.BulkStatusRequest, db: Session = Depends(get_db)):
    n = crud.bulk_update_status(db, req.ids, req.status)
    return {"updated": n}


@router.post("/bulk/delete")
def bulk_delete(req: schemas.BulkDeleteRequest, db: Session = Depends(get_db)):
    n = crud.bulk_delete(db, req.ids)
    return {"deleted": n}
