"""Pydantic schemas for request/response."""

from datetime import datetime
from typing import Optional
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer, field_validator

from backend.timeutil import iso_utc

# Datetimes are stored as naive UTC; send them with a "Z" so browsers never read them as local time.
UTCDatetime = Annotated[datetime, PlainSerializer(iso_utc, return_type=str)]


class JobBase(BaseModel):
    title: str = ""
    company: str = ""
    location: str = ""
    work_mode: str = ""
    salary: str = ""
    description: str = ""
    summary: str = ""
    date_posted: str = ""
    url: str = ""
    status: str = "Saved"
    date_applied: str = ""
    notes: str = ""
    resume_version: str = ""
    priority: int = 3


class JobCreate(JobBase):
    pass


class JobUpdate(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    work_mode: Optional[str] = None
    salary: Optional[str] = None
    description: Optional[str] = None
    summary: Optional[str] = None
    date_posted: Optional[str] = None
    url: Optional[str] = None
    status: Optional[str] = None
    date_applied: Optional[str] = None
    notes: Optional[str] = None
    resume_version: Optional[str] = None
    priority: Optional[int] = None
    h1b_name: Optional[str] = None  # "" = match by company name, "-" = hide H-1B info


class StatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: str
    changed_at: UTCDatetime
    email_subject: str = ""  # set when an email caused the change


class EmailUpdateOut(BaseModel):
    """An applied email about a job (subject and type only; bodies are never stored)."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_type: str
    received_at: UTCDatetime
    subject: str = ""


class DeadlineBrief(BaseModel):
    """A deadline or appointment on a job (the full list is /api/deadlines)."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str = "other"
    title: str = ""
    due_at: UTCDatetime
    has_time: bool = False
    scheduled: bool = False
    undated: bool = False
    done: bool = False


class JobOut(JobBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: UTCDatetime
    updated_at: UTCDatetime
    status_changed_at: UTCDatetime
    ref_ids: str = ""
    source: str = ""
    history: list[StatusHistoryOut] = []
    confirmed_by_email: bool = False
    email_updates: list[EmailUpdateOut] = []
    pending_emails: int = 0
    deadlines: list[DeadlineBrief] = []
    h1b_name: str = ""
    h1b: dict = {}  # backend/h1b.py summary_for

    @field_validator("ref_ids", "source", "h1b_name", mode="before")
    @classmethod
    def _none_to_empty(cls, v):
        return v or ""


class PostingFill(BaseModel):
    """Scraped posting fields used to fill an existing job's blanks."""
    title: str = ""
    company: str = ""
    location: str = ""
    work_mode: str = ""
    salary: str = ""
    description: str = ""
    summary: str = ""
    date_posted: str = ""
    url: str = ""


class ScrapeRequest(BaseModel):
    url: str


class BulkStatusRequest(BaseModel):
    ids: list[int]
    status: str


class MergeRequest(BaseModel):
    into_id: int


class BulkDeleteRequest(BaseModel):
    ids: list[int]


class SettingUpdate(BaseModel):
    value: str


class OutreachContactCreate(BaseModel):
    job_id: int
    name: str = ""
    title: str = ""
    contact_type: str = ""
    linkedin_url: str = ""
    message: str = ""
    status: str = "Not Started"
    notes: str = ""


class OutreachContactUpdate(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    contact_type: Optional[str] = None
    linkedin_url: Optional[str] = None
    message: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class OutreachContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    job_id: int
    name: str
    title: str
    contact_type: str
    linkedin_url: str
    message: str
    status: str
    notes: str
    created_at: UTCDatetime


class OutreachJobOut(BaseModel):
    job_id: int
    title: str
    company: str
    location: str
    work_mode: str
    status: str
    date_applied: str
    url: str
    description: str
    contacts: list[OutreachContactOut]
