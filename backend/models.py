"""SQLAlchemy ORM models."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, Integer, Float, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import object_session, relationship
from backend.db import Base


STATUSES = [
    "Saved",
    "Applied",
    "Assessment",  # online/virtual assessment, coding test, or take-home
    "Phone Screen",
    "Interview",
    "Offer",
    "Rejected",
    "Ghosted",
]


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False, default="")
    company = Column(String, nullable=False, default="")
    location = Column(String, default="")
    work_mode = Column(String, default="")  # remote / hybrid / onsite
    salary = Column(String, default="")
    description = Column(Text, default="")
    summary = Column(Text, default="")
    date_posted = Column(String, default="")
    url = Column(String, default="")

    status = Column(String, nullable=False, default="Saved")
    date_applied = Column(String, default="")  # ISO date string
    notes = Column(Text, default="")
    resume_version = Column(String, default="")
    priority = Column(Integer, default=3)  # 1-5
    # Space-separated posting/requisition IDs (backend/refs.py), from the URL and from emails.
    ref_ids = Column(String, default="")
    # Space-separated origins: "url" (pasted posting), "email" (application emails), "manual".
    source = Column(String, default="")
    # H-1B Data Hub employer picked by hand (backend/h1b.py): "" = match by company, "-" = hide.
    h1b_name = Column(String, default="")

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    status_changed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    history = relationship(
        "StatusHistory",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="StatusHistory.changed_at",
    )
    deadlines = relationship(
        "Deadline", back_populates="job", cascade="all, delete-orphan", order_by="Deadline.due_at",
    )
    outreach_contacts = relationship(
        "OutreachContact",
        back_populates="job",
        cascade="all, delete-orphan",
    )
    # Read-only: emails matched to this job (any state). See JobOut for the summaries built from it.
    email_events = relationship(
        "EmailEvent", viewonly=True, lazy="selectin", order_by="EmailEvent.received_at",
        primaryjoin="Job.id == foreign(EmailEvent.job_id)",
    )

    @property
    def h1b(self) -> dict:
        """H-1B history for this employer and what the posting says about sponsorship."""
        from backend import h1b

        session = object_session(self)
        return h1b.summary_for(session, self) if session else {}

    @property
    def confirmed_by_email(self) -> bool:
        """An application-confirmation email has been applied to this job."""
        return any(e.state == "applied" and e.event_type == "confirmation" for e in self.email_events)

    @property
    def email_updates(self) -> list:
        """Applied emails about this job, oldest first (confirmations, rejections, interviews, ...)."""
        return [e for e in self.email_events if e.state == "applied"]

    @property
    def pending_emails(self) -> int:
        return sum(1 for e in self.email_events if e.state == "pending")


class StatusHistory(Base):
    __tablename__ = "status_history"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    status = Column(String, nullable=False)
    changed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    # Set when the change came from an email (Inbox approval or auto-apply).
    email_event_id = Column(Integer, ForeignKey("email_events.id", ondelete="SET NULL"), nullable=True)

    job = relationship("Job", back_populates="history")
    email_event = relationship("EmailEvent", lazy="joined")

    @property
    def email_subject(self) -> str:
        return self.email_event.subject if self.email_event else ""


class OutreachContact(Base):
    __tablename__ = "outreach_contacts"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, default="")
    title = Column(String, default="")
    contact_type = Column(String, default="")  # Alumni / HR / Recruiter / In Role / Team / Other
    linkedin_url = Column(String, default="")
    message = Column(Text, default="")
    status = Column(String, default="Not Started")  # Not Started / Drafted / Sent / Replied / No Response
    notes = Column(String, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    job = relationship("Job", back_populates="outreach_contacts")


class AuthSession(Base):
    """A signed-in browser. The cookie holds a random token; only its SHA-256 is stored."""

    __tablename__ = "auth_sessions"

    id = Column(String, primary_key=True)  # sha256 hex of the session token
    created_at = Column(DateTime, nullable=False)  # naive UTC
    expires_at = Column(DateTime, nullable=False)  # naive UTC
    user_agent = Column(String, default="")


class EmailEvent(Base):
    """One application email: what it says, what it should change, and whether that was applied.

    Only metadata and extracted fields are stored, never the email body.
    """

    __tablename__ = "email_events"

    id = Column(Integer, primary_key=True)
    gmail_id = Column(String, nullable=False, unique=True)
    thread_id = Column(String, default="")
    received_at = Column(DateTime, nullable=False)  # naive UTC
    sender = Column(String, default="")
    subject = Column(String, default="")
    snippet = Column(String, default="")  # Gmail's ~200-char preview
    ref_ids = Column(String, default="")  # posting/requisition IDs found in the email (backend/refs.py)

    # From the LLM
    event_type = Column(String, default="other")  # confirmation | rejection | assessment | interview | offer | other
    company = Column(String, default="")
    role = Column(String, default="")
    confidence = Column(Float, default=0.0)
    summary = Column(String, default="")
    error = Column(String, default="")  # classification failure, shown in the Inbox

    # From matching
    proposed_action = Column(String, default="review")  # create | update | none | review
    proposed_status = Column(String, default="")
    reason = Column(String, default="")  # why matching chose that action
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)

    # Review state, plus what's needed to undo an applied change
    state = Column(String, nullable=False, default="pending")  # pending | applied | dismissed
    auto_applied = Column(Boolean, default=False)
    applied_at = Column(DateTime, nullable=True)
    prev_status = Column(String, default="")
    prev_status_changed_at = Column(DateTime, nullable=True)
    prev_company = Column(String, default="")  # job's company before this email cleaned it up
    created_job = Column(Boolean, default=False)

    # Deadline or appointment the email states (backend/deadlines.py)
    due_at = Column(DateTime, nullable=True)  # naive UTC
    due_has_time = Column(Boolean, default=False)
    due_kind = Column(String, default="")  # deadline | scheduled | undated (asks for action, no date) | ""

    created_at = Column(DateTime, nullable=False)  # naive UTC


class Deadline(Base):
    """Something due or scheduled: an assessment deadline, an interview time, a reminder."""

    __tablename__ = "deadlines"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True)
    email_event_id = Column(Integer, ForeignKey("email_events.id", ondelete="SET NULL"), nullable=True)
    kind = Column(String, default="other")  # assessment | interview | offer | other
    title = Column(String, default="")
    due_at = Column(DateTime, nullable=False)  # naive UTC; 11:59 PM local when has_time is False
    has_time = Column(Boolean, default=False)
    # No date given ("do this soon"). due_at then holds when it came in, for ordering.
    undated = Column(Boolean, default=False)
    scheduled = Column(Boolean, default=False)  # happens at due_at (an interview) vs. due by it
    notes = Column(String, default="")
    done = Column(Boolean, default=False)
    created_at = Column(DateTime, nullable=False)  # naive UTC

    job = relationship("Job", back_populates="deadlines")


class H1BEmployer(Base):
    """One employer's H-1B petition decisions in one fiscal year (USCIS H-1B Employer Data Hub)."""

    __tablename__ = "h1b_employers"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, index=True)  # as USCIS lists it, e.g. "GLOBEX SOLUTIONS LLC"
    norm = Column(String, nullable=False, index=True)  # email_ingest.norm_company(name)
    fiscal_year = Column(Integer, nullable=False, index=True)
    city = Column(String, default="")
    state = Column(String, default="")
    new_approved = Column(Integer, default=0)  # new employment: lottery (or cap-exempt) hires
    new_denied = Column(Integer, default=0)
    other_approved = Column(Integer, default=0)  # extensions, transfers, amendments
    other_denied = Column(Integer, default=0)


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)
