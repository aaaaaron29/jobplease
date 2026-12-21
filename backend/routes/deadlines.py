"""Upcoming: assessment deadlines, interview times, and reminders, soonest first."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend import deadlines, email_poller, timeutil
from backend.db import get_db
from backend.models import Deadline, EmailEvent, Job
from backend.schemas import UTCDatetime

router = APIRouter(prefix="/api/deadlines", tags=["deadlines"])

Kind = Literal["assessment", "interview", "offer", "other"]


class DeadlineOut(BaseModel):
    id: int
    job_id: int | None
    job_company: str = ""
    job_title: str = ""
    job_status: str = ""
    email_event_id: int | None
    email_subject: str = ""
    gmail_url: str = ""
    kind: str
    title: str
    due_at: UTCDatetime
    has_time: bool
    scheduled: bool
    undated: bool  # no date given; due_at is when it came in
    local_date: str  # YYYY-MM-DD in APP_TIMEZONE, for editing; "" when undated
    local_time: str  # HH:MM, or "" for a whole day
    notes: str
    done: bool


class DeadlineIn(BaseModel):
    job_id: int | None = None
    kind: Kind = "other"
    title: str = ""
    date: str = ""  # YYYY-MM-DD in APP_TIMEZONE; empty for "no date, do soon"
    time: str = ""  # HH:MM, empty for a whole day
    scheduled: bool = False  # happens at that time (an interview) rather than due by it
    notes: str = ""


class DeadlinePatch(BaseModel):
    kind: Kind | None = None
    title: str | None = None
    date: str | None = None  # "" clears the date (undated)
    time: str | None = None
    scheduled: bool | None = None
    notes: str | None = None
    done: bool | None = None


def _out(db: Session, d: Deadline) -> DeadlineOut:
    job = d.job
    event = db.get(EmailEvent, d.email_event_id) if d.email_event_id else None
    local = timeutil.to_local(d.due_at)
    return DeadlineOut(
        id=d.id, job_id=d.job_id, job_company=job.company if job else "", job_title=job.title if job else "",
        job_status=job.status if job else "", email_event_id=d.email_event_id,
        email_subject=event.subject if event else "",
        gmail_url=email_poller.gmail_link(event.gmail_id) if event else "",
        kind=d.kind or "other", title=d.title or "", due_at=d.due_at, has_time=bool(d.has_time), scheduled=bool(d.scheduled),
        undated=bool(d.undated), local_date="" if d.undated else local.date().isoformat(),
        local_time=local.strftime("%H:%M") if d.has_time and not d.undated else "",
        notes=d.notes or "", done=bool(d.done),
    )


def _resolve(date: str, time: str):
    resolved = deadlines.resolve(date, time)
    if not resolved:
        raise HTTPException(422, "Date must be YYYY-MM-DD (time, if given, HH:MM).")
    return resolved


def _get(db: Session, deadline_id: int) -> Deadline:
    d = db.get(Deadline, deadline_id)
    if not d:
        raise HTTPException(404, "Not found")
    return d


@router.get("", response_model=list[DeadlineOut])
def list_deadlines(include_done: bool = True, db: Session = Depends(get_db)):
    q = db.query(Deadline).order_by(Deadline.due_at)
    if not include_done:
        q = q.filter(Deadline.done.is_(False))
    # Skip rows left behind by a bulk job delete (SQLite doesn't enforce the cascade).
    job_ids = {i for (i,) in db.query(Job.id)}
    return [_out(db, d) for d in q.all() if d.job_id is None or d.job_id in job_ids]


@router.get("/pending-emails")
def pending_emails(db: Session = Depends(get_db)):
    """Inbox emails with a date (or a no-date ask) that are still waiting for approval."""
    n = db.query(EmailEvent).filter(EmailEvent.state == "pending",
                                    or_(EmailEvent.due_at.isnot(None), EmailEvent.due_kind == "undated")).count()
    return {"count": n}


@router.post("", response_model=DeadlineOut)
def create_deadline(data: DeadlineIn, db: Session = Depends(get_db)):
    if data.job_id is not None and not db.get(Job, data.job_id):
        raise HTTPException(404, "Job not found")
    now = timeutil.utcnow()
    undated = not data.date.strip()
    due, has_time = (now, False) if undated else _resolve(data.date, data.time)
    d = Deadline(job_id=data.job_id, kind=data.kind,
                 title=data.title.strip() or deadlines.title_for(data.kind, "undated" if undated else ""),
                 due_at=due, has_time=has_time, undated=undated, scheduled=data.scheduled and not undated,
                 notes=data.notes, created_at=now)
    db.add(d)
    db.commit()
    db.refresh(d)
    return _out(db, d)


@router.patch("/{deadline_id}", response_model=DeadlineOut)
def update_deadline(deadline_id: int, data: DeadlinePatch, db: Session = Depends(get_db)):
    d = _get(db, deadline_id)
    if data.date is not None and not data.date.strip():
        if not d.undated:  # clearing the date: back to "do soon", ordered from now
            d.undated, d.due_at, d.has_time = True, timeutil.utcnow(), False
    elif data.date is not None or (data.time is not None and not d.undated):
        local = timeutil.to_local(d.due_at)
        date = data.date if data.date is not None else local.date().isoformat()
        time = data.time if data.time is not None else (local.strftime("%H:%M") if d.has_time else "")
        d.due_at, d.has_time = _resolve(date, time)
        d.undated = False
    for field in ("kind", "title", "scheduled", "notes", "done"):
        if (value := getattr(data, field)) is not None:
            setattr(d, field, value)
    db.commit()
    db.refresh(d)
    return _out(db, d)


@router.delete("/{deadline_id}")
def delete_deadline(deadline_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, deadline_id))
    db.commit()
    return {"ok": True}
