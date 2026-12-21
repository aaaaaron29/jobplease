"""Database operations for jobs."""

from datetime import datetime, timezone
from sqlalchemy.orm import Session
from backend.models import Job, StatusHistory, Setting
from backend.refs import join, ref_from_url, split
from backend.schemas import JobCreate, JobUpdate


def create_job(db: Session, data: JobCreate) -> Job:
    job = Job(**data.model_dump())
    job.status_changed_at = datetime.now(timezone.utc)
    job.source = "url" if job.url else "manual"
    job.ref_ids = ref_from_url(job.url or "")
    db.add(job)
    db.flush()
    db.add(StatusHistory(job_id=job.id, status=job.status, changed_at=job.status_changed_at))
    db.commit()
    db.refresh(job)
    return job


def list_jobs(db: Session) -> list[Job]:
    return db.query(Job).order_by(Job.updated_at.desc()).all()


def get_job(db: Session, job_id: int) -> Job | None:
    return db.query(Job).filter(Job.id == job_id).first()


def update_job(db: Session, job_id: int, data: JobUpdate) -> Job | None:
    job = get_job(db, job_id)
    if not job:
        return None
    payload = data.model_dump(exclude_unset=True)
    status_changed = "status" in payload and payload["status"] != job.status
    for k, v in payload.items():
        setattr(job, k, v)
    if payload.get("url") and (ref := ref_from_url(payload["url"])):
        job.ref_ids = join(split(job.ref_ids) | {ref})
    if status_changed:
        job.status_changed_at = datetime.now(timezone.utc)
        db.add(StatusHistory(job_id=job.id, status=job.status, changed_at=job.status_changed_at))
    db.commit()
    db.refresh(job)
    return job


def delete_job(db: Session, job_id: int) -> bool:
    job = get_job(db, job_id)
    if not job:
        return False
    db.delete(job)
    db.commit()
    return True


def bulk_update_status(db: Session, ids: list[int], status: str) -> int:
    n = 0
    now = datetime.now(timezone.utc)
    for jid in ids:
        job = get_job(db, jid)
        if job and job.status != status:
            job.status = status
            job.status_changed_at = now
            db.add(StatusHistory(job_id=job.id, status=status, changed_at=now))
            n += 1
    db.commit()
    return n


def bulk_delete(db: Session, ids: list[int]) -> int:
    n = db.query(Job).filter(Job.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return n


def get_setting(db: Session, key: str, default: str = "") -> str:
    s = db.query(Setting).filter_by(key=key).first()
    return s.value if s else default


def set_setting(db: Session, key: str, value: str) -> Setting:
    s = db.query(Setting).filter_by(key=key).first()
    if s:
        s.value = value
    else:
        s = Setting(key=key, value=value)
        db.add(s)
    db.commit()
    return s
