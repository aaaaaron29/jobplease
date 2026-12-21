"""Timezone handling: UTC storage and API, calendar days in APP_TIMEZONE (Eastern by default)."""

from datetime import date, datetime

import pytest

from backend import email_ingest, timeutil
from backend.db import SessionLocal, engine
from backend.migrations import fix_email_dates_to_local
from backend.models import EmailEvent, Job, StatusHistory


@pytest.fixture()
def db(anon_client):
    with SessionLocal() as session:
        session.query(StatusHistory).delete()
        session.query(EmailEvent).delete()
        session.query(Job).delete()
        session.commit()
        yield session


@pytest.mark.parametrize("utc,local", [
    (datetime(2026, 11, 25, 2, 55), date(2026, 11, 24)),   # 9:55 PM EST the day before
    (datetime(2026, 11, 25, 5, 0), date(2026, 11, 25)),    # midnight EST
    (datetime(2026, 7, 15, 3, 30), date(2026, 7, 14)),     # 11:30 PM EDT (summer, UTC-4)
    (datetime(2026, 7, 15, 4, 30), date(2026, 7, 15)),     # 12:30 AM EDT
])
def test_local_date_handles_est_and_edt(utc, local):
    assert timeutil.local_date(utc) == local


def test_default_timezone_is_eastern():
    assert timeutil.tz().key == "America/New_York"


def _confirmation(db, received):
    e = EmailEvent(gmail_id=f"t{received.timestamp()}", received_at=received, sender="x@y.com",
                   subject="Thanks for applying", event_type="confirmation", company="Vandelay",
                   role="AI & Automation Engineer", confidence=0.97, created_at=received)
    db.add(e)
    db.flush()
    email_ingest.propose(db, e)
    db.commit()
    return e


def test_evening_application_is_dated_that_evening(db):
    # A confirmation at 02:55 UTC Nov 25 arrived at 9:55 PM EST Nov 24.
    job = email_ingest.apply_event(db, _confirmation(db, datetime(2026, 11, 25, 2, 55)))
    assert job.date_applied == "2026-11-24"


def test_api_datetimes_are_marked_utc(client, db):
    job = email_ingest.apply_event(db, _confirmation(db, datetime(2026, 11, 25, 2, 55)))
    out = client.get(f"/api/jobs/{job.id}").json()
    for value in (out["created_at"], out["updated_at"], out["status_changed_at"], out["history"][0]["changed_at"]):
        assert value.endswith("Z"), value
    assert out["email_updates"][0]["received_at"] == "2026-11-25T02:55:00Z"
    event = client.get("/api/email/events?state=applied").json()[0]
    assert event["received_at"] == "2026-11-25T02:55:00Z"


def test_settings_expose_timezone(client):
    assert client.get("/api/settings").json()["timezone"] == "America/New_York"


def test_goals_today_uses_app_timezone(client, db, monkeypatch):
    db.add(Job(company="A", title="x", status="Applied", date_applied="2026-11-24"))
    db.commit()
    # 10 PM Eastern on Nov 24 is already Nov 25 in UTC; the goals must still say "today" = Nov 24.
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 24))
    goals = client.get("/api/stats/goals").json()
    assert goals["today"] == 1 and goals["daily"][-1]["date"] == "2026-11-24"


def test_migration_redates_only_email_set_dates(db):
    received = datetime(2026, 11, 25, 2, 55)
    from_email = Job(company="Vandelay", title="AI Engineer", status="Applied", date_applied="2026-11-25")
    typed = Job(company="Typed", title="SWE", status="Applied", date_applied="2026-11-25")
    db.add_all([from_email, typed])
    db.flush()
    db.add_all([
        EmailEvent(gmail_id="m1", received_at=received, event_type="confirmation", company="Vandelay",
                   state="applied", created_job=True, job_id=from_email.id, created_at=received),
        # A confirmation linked to a job whose date was typed by hand (not created by the email).
        EmailEvent(gmail_id="m2", received_at=received, event_type="confirmation", company="Typed",
                   state="applied", created_job=False, prev_status="Applied", job_id=typed.id, created_at=received),
    ])
    db.commit()
    with engine.begin() as conn:
        fix_email_dates_to_local(conn)
    db.expire_all()
    assert db.get(Job, from_email.id).date_applied == "2026-11-24"
    assert db.get(Job, typed.id).date_applied == "2026-11-25"
