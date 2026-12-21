"""Upcoming: due dates read from emails, the Deadline rows they create, and the API.

Companies and dates are fictional. APP_TIMEZONE is the default America/New_York.
"""

from datetime import datetime

import pytest

from backend import crud, deadlines, email_ingest, email_poller, llm
from backend.db import SessionLocal
from backend.models import Deadline, EmailEvent, Job, StatusHistory
from backend.schemas import JobCreate


@pytest.fixture()
def db(anon_client):
    with SessionLocal() as session:
        session.query(Deadline).delete()
        session.query(StatusHistory).delete()
        session.query(EmailEvent).delete()
        session.query(Job).delete()
        session.commit()
        yield session


def classification(event_type="assessment", due_kind="deadline", date="2027-01-11", time="23:59", zone="CST"):
    return llm.EmailClassification(
        is_job_application_email=True, event_type=event_type, company="Globex", role="Data Analyst",
        job_reference="", confidence=0.95, summary="", due_kind=due_kind, due_date=date, due_time=time,
        due_timezone=zone,
    )


# ── Parsing ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("date,time,zone,expected_utc,has_time", [
    ("2027-01-11", "23:59", "CST", datetime(2027, 1, 12, 5, 59), True),
    ("2027-07-11", "14:00", "CST", datetime(2027, 7, 11, 19, 0), True),  # "CST" in summer means Central time
    ("2027-01-11", "14:00", "ET", datetime(2027, 1, 11, 19, 0), True),
    ("2027-01-11", "14:00", "PT", datetime(2027, 1, 11, 22, 0), True),
    ("2027-01-11", "14:00", "UTC+1", datetime(2027, 1, 11, 13, 0), True),
    ("2027-01-11", "14:00", "", datetime(2027, 1, 11, 19, 0), True),  # no zone: APP_TIMEZONE
    ("2027-01-11", "14:00", "Mars Standard", datetime(2027, 1, 11, 19, 0), True),  # unknown: APP_TIMEZONE
    ("2027-01-11", "", "", datetime(2027, 1, 12, 4, 59), False),  # whole day: 11:59 PM local
    ("2027-01-11", "noon", "", datetime(2027, 1, 12, 4, 59), False),
])
def test_resolve(date, time, zone, expected_utc, has_time):
    assert deadlines.resolve(date, time, zone) == (expected_utc, has_time)


@pytest.mark.parametrize("bad", ["", "Jan 11", "2027-13-01"])
def test_resolve_rejects_bad_dates(bad):
    assert deadlines.resolve(bad) is None


def test_classification_stored_on_email_only_when_plausible():
    e = EmailEvent(received_at=datetime(2026, 11, 27, 23, 36))
    deadlines.set_from_classification(e, classification())
    assert e.due_at == datetime(2027, 1, 12, 5, 59) and e.due_has_time and e.due_kind == "deadline"

    for nothing in (classification(due_kind="none"), classification(event_type="rejection")):
        deadlines.set_from_classification(e, nothing)
        assert e.due_at is None and e.due_kind == ""

    # Asked to act but no date, or a date that can't be right: kept as "do this soon".
    for no_date in (classification(due_kind="undated", date=""), classification(date="2025-01-01"),
                    classification(date="2029-01-01"), classification(date="soon")):
        deadlines.set_from_classification(e, no_date)
        assert e.due_at is None and e.due_kind == "undated"


# ── Applied emails create deadlines; undo and merge keep them consistent ─────

def dated_email(db, job=None, event_type="assessment", due=datetime(2027, 1, 12, 5, 59)):
    e = EmailEvent(gmail_id=f"g{datetime.now().timestamp()}", received_at=datetime(2026, 11, 27, 23),
                   sender="recruiting@jobalerts.globex.com", subject="You are invited to our screening process",
                   event_type=event_type, company="Globex", role="Data Analyst", confidence=0.93,
                   due_at=due, due_has_time=True, due_kind="deadline", created_at=datetime(2026, 11, 27, 23))
    db.add(e)
    db.flush()
    email_ingest.propose(db, e)
    db.commit()
    return e


def test_apply_creates_deadline_and_undo_removes_it(db):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied"))
    e = dated_email(db)
    email_ingest.apply_event(db, e, action="update", job_id=job.id, status="Assessment")
    d = db.query(Deadline).one()
    assert (d.job_id, d.kind, d.title, d.due_at, d.has_time) == (job.id, "assessment", "Assessment due",
                                                                  datetime(2027, 1, 12, 5, 59), True)
    assert [x.id for x in db.get(Job, job.id).deadlines] == [d.id]

    email_ingest.undo_event(db, db.get(EmailEvent, e.id))
    assert db.query(Deadline).count() == 0


def test_interview_time_title(db):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied"))
    e = dated_email(db, event_type="interview")
    e.due_kind = "scheduled"
    email_ingest.apply_event(db, e, action="update", job_id=job.id, status="Interview")
    d = db.query(Deadline).one()
    assert d.title == "Interview" and d.scheduled


