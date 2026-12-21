"""Deadlines and scheduled events (assessments due, interview times) for the Upcoming list.

Dates come from two places:
- Emails: the classifier returns a date, an optional time, and the timezone as written
  ("Submit by Jan 11 (11:59 PM CST)", "within 48 hours", "Tuesday at 2:00 PM ET").
  When the email is applied to a job, a Deadline row is created; undoing the email removes it.
  An email that asks for something (an assessment, booking an interview) without a date, or
  whose date can't be read, still gets a row: undated, shown as "do this soon".
- By hand, from the Upcoming drawer.

Storage is naive UTC like every other datetime. A date with no time is stored as 11:59 PM
in APP_TIMEZONE on that day, with has_time False so it's shown as a whole day.
"""

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend import timeutil
from backend.models import Deadline, EmailEvent, Job

# Abbreviations as employers write them. US abbreviations map to the zone, not a fixed offset,
# so "CST" written in July still lands on the right instant.
ZONE_ABBREVIATIONS = {
    "ET": "America/New_York", "EST": "America/New_York", "EDT": "America/New_York", "EASTERN": "America/New_York",
    "CT": "America/Chicago", "CST": "America/Chicago", "CDT": "America/Chicago", "CENTRAL": "America/Chicago",
    "MT": "America/Denver", "MST": "America/Denver", "MDT": "America/Denver", "MOUNTAIN": "America/Denver",
    "PT": "America/Los_Angeles", "PST": "America/Los_Angeles", "PDT": "America/Los_Angeles",
    "PACIFIC": "America/Los_Angeles",
    "UTC": "UTC", "GMT": "UTC", "Z": "UTC",
    "BST": "Europe/London", "CET": "Europe/Paris", "CEST": "Europe/Paris", "IST": "Asia/Kolkata",
}
_OFFSET = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?$", re.I)

KINDS = ("assessment", "interview", "offer", "other")
# How far from the email's date a due date may plausibly be; anything else is a misread.
MAX_PAST = timedelta(days=1)
MAX_FUTURE = timedelta(days=400)


def parse_zone(name: str):
    """A tzinfo for a zone as written in an email; None if unrecognised."""
    name = (name or "").strip()
    if not name:
        return None
    if m := _OFFSET.match(name):  # before abbreviations, so "UTC+1" isn't read as "UTC"
        sign = 1 if m.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)))
    key = re.sub(r"[^A-Za-z]", "", name).upper()
    if key in ZONE_ABBREVIATIONS:
        return ZoneInfo(ZONE_ABBREVIATIONS[key])
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def resolve(date_str: str, time_str: str = "", zone: str = "") -> tuple[datetime, bool] | None:
    """(naive UTC instant, has_time) for a local date and optional time; None if unparseable.

    No time means the end of that day (11:59 PM). An unknown or missing zone means APP_TIMEZONE.
    """
    try:
        day = date.fromisoformat((date_str or "").strip())
    except ValueError:
        return None
    has_time = False
    at = time(23, 59)
    if (time_str or "").strip():
        try:
            at = time.fromisoformat(time_str.strip()[:5])
            has_time = True
        except ValueError:
            pass
    tz = parse_zone(zone) or timeutil.tz()
    local = datetime.combine(day, at).replace(tzinfo=tz)
    return local.astimezone(timezone.utc).replace(tzinfo=None), has_time


def plausible(due: datetime, received: datetime) -> bool:
    return received - MAX_PAST <= due <= received + MAX_FUTURE


def kind_for(event_type: str) -> str:
    return event_type if event_type in KINDS else "other"


def title_for(event_type: str, due_kind: str) -> str:
    if due_kind == "undated":
        return {"interview": "Schedule interview", "assessment": "Take assessment",
                "offer": "Respond to offer"}.get(event_type, "To do")
    if event_type == "interview":
        return "Interview" if due_kind == "scheduled" else "Schedule interview by"
    if event_type == "assessment":
        return "Assessment" if due_kind == "scheduled" else "Assessment due"
    if event_type == "offer":
        return "Respond to offer by"
    return "Due"


def set_from_classification(event: EmailEvent, result) -> None:
    """Store the classifier's due date on the email (not yet on a job)."""
    event.due_at, event.due_has_time, event.due_kind = None, False, ""
    kind = getattr(result, "due_kind", "none")
    if kind == "none" or result.event_type == "rejection":
        return
    if kind in ("deadline", "scheduled"):
        resolved = resolve(result.due_date, result.due_time, result.due_timezone)
        if resolved and plausible(resolved[0], event.received_at):
            event.due_at, event.due_has_time = resolved
            event.due_kind = kind
            return
    # Asked to act, but no usable date: still worth a "do this soon" entry.
    event.due_kind = "undated"


def sync_from_event(db: Session, event: EmailEvent, job: Job | None) -> Deadline | None:
    """Create or update the Deadline for an applied email that carries a due date."""
    existing = db.query(Deadline).filter_by(email_event_id=event.id).first()
    undated = event.due_kind == "undated"
    if not (job and (event.due_at or undated)):
        if existing:
            db.delete(existing)
        return None
    kind = kind_for(event.event_type)
    # One "do soon" item per job and kind: a reminder email doesn't add a second one, and a
    # real date replaces it.
    same = db.query(Deadline).filter(Deadline.job_id == job.id, Deadline.kind == kind,
                                     Deadline.done.is_(False), Deadline.email_event_id != event.id)
    if undated and not existing and same.first():
        return None
    if not undated:
        for stale in same.filter(Deadline.undated.is_(True)):
            db.delete(stale)
    d = existing or Deadline(email_event_id=event.id, created_at=timeutil.utcnow())
    d.job_id = job.id
    d.kind = kind
    d.title = title_for(event.event_type, event.due_kind or "")
    d.undated = undated
    d.due_at = event.received_at if undated else event.due_at
    d.has_time = False if undated else bool(event.due_has_time)
    d.scheduled = event.due_kind == "scheduled"
    if not existing:
        db.add(d)
    return d


def remove_for_event(db: Session, event: EmailEvent) -> None:
    db.query(Deadline).filter_by(email_event_id=event.id).delete(synchronize_session=False)
