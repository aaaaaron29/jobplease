"""URL capture merged with email capture (plan step 1.6).

Companies, titles, and IDs are fictional, but follow the formats seen in real ATS
emails and URLs: numeric requisition IDs ("Req. ID: 4821"), long numeric posting IDs,
Workday requisitions ("R0456789"), Lever/Ashby UUIDs, and Workable job numbers.
"""

from datetime import datetime

import pytest

from backend import email_ingest, refs
from backend.db import SessionLocal
from backend.models import EmailEvent, Job, StatusHistory
from backend.schemas import JobCreate
from backend import crud

UUID = "0a1b2c3d-1111-2222-3333-444455556666"
UUID_REF = "0A1B2C3D111122223333444455556666"


@pytest.fixture()
def db(anon_client):
    with SessionLocal() as session:
        session.query(StatusHistory).delete()
        session.query(EmailEvent).delete()
        session.query(Job).delete()
        session.commit()
        yield session


_n = iter(range(10_000))


def event(db, event_type, company, role="", ref_ids="", thread_id=""):
    e = EmailEvent(
        gmail_id=f"g{next(_n)}", thread_id=thread_id, received_at=datetime(2026, 11, 24, 12),
        sender="x@example.com", subject=f"{event_type} {company}", event_type=event_type,
        company=company, role=role, confidence=0.95, ref_ids=ref_ids, created_at=datetime(2026, 11, 24),
    )
    db.add(e)
    db.flush()
    email_ingest.propose(db, e)
    db.commit()
    return e


def saved_from_url(db, url, company, title):
    return crud.create_job(db, JobCreate(url=url, company=company, title=title, status="Saved"))


# ── Reference extraction ─────────────────────────────────────────────────────

@pytest.mark.parametrize("url,ref", [
    ("https://boards.greenhouse.io/acme/jobs/7012345", "7012345"),
    ("https://job-boards.greenhouse.io/acme/jobs/7012345?gh_src=abc", "7012345"),
    ("https://www.acme.com/careers?gh_jid=7012345", "7012345"),
    (f"https://jobs.lever.co/globex/{UUID}/apply", UUID_REF),
    (f"https://jobs.ashbyhq.com/initech/{UUID}", UUID_REF),
    ("https://umbrella.wd1.myworkdayjobs.com/en-US/Careers/job/Raleigh/Data-Scientist-I_R0456789", "R0456789"),
    ("https://www.amazon.jobs/en/jobs/12345678/software-development-engineer", "12345678"),
    ("https://www.linkedin.com/jobs/view/4123456789/", "4123456789"),
    ("https://www.linkedin.com/jobs/collections/recommended/?currentJobId=4123456789", "4123456789"),
    ("https://www.indeed.com/viewjob?jk=a1b2c3d4e5f6", "A1B2C3D4E5F6"),
    ("https://hooli.workable.com/jobs/5550001/candidates/xyz", "5550001"),
    ("https://example.com/careers", ""),
])
def test_ref_from_url(url, ref):
    assert refs.ref_from_url(url) == ref


def test_refs_from_email_text():
    assert refs.refs_from_text("the Business Analyst I (Req. ID: 4821) position") == {"4821"}
    assert refs.refs_from_text("Software Development Engineer (ID: 12345678).") == {"12345678"}
    assert "R0456789" in refs.refs_from_text("Job Application: Jane Doe - R0456789 Data Scientist I")
    assert refs.refs_from_text("https://hooli.workable.com/jobs/5550002/candidates/abc") == {"5550002"}
    assert refs.refs_from_text("Thanks for applying! We'll be in touch.") == set()


# ── Email ↔ pasted job ───────────────────────────────────────────────────────

def test_confirmation_moves_saved_job_to_applied_by_id(db):
    job = saved_from_url(db, "https://www.amazon.jobs/en/jobs/12345678/sde", "Initech", "SDE, Data Platform")
    assert (job.ref_ids, job.source) == ("12345678", "url")
    e = event(db, "confirmation", "Initech", "Software Development Engineer - Data", ref_ids="12345678")
    assert (e.proposed_action, e.job_id, e.proposed_status) == ("update", job.id, "Applied")
    assert e.reason.startswith("same job ID")
    email_ingest.apply_event(db, e)
    assert (job.status, job.source) == ("Applied", "email url")