def test_undated_email_creates_do_soon_item(db, client):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied"))
    e = dated_email(db, due=None)
    e.due_kind = "undated"
    db.commit()
    assert client.get("/api/deadlines/pending-emails").json() == {"count": 1}
    email_ingest.apply_event(db, e, action="update", job_id=job.id, status="Assessment")
    d = db.query(Deadline).one()
    assert (d.undated, d.title, d.due_at, d.has_time) == (True, "Take assessment", e.received_at, False)
    out = client.get("/api/deadlines").json()[0]
    assert out["undated"] is True and out["local_date"] == "" and out["local_time"] == ""

    # Giving it a date makes it a normal deadline; clearing the date makes it undated again.
    r = client.patch(f"/api/deadlines/{d.id}", json={"date": "2027-01-11"}).json()
    assert r["undated"] is False and r["local_date"] == "2027-01-11"
    r = client.patch(f"/api/deadlines/{d.id}", json={"date": ""}).json()
    assert r["undated"] is True and r["local_date"] == ""

    email_ingest.undo_event(db, db.get(EmailEvent, e.id))
    assert db.query(Deadline).count() == 0


def test_one_do_soon_item_per_job_and_a_date_replaces_it(db):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied"))
    for _ in range(2):  # invite, then a reminder
        e = dated_email(db, due=None)
        e.due_kind = "undated"
        email_ingest.apply_event(db, e, action="update", job_id=job.id, status="Assessment")
    assert db.query(Deadline).count() == 1

    dated = dated_email(db)
    email_ingest.apply_event(db, dated, action="update", job_id=job.id, status="Assessment")
    d = db.query(Deadline).one()
    assert not d.undated and d.email_event_id == dated.id


def test_merge_moves_deadlines(db):
    mine = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied",
                                         url="https://boards.greenhouse.io/globex/jobs/7012345"))
    dupe = crud.create_job(db, JobCreate(company="Globex Corporation", title="", status="Applied"))
    e = dated_email(db)
    email_ingest.apply_event(db, e, action="update", job_id=dupe.id, status="Assessment")
    email_ingest.merge_jobs(db, db.get(Job, dupe.id), db.get(Job, mine.id))
    assert db.query(Deadline).one().job_id == mine.id


def test_backfill_finds_dates_in_stored_emails(db, monkeypatch):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied"))
    e = dated_email(db, due=None)
    e.due_kind = ""
    email_ingest.apply_event(db, e, action="update", job_id=job.id, status="Assessment")
    assert db.query(Deadline).count() == 0

    monkeypatch.setattr(email_poller, "_get_message", lambda *a, **k: {"payload": {}})
    stats = email_poller.backfill_deadlines(db, service=object(), classify=lambda *a: classification())
    assert stats == {"checked": 1, "dated": 1, "undated": 0}
    assert db.query(Deadline).one().job_id == job.id
    # Only events not yet given a date (or marked undated) are re-checked.
    assert email_poller.backfill_deadlines(db, service=object(), classify=lambda *a: classification()) == \
        {"checked": 0, "dated": 0, "undated": 0}


def test_backfill_marks_no_date_asks(db, monkeypatch):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Applied"))
    e = dated_email(db, event_type="interview", due=None)
    e.due_kind = ""
    email_ingest.apply_event(db, e, action="update", job_id=job.id, status="Interview")
    monkeypatch.setattr(email_poller, "_get_message", lambda *a, **k: {"payload": {}})
    undated = lambda *a: classification(event_type="interview", due_kind="undated", date="", time="", zone="")
    assert email_poller.backfill_deadlines(db, service=object(), classify=undated) == \
        {"checked": 1, "dated": 0, "undated": 1}
    d = db.query(Deadline).one()
    assert d.undated and d.title == "Schedule interview" and not d.scheduled
    assert email_poller.backfill_deadlines(db, service=object(), classify=undated)["checked"] == 0


# ── API ──────────────────────────────────────────────────────────────────────

def test_api_crud(client, db):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst", status="Interview"))
    r = client.post("/api/deadlines", json={"job_id": job.id, "kind": "interview", "date": "2027-01-11",
                                            "time": "14:00", "title": "Panel interview"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["due_at"] == "2027-01-11T19:00:00Z" and d["local_time"] == "14:00" and d["job_company"] == "Globex"

    whole_day = client.post("/api/deadlines", json={"kind": "other", "date": "2027-01-05"}).json()
    assert whole_day["has_time"] is False and whole_day["local_date"] == "2027-01-05" and whole_day["job_id"] is None

    listed = client.get("/api/deadlines").json()
    assert [x["id"] for x in listed] == [whole_day["id"], d["id"]]  # soonest first

    r = client.patch(f"/api/deadlines/{d['id']}", json={"time": "15:30", "done": True}).json()
    assert r["local_date"] == "2027-01-11" and r["local_time"] == "15:30" and r["done"] is True
    assert [x["id"] for x in client.get("/api/deadlines?include_done=false").json()] == [whole_day["id"]]

    assert client.post("/api/deadlines", json={"date": "next week"}).status_code == 422
    no_date = client.post("/api/deadlines", json={"kind": "assessment"}).json()
    assert no_date["undated"] is True and no_date["title"] == "Take assessment"
    client.delete(f"/api/deadlines/{no_date['id']}")
    assert client.post("/api/deadlines", json={"job_id": 999999, "date": "2027-01-05"}).status_code == 404
    assert client.delete(f"/api/deadlines/{d['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job.id}").json()["deadlines"] == []


def test_bulk_deleted_job_hides_its_deadlines(client, db):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst"))
    client.post("/api/deadlines", json={"job_id": job.id, "date": "2027-01-11"})
    client.post("/api/jobs/bulk/delete", json={"ids": [job.id]})
    assert client.get("/api/deadlines").json() == []
