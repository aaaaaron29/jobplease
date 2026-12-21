"""Company-name cleanup: adopt the email's employer name over a scraped one, on high confidence.

All names are fictional, shaped like real scraped values (legal entities, domains,
careers subdomains, internal units, odd casing).
"""

from datetime import datetime

import pytest

from backend import crud, email_ingest
from backend.company_names import cleaner_name, looks_scraped
from backend.db import SessionLocal
from backend.models import EmailEvent, Job, StatusHistory
from backend.schemas import JobCreate


@pytest.mark.parametrize("current,email,conf,strong,expected", [
    ("Tiktak", "TikTak", 0.95, False, "TikTak"),                                    # casing only
    ("Vandelay Employment Company LLC", "Vandelay", 0.95, False, "Vandelay"),       # shorter, same word
    ("Kramerica (US-East)", "Kramerica", 0.95, False, "Kramerica"),                 # internal unit
    ("Recruiting by Kramerica", "Kramerica Group", 0.95, False, "Kramerica Group"),
    ("Careers-Wayneent", "Wayne Enterprises", 0.95, False, "Wayne Enterprises"),    # subdomain slug
    ("acmeinc.com", "Acme Inc", 0.95, False, "Acme Inc"),                           # domain
    ("0012 V.I. Holdings & Sons, L.L.C.", "Vandelay Industries", 0.95, True, "Vandelay Industries"),
    ("0012 V.I. Holdings & Sons, L.L.C.", "Vandelay Industries", 0.95, False, None),  # unrelated, weak match
    ("Hooli", "Hooli Search Labs", 0.95, False, None),     # clean current name; email isn't better
    ("UNC", "University of North Carolina", 0.95, False, None),  # acronym kept
    ("Globex", "Initech", 0.99, True, None),               # unrelated clean names never swap
    ("Careers-Wayneent", "Wayne Enterprises", 0.6, True, None),   # low confidence
    ("Careers-Wayneent", "wayneent.com", 0.95, True, None),        # email name is itself scraped-looking
])
def test_cleaner_name(current, email, conf, strong, expected):
    assert cleaner_name(current, email, conf, strong) == expected


def test_looks_scraped():
    for name in ("acmeinc.com", "0012 Acme, L.L.C.", "Careers-Acme", "Recruiting by Acme",
                 "Acme Company 19 - Acme Life", "Acme Corp. (US)", "acme insurance"):
        assert looks_scraped(name), name
    for name in ("Acme", "Acme Health", "TikTak", "UNC"):
        assert not looks_scraped(name), name


@pytest.fixture()
def db(anon_client):
    with SessionLocal() as session:
        session.query(StatusHistory).delete()
        session.query(EmailEvent).delete()
        session.query(Job).delete()
        session.commit()
        yield session


_n = iter(range(10_000))


def event(db, company, role, confidence=0.97, ref_ids="", event_type="confirmation"):
    e = EmailEvent(gmail_id=f"c{next(_n)}", received_at=datetime(2026, 11, 25, 15), sender="x@y.com",
                   subject=f"Thanks for applying to {company}", event_type=event_type, company=company,
                   role=role, confidence=confidence, ref_ids=ref_ids, created_at=datetime(2026, 11, 25))
    db.add(e)
    db.flush()
    email_ingest.propose(db, e)
    db.commit()
    return e


def test_confirmation_cleans_scraped_name_and_undo_restores(db):
    title = "Software Engineer I (Entry Level/ Early Careers)"
    job = crud.create_job(db, JobCreate(company="Careers-Wayneent", title=title, status="Applied",
                                        url="https://careers-wayneent.icims.com/jobs/1234/x/job"))
    e = event(db, "Wayne Enterprises", title)
    email_ingest.apply_event(db, e, auto=False, action="update", job_id=job.id, status="Applied")
    assert job.company == "Wayne Enterprises" and e.prev_company == "Careers-Wayneent"
    email_ingest.undo_event(db, e)
    assert job.company == "Careers-Wayneent"


def test_auto_applied_id_match_cleans_unrelated_scraped_name(db):
    job = crud.create_job(db, JobCreate(company="100 WE Holdings (Enterprise)", title="Clinical Data Analyst",
                                        status="Saved", url="https://wayne.wd1.myworkdayjobs.com/x/job/y/A_R100555123"))
    e = event(db, "Wayne Enterprises", "Clinical Data Analyst", ref_ids="R100555123")
    assert e.reason.startswith("same job ID")
    email_ingest.apply_event(db, e, auto=True)
    assert (job.company, job.status) == ("Wayne Enterprises", "Applied")


def test_hand_typed_names_are_never_changed(db):
    job = crud.create_job(db, JobCreate(company="Vandelay Employment Company LLC", title="Importer", status="Saved"))
    assert job.source == "manual"
    email_ingest.apply_event(db, event(db, "Vandelay", "Importer"), auto=True)
    assert job.company == "Vandelay Employment Company LLC"


def test_low_confidence_email_does_not_rename(db):
    job = crud.create_job(db, JobCreate(company="Tiktak", title="Backend Engineer", status="Saved",
                                        url="https://careers.tiktak.example/jobs/1"))
    email_ingest.apply_event(db, event(db, "TikTak", "Backend Engineer", confidence=0.7), auto=True)
    assert job.company == "Tiktak"


def test_clean_existing_previews_then_applies(db):
    job = crud.create_job(db, JobCreate(company="Kramerica (US-East)", title="Analyst", status="Saved",
                                        url="https://boards.greenhouse.io/kramerica/jobs/7654321"))
    e = event(db, "Kramerica", "Analyst")
    email_ingest.apply_event(db, e, auto=True)
    job.company = "Kramerica (US-East)"  # as if applied before the cleanup existed
    e.prev_company = ""
    db.commit()

    assert email_ingest.clean_existing_company_names(db) == [(job.id, "Kramerica (US-East)", "Kramerica", e.subject)]
    assert job.company == "Kramerica (US-East)"  # preview only
    email_ingest.clean_existing_company_names(db, apply=True)
    assert job.company == "Kramerica" and e.prev_company == "Kramerica (US-East)"