def test_confirmation_matches_saved_job_by_similar_title(db):
    job = saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/7012345", "Acme", "Software Engineer I, Backend")
    e = event(db, "confirmation", "Acme", "Software Engineer I, Backend (Streaming Infra)")
    assert (e.proposed_action, e.job_id) == ("update", job.id)


def test_saved_match_ignored_for_unrelated_role(db):
    saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/7012345", "Acme", "Product Designer")
    e = event(db, "confirmation", "Acme", "Software Engineer I, Backend")
    assert (e.proposed_action, e.job_id) == ("create", None)


def test_short_id_match_requires_same_company(db):
    saved_from_url(db, "https://boards.greenhouse.io/other/jobs/4821", "Other Co", "Analyst")
    e = event(db, "confirmation", "Globex", "Business Analyst I", ref_ids="4821")
    assert (e.proposed_action, e.job_id) == ("create", None)


def test_rejection_matches_email_created_job_by_req_id(db):
    # The confirmation creates the job with a short requisition ID; the rejection carries the same ID.
    first = event(db, "confirmation", "Globex", "Business Analyst I", ref_ids="4821")
    job = email_ingest.apply_event(db, first)
    assert (job.ref_ids, job.source) == ("4821", "email")
    db.add(Job(company="Globex", title="Data Analyst", status="Applied"))  # a second job there
    db.commit()
    rejection = event(db, "rejection", "Globex Inc", "", ref_ids="4821")
    assert (rejection.proposed_action, rejection.job_id) == ("update", job.id)


def test_two_roles_stay_two_jobs_and_duplicates_stay_one(db):
    email_ingest.apply_event(db, event(db, "confirmation", "Hooli", "Associate Technical Program Analyst"))
    assert event(db, "confirmation", "Hooli", "Associate Program Analyst").proposed_action == "create"
    email_ingest.apply_event(db, event(db, "confirmation", "Initrode Ltd", "Software Engineer 1", ref_ids="5550002"))
    assert event(db, "confirmation", "Initrode", "Software Engineer 1").proposed_action == "none"


# ── Pasting a URL for a job that already exists ──────────────────────────────

def test_posting_matches_email_job_and_fill_only_blanks(db):
    job = email_ingest.apply_event(db, event(db, "confirmation", "Hooli", "Associate Program Analyst"))
    job.location = "Austin, TX"
    db.commit()

    url = f"https://jobs.lever.co/hooli/{UUID}"
    matches = email_ingest.posting_matches(db, url, "Hooli", "Associate Program Analyst", refs.ref_from_url(url))
    assert matches[0]["id"] == job.id and matches[0]["source"] == "email" and not matches[0]["already_tracked"]

    email_ingest.fill_from_posting(db, job, {
        "url": url, "title": "Different Title", "location": "Remote", "salary": "$70k", "description": "Full text",
    })
    assert job.title == "Associate Program Analyst"  # not overwritten
    assert job.location == "Austin, TX"  # not overwritten
    assert (job.salary, job.description, job.url) == ("$70k", "Full text", url)
    assert job.source == "email url" and UUID_REF in job.ref_ids


def test_email_first_then_paste_with_scraped_company_name(db):
    # The confirmation arrives first and creates the job under the employer's name; the
    # posting pasted later is scraped under the careers subdomain.
    job = email_ingest.apply_event(db, event(db, "confirmation", "Wayne Enterprises", "Data Analyst I"))
    url = "https://careers-wayneent.icims.com/jobs/1234/data-analyst-i/job"
    m = email_ingest.posting_matches(db, url, "Careers-Wayneent", "Data Analyst I", refs.ref_from_url(url))
    assert m and m[0]["id"] == job.id and m[0]["reason"] == "similar title at this company"


