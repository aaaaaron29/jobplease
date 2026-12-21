"""Inbox endpoints: review application emails and apply, dismiss, or undo their changes."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend import config, crud, email_ingest, email_poller, gmail, llm
from backend.db import get_db
from backend.models import STATUSES, EmailEvent, Job
from backend.schemas import UTCDatetime

router = APIRouter(prefix="/api/email", tags=["email"])


class EmailEventOut(BaseModel):
    id: int
    gmail_id: str
    received_at: UTCDatetime
    sender: str
    subject: str
    snippet: str
    event_type: str
    company: str
    role: str
    confidence: float
    summary: str
    error: str
    proposed_action: str
    proposed_status: str
    reason: str
    job_id: int | None
    job_title: str = ""
    job_company: str = ""
    job_status: str = ""
    state: str
    auto_applied: bool
    created_job: bool
    gmail_url: str
    due_at: UTCDatetime | None = None
    due_has_time: bool = False
    due_kind: str = ""


class ApplyIn(BaseModel):
    action: Literal["create", "update", "none"] | None = None
    job_id: int | None = None
    status: str | None = None
    company: str | None = None
    role: str | None = None


def _out(db: Session, e: EmailEvent) -> EmailEventOut:
    job = db.get(Job, e.job_id) if e.job_id else None
    return EmailEventOut(
        id=e.id, gmail_id=e.gmail_id, received_at=e.received_at, sender=e.sender or "",
        subject=e.subject or "", snippet=e.snippet or "", event_type=e.event_type or "other",
        company=e.company or "", role=e.role or "", confidence=e.confidence or 0.0,
        summary=e.summary or "", error=e.error or "", proposed_action=e.proposed_action or "review",
        proposed_status=e.proposed_status or "", reason=e.reason or "", job_id=e.job_id,
        job_title=job.title if job else "", job_company=job.company if job else "",
        job_status=job.status if job else "", state=e.state, auto_applied=bool(e.auto_applied),
        created_job=bool(e.created_job), gmail_url=email_poller.gmail_link(e.gmail_id),
        due_at=e.due_at, due_has_time=bool(e.due_has_time), due_kind=e.due_kind or "",
    )


def _get(db: Session, event_id: int) -> EmailEvent:
    event = db.get(EmailEvent, event_id)
    if not event:
        raise HTTPException(404, "Email event not found")
    return event


def _utc_string(value: str) -> str | None:
    """Stored timestamps written before the Z suffix existed are naive UTC."""
    if not value:
        return None
    return value if value.endswith("Z") or "+" in value else value + "Z"


@router.get("/status")
def status(db: Session = Depends(get_db)):
    return {
        "gmail_connected": config.GMAIL_TOKEN.exists(),
        "llm_configured": llm.is_configured(),
        "pending": db.query(EmailEvent).filter_by(state="pending").count(),
        "auto_apply": email_ingest.auto_apply_enabled(db),
        "last_poll_at": _utc_string(crud.get_setting(db, "email_last_poll_at", "")),
        "last_error": crud.get_setting(db, "email_last_error", ""),
        "poll_minutes": config.EMAIL_POLL_MINUTES,
    }


@router.get("/events", response_model=list[EmailEventOut])
def list_events(state: Literal["pending", "applied", "dismissed", "all"] = "pending", db: Session = Depends(get_db)):
    if state in ("pending", "all"):
        email_ingest.refresh_pending(db)
    q = db.query(EmailEvent)
    if state != "all":
        q = q.filter(EmailEvent.state == state)
    return [_out(db, e) for e in q.order_by(EmailEvent.received_at.desc()).limit(200).all()]


@router.post("/poll")
def poll_now(db: Session = Depends(get_db)):
    try:
        return email_poller.poll(db)
    except gmail.GmailNotConnected as e:
        raise HTTPException(409, str(e))
    except llm.LLMUnavailable as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(502, f"Email check failed: {e}")


def _act(db: Session, fn, *args, **kwargs):
    try:
        fn(db, *args, **kwargs)
    except email_ingest.ApplyError as e:
        db.rollback()
        raise HTTPException(400, str(e))


@router.post("/events/{event_id}/apply", response_model=EmailEventOut)
def apply(event_id: int, data: ApplyIn, db: Session = Depends(get_db)):
    if data.status is not None and data.status not in STATUSES:
        raise HTTPException(400, f"Unknown status: {data.status}")
    event = _get(db, event_id)
    _act(db, email_ingest.apply_event, event, **data.model_dump())
    return _out(db, event)


@router.post("/events/{event_id}/dismiss", response_model=EmailEventOut)
def dismiss(event_id: int, db: Session = Depends(get_db)):
    event = _get(db, event_id)
    _act(db, email_ingest.dismiss_event, event)
    return _out(db, event)


@router.post("/events/{event_id}/undo", response_model=EmailEventOut)
def undo(event_id: int, db: Session = Depends(get_db)):
    event = _get(db, event_id)
    _act(db, email_ingest.undo_event, event)
    return _out(db, event)


class AutoApplyIn(BaseModel):
    enabled: bool


@router.put("/auto-apply")
def set_auto_apply(data: AutoApplyIn, db: Session = Depends(get_db)):
    crud.set_setting(db, "email_auto_apply", "true" if data.enabled else "false")
    return {"auto_apply": data.enabled}
