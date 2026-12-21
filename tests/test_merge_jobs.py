"""Merging a duplicate job (typically one a confirmation email created) into another job.

Companies, titles, and IDs are fictional.
"""

from datetime import datetime

import pytest

from backend import crud, email_ingest
from backend.db import SessionLocal
from backend.models import EmailEvent, Job, OutreachContact, StatusHistory
from backend.schemas import JobCreate


@pytest.fixture()
def db(anon_client):
    with SessionLocal() as session:
        session.query(OutreachContact).delete()
        session.query(StatusHistory).delete()
        session.query(EmailEvent).delete()
        session.query(Job).delete()
        session.commit()
        yield session


_n = iter(range(10_000))


def email(db, event_type, company, role, job=None, received=datetime(2026, 11, 24, 12)):
    """An email applied through the normal pipeline (creates a job, or updates `job`)."""
    e = EmailEvent(
        gmail_id=f"m{next(_n)}", received_at=received, sender="x@example.com",
        subject=f"{event_type} {company}", event_type=event_type, company=company, role=role,
        confidence=0.95, ref_ids="R0456789" if event_type == "confirmation" else "",
        created_at=received,
    )
    db.add(e)
    db.flush()
    email_ingest.propose(db, e)
    if job is not None:
        email_ingest.apply_event(db, e, action="update", job_id=job.id, status=email_ingest.EVENT_STATUS[event_type])
    else:
        email_ingest.apply_event(db, e, action="create")
    return e


def manual(db, **kw):
    data = dict(company="Vandelay Industries", title="Import Analyst", status="Saved",
                url="https://vandelay.wd1.myworkdayjobs.com/x/job/NY/Import-Analyst_R0456789",
                location="New York, NY", date_applied="")
    data.update(kw)
    return crud.create_job(db, JobCreate(**data))


def test_merge_moves_emails_fills_blanks_and_deletes_duplicate(db):
    mine = manual(db, notes="Referred by a friend")
    dupe_email = email(db, "confirmation", "Vandelay", "Import Analyst I")
    dupe = db.get(Job, dupe_email.job_id)
    assert dupe.id != mine.id and dupe_email.created_job

    db.add(OutreachContact(job_id=dupe.id, name="Contact"))
    db.commit()
    merged = email_ingest.merge_jobs(db, dupe, mine)

    assert db.get(Job, dupe.id) is None
    assert merged.id == mine.id
    assert merged.company == "Vandelay Industries" and merged.location == "New York, NY"  # dst values kept
    assert merged.status == "Applied"  # Saved → Applied carried over from the email-created job
    assert merged.date_applied == "2026-11-24"
    assert "Referred by a friend" in merged.notes and "Added from email" in merged.notes
    assert "email" in merged.source.split() and "R0456789" in merged.ref_ids
    assert merged.confirmed_by_email
    assert [c.name for c in db.query(OutreachContact).filter_by(job_id=mine.id)] == ["Contact"]
    e = db.get(EmailEvent, dupe_email.id)
    assert e.job_id == mine.id and not e.created_job
    assert merged.history[-1].status == "Applied" and merged.history[-1].email_event_id == e.id


def test_undo_after_merge_restores_status_and_never_deletes_target(db):
    mine = manual(db)
    e = email(db, "confirmation", "Vandelay", "Import Analyst")
    email_ingest.merge_jobs(db, db.get(Job, e.job_id), mine)

    email_ingest.undo_event(db, db.get(EmailEvent, e.id))
    job = db.get(Job, mine.id)
    assert job is not None and job.status == "Saved"
    assert db.get(EmailEvent, e.id).state == "pending"


def test_merge_never_moves_status_backwards(db):
    mine = manual(db, status="Interview", date_applied="2026-11-20")
    e = email(db, "confirmation", "Vandelay", "Import Analyst")
    merged = email_ingest.merge_jobs(db, db.get(Job, e.job_id), mine)
    assert merged.status == "Interview"
    assert merged.date_applied == "2026-11-20"  # earlier date wins
    # Undoing the moved confirmation leaves the target's status alone.
    email_ingest.undo_event(db, db.get(EmailEvent, e.id))
    assert db.get(Job, mine.id).status == "Interview"


def test_rejection_on_duplicate_carries_over(db):
    mine = manual(db, status="Applied", date_applied="2026-11-23")
    conf = email(db, "confirmation", "Vandelay", "Import Analyst")
    dupe = db.get(Job, conf.job_id)
    rej = email(db, "rejection", "Vandelay", "Import Analyst", job=dupe, received=datetime(2026, 11, 25, 9))
    merged = email_ingest.merge_jobs(db, db.get(Job, dupe.id), mine)
    assert merged.status == "Rejected"
    email_ingest.undo_event(db, db.get(EmailEvent, rej.id))
    assert db.get(Job, mine.id).status == "Applied"


def test_merge_into_itself_is_refused(db):
    mine = manual(db)
    with pytest.raises(email_ingest.MergeError):
        email_ingest.merge_jobs(db, mine, mine)


def test_merge_route(client, db):
    mine = manual(db)
    e = email(db, "confirmation", "Vandelay", "Import Analyst")
    r = client.post(f"/api/jobs/{e.job_id}/merge", json={"into_id": mine.id})
    assert r.status_code == 200 and r.json()["id"] == mine.id and r.json()["status"] == "Applied"
    assert client.get(f"/api/jobs/{e.job_id}").status_code == 404
    assert client.post(f"/api/jobs/{mine.id}/merge", json={"into_id": mine.id}).status_code == 400
    assert client.post(f"/api/jobs/999999/merge", json={"into_id": mine.id}).status_code == 404