def test_email_first_then_paste_with_unrelated_company_name(db):
    title = "Clinical Data Analyst (Levels I, II & III) - Full Time"
    job = email_ingest.apply_event(db, event(db, "confirmation", "Wayne Enterprises", title))
    m = email_ingest.posting_matches(db, "https://x.example/jobs/1", "100 WE Holdings (Enterprise)", title, "")
    assert m and m[0]["id"] == job.id and "company name differs" in m[0]["reason"]


def test_unrelated_specific_title_not_matched_to_a_job_that_has_a_url(db):
    title = "Clinical Data Analyst (Levels I, II & III) - Full Time"
    saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/7012345", "Acme", title)
    assert email_ingest.posting_matches(db, "https://x.example/jobs/1", "Globex", title, "") == []


def test_matches_endpoint_for_manual_create(client, db):
    job = email_ingest.apply_event(db, event(db, "confirmation", "Kramerica Industries", "Junior Data Engineer"))
    r = client.post("/api/jobs/matches", json={"company": "Kramerica", "title": "Junior Data Engineer"})
    assert r.status_code == 200 and [x["id"] for x in r.json()] == [job.id]
    assert client.post("/api/jobs/matches", json={"company": "Globex", "title": "Chef"}).json() == []


def test_posting_already_tracked(db):
    job = saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/7012345", "Acme", "SWE")
    m = email_ingest.posting_matches(db, "https://boards.greenhouse.io/acme/jobs/7012345/", "", "", "7012345")
    assert m[0]["id"] == job.id and m[0]["already_tracked"]


def test_scrape_route_returns_matches(client, db, monkeypatch):
    from backend.routes import jobs as jobs_route

    job = email_ingest.apply_event(db, event(db, "confirmation", "Umbrella", "Data Scientist I", ref_ids="R0456789"))
    url = "https://umbrella.wd1.myworkdayjobs.com/en-US/Careers/job/Raleigh/Data-Scientist-I_R0456789"
    monkeypatch.setattr(jobs_route, "check_url", lambda u: None)
    monkeypatch.setattr(jobs_route, "scrape_job", lambda u: {"title": "Data Scientist I", "company": "Umbrella",
                                                            "url": u, "location": "Raleigh, NC"})
    r = client.post("/api/jobs/scrape", json={"url": url})
    assert r.status_code == 200
    body = r.json()
    assert body["ref_id"] == "R0456789"
    assert body["matches"][0]["id"] == job.id and body["matches"][0]["reason"].startswith("same job ID")

    r = client.post(f"/api/jobs/{job.id}/fill", json={"url": url, "location": "Raleigh, NC"})
    assert r.status_code == 200 and r.json()["location"] == "Raleigh, NC" and r.json()["source"] == "email url"


def test_history_shows_causing_email(client, db):
    job = email_ingest.apply_event(db, event(db, "confirmation", "Vehement", "Jr Software Developer"))
    history = client.get(f"/api/jobs/{job.id}").json()["history"]
    assert history[-1]["email_subject"] == "confirmation Vehement"


# ── Different company names for the same posting ─────────────────────────────
# Scraped pages sometimes name a legal entity or the career site's subdomain instead of
# the employer, e.g. "Careers-Wayneent" for "Wayne Enterprises".

def test_same_role_different_company_name_is_suggested_not_merged(db):
    title = "Clinical Data Analyst (Levels I, II & III) - Full Time"
    job = saved_from_url(db, "https://wayne.wd1.myworkdayjobs.com/x/job/y/Clinical-Analyst_R100123",
                         "100 WE Holdings (Enterprise)", title)
    job.status = "Applied"
    db.commit()
    e = event(db, "confirmation", "Wayne Enterprises", title)
    assert (e.proposed_action, e.job_id) == ("review", job.id)
    assert "company name differs" in e.reason
    assert not email_ingest.should_auto_apply(e)


def test_long_job_id_matches_across_company_names(db):
    job = saved_from_url(db, "https://wayne.wd1.myworkdayjobs.com/x/job/Gotham/Clinical-Analyst_R100555123",
                         "100 WE Holdings (Enterprise)", "Clinical Data Analyst")
    assert job.ref_ids == "R100555123"
    e = event(db, "confirmation", "Wayne Enterprises", "Clinical Data Analyst", ref_ids="R100555123")
    assert (e.proposed_action, e.job_id) == ("update", job.id)
    assert e.reason.startswith("same job ID (R100555123)")


def test_parenthetical_title_counts_as_specific(db):
    # Without its parenthetical this title is only 3 words, below the specificity bar.
    title = "Software Engineer I (Entry Level/ Early Careers)"
    job = saved_from_url(db, "https://careers-wayneent.icims.com/jobs/1234/software-engineer-i/job",
                         "Careers-Wayneent", title)
    job.status = "Applied"
    db.commit()
    e = event(db, "confirmation", "Wayne Enterprises", title)
    assert (e.proposed_action, e.job_id) == ("review", job.id)


def test_same_base_title_different_level_not_suggested(db):
    saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/1234567", "Acme",
                   "Software Engineer I (Entry Level/ Early Careers)")
    e = event(db, "confirmation", "Globex", "Software Engineer I (Backend Platform Team)")
    assert (e.proposed_action, e.job_id) == ("create", None)


def test_generic_title_elsewhere_is_not_suggested(db):
    saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/1234567", "Acme", "Software Engineer")
    e = event(db, "confirmation", "Globex", "Software Engineer")
    assert (e.proposed_action, e.job_id) == ("create", None)


def test_scraped_fields_are_html_unescaped(monkeypatch):
    from backend.scraper import orchestrator

    monkeypatch.setattr(orchestrator, "_scrape_job", lambda url: {
        "title": "Analyst (Levels I, II &amp;amp; III)", "company": "AT&amp;T", "url": "https://x.com/?a=1&amp;b=2"})
    r = orchestrator.scrape_job("https://x.com")
    assert (r["title"], r["company"]) == ("Analyst (Levels I, II & III)", "AT&T")
    assert r["url"] == "https://x.com/?a=1&amp;b=2"  # URLs untouched


# ── Tracking fields ──────────────────────────────────────────────────────────

def test_tracking_fields_manual_confirmed_then_rejected(client, db):
    job = saved_from_url(db, "https://www.amazon.jobs/en/jobs/12345678/sde", "Initech", "SDE - Data")
    out = client.get(f"/api/jobs/{job.id}").json()
    assert (out["confirmed_by_email"], out["email_updates"], out["pending_emails"]) == (False, [], 0)

    email_ingest.apply_event(db, event(db, "confirmation", "Initech", "SDE - Data", ref_ids="12345678"))
    pending = event(db, "rejection", "Initech", ref_ids="12345678")  # waiting in the Inbox
    out = client.get(f"/api/jobs/{job.id}").json()
    assert out["confirmed_by_email"] is True and out["source"] == "email url"
    assert [u["event_type"] for u in out["email_updates"]] == ["confirmation"]
    assert out["pending_emails"] == 1

    email_ingest.apply_event(db, pending)
    out = client.get(f"/api/jobs/{job.id}").json()
    assert [u["event_type"] for u in out["email_updates"]] == ["confirmation", "rejection"]
    assert (out["status"], out["pending_emails"]) == ("Rejected", 0)


def test_dismissed_emails_do_not_count(client, db):
    job = saved_from_url(db, "https://boards.greenhouse.io/acme/jobs/1234567", "Acme", "SWE")
    email_ingest.dismiss_event(db, event(db, "confirmation", "Acme", "SWE"))
    out = client.get(f"/api/jobs/{job.id}").json()
    assert (out["confirmed_by_email"], out["pending_emails"]) == (False, 0)


def test_manual_and_url_jobs_get_source_tags(client, db):
    assert client.post("/api/jobs", json={"company": "Acme", "title": "SWE"}).json()["source"] == "manual"
    r = client.post("/api/jobs", json={"company": "Acme", "title": "SWE",
                                       "url": "https://boards.greenhouse.io/acme/jobs/1234567"})
    assert (r.json()["source"], r.json()["ref_ids"]) == ("url", "1234567")
