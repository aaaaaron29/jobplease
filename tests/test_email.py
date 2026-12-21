"""Email capture (plan step 1.4): prefilter, matching, apply/undo, poller, and Inbox API.

Gmail and the LLM are faked; nothing hits the network.
"""

import base64
from datetime import datetime

import pytest

from backend import crud, email_ingest, email_poller, llm
from backend.db import SessionLocal
from backend.models import EmailEvent, Job, StatusHistory


@pytest.fixture()
def db(anon_client):  # anon_client runs init_db
    with SessionLocal() as session:
        session.query(StatusHistory).delete()
        session.query(EmailEvent).delete()
        session.query(Job).delete()
        for key in ("gmail_history_id", "email_auto_apply", "email_last_error"):
            crud.set_setting(session, key, "")
        session.commit()
        yield session


def make_job(db, company, title, status="Applied"):
    job = Job(company=company, title=title, status=status)
    db.add(job)
    db.commit()
    return job


_n = iter(range(10_000))


def make_event(db, event_type, company, role="", confidence=0.95, thread_id=""):
    event = EmailEvent(
        gmail_id=f"m{next(_n)}", thread_id=thread_id, received_at=datetime(2026, 11, 20, 12),
        sender="no-reply@greenhouse.io", subject="Your application", event_type=event_type,
        company=company, role=role, confidence=confidence, created_at=datetime(2026, 11, 20, 12),
    )
    db.add(event)
    db.flush()
    email_ingest.propose(db, event)
    db.commit()
    return event


# â”€â”€ Prefilter â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@pytest.mark.parametrize("sender,subject,snippet,expected", [
    ("Stripe <no-reply@greenhouse.io>", "Thanks!", "", True),
    ("jobs@us.greenhouse-mail.io", "Hello", "", True),
    ("Acme Talent <talent@acme.com>", "Thank you for applying to Acme", "", True),
    ("hr@acme.com", "Update", "Unfortunately we will not be moving forward", True),
    ("news@substack.com", "This week in tech", "Ten links", False),
    ("jobs-noreply@linkedin.com", "15 new jobs for Software Engineer", "", False),
    ("jobs-noreply@linkedin.com", "Your application was sent to Acme", "", True),
    # Generic no-reply sender, no list phrase in the subject or the start of the body.
    ("Globex Recruiters <donotreply@invalidemail.com>", "Application Status Update from GLOBEX INC",
     "Dear Jane: This email has been automatically created by GLOBEX INC to notify you that after careful review", True),
    ("hr@acme.com", "Quick note", "We regret to inform you that the position has closed", True),
    ("deals@shop.com", "50% off this weekend only", "Our best offer yet", False),
    ("no-reply@harver.com", "Your next step", "", True),  # assessment platform sender
    ("talent@acme.com", "Invitation", "Please complete the virtual assessment by Friday", True),
    # Employer's own job-alert domain, screening invite with no "application" wording.
    ("Globex <recruiting@jobalerts.careers.globex.com>", "Congratulations! You are invited to our screening process",
     "Hi Jane, Thanks for your interest in joining us as a Data Analyst Graduate.", True),
    ("talent@acme.com", "Next step: pre-screen questions", "", True),
    ("news@substack.com", "Screen time tips for the holidays", "", True),  # accepted noise: the LLM dismisses it
])
def test_prefilter(sender, subject, snippet, expected):
    assert email_ingest.prefilter(sender, subject, snippet) is expected


# â”€â”€ Status rules â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@pytest.mark.parametrize("current,new,expected", [
    ("Saved", "Applied", True),
    ("Applied", "Interview", True),
    ("Interview", "Applied", False),  # never backwards
    ("Offer", "Interview", False),
    ("Applied", "Rejected", True),
    ("Rejected", "Interview", False),  # nothing moves out of Rejected automatically
    ("Ghosted", "Interview", True),
    ("Applied", "Applied", False),
    ("Applied", "Assessment", True),
    ("Assessment", "Interview", True),
    ("Phone Screen", "Assessment", False),  # never backwards
    ("Assessment", "Rejected", True),
])
def test_advances(current, new, expected):
    assert email_ingest.advances(current, new) is expected


def test_company_normalisation():
    assert email_ingest.same_company("Stripe, Inc.", "stripe")
    assert email_ingest.same_company("Stripe", "Stripe Payments")
    assert not email_ingest.same_company("Meta", "Metabase")
    assert not email_ingest.same_company("", "Acme")


# â”€â”€ Matching â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def test_new_confirmation_proposes_create(db):
    e = make_event(db, "confirmation", "Stripe", "Software Engineer")
    assert (e.proposed_action, e.proposed_status, e.job_id) == ("create", "Applied", None)


def test_unmatched_rejection_goes_to_review(db):
    assert make_event(db, "rejection", "Stripe").proposed_action == "review"


def test_single_job_match_proposes_update(db):
    job = make_job(db, "Stripe Inc", "Backend Engineer")
    e = make_event(db, "rejection", "Stripe", "")
    assert (e.proposed_action, e.proposed_status, e.job_id) == ("update", "Rejected", job.id)


def test_status_not_moved_backwards(db):
    make_job(db, "Stripe", "Backend Engineer", status="Interview")
    assert make_event(db, "confirmation", "Stripe", "Backend Engineer").proposed_action == "none"


def test_several_roles_pick_clear_winner(db):
    make_job(db, "Stripe", "Backend Engineer")
    target = make_job(db, "Stripe", "Data Scientist")
    e = make_event(db, "interview", "Stripe", "Data Scientist, Payments")
    assert (e.proposed_action, e.job_id) == ("update", target.id)


def test_several_roles_ambiguous_goes_to_review(db):
    make_job(db, "Stripe", "Software Engineer, Backend")
    make_job(db, "Stripe", "Software Engineer, Frontend")
    assert make_event(db, "rejection", "Stripe", "").proposed_action == "review"


def test_thread_links_to_earlier_match(db):
    make_job(db, "Stripe", "Software Engineer, Backend")
    target = make_job(db, "Stripe", "Software Engineer, Frontend")
    first = make_event(db, "confirmation", "Stripe", "Software Engineer, Frontend", thread_id="t1")
    assert first.job_id == target.id
    later = make_event(db, "rejection", "Stripe", "", thread_id="t1")
    assert (later.proposed_action, later.job_id) == ("update", target.id)


# â”€â”€ Apply / undo â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def test_apply_create_then_undo_removes_job(db):
    e = make_event(db, "confirmation", "Stripe", "Software Engineer")
    job = email_ingest.apply_event(db, e)
    assert (job.company, job.title, job.status, job.date_applied) == ("Stripe", "Software Engineer", "Applied", "2026-11-20")
    assert db.query(StatusHistory).filter_by(email_event_id=e.id).count() == 1
    email_ingest.undo_event(db, e)
    assert db.get(Job, job.id) is None
    assert e.state == "pending"


def test_apply_update_then_undo_restores_status(db):
    job = make_job(db, "Stripe", "Backend Engineer")
    e = make_event(db, "rejection", "Stripe")
    email_ingest.apply_event(db, e)
    assert job.status == "Rejected"
    email_ingest.undo_event(db, e)
    assert job.status == "Applied"
    assert db.query(StatusHistory).filter_by(email_event_id=e.id).count() == 0


def test_undo_refuses_after_manual_status_change(db):
    job = make_job(db, "Stripe", "Backend Engineer")
    e = make_event(db, "rejection", "Stripe")
    email_ingest.apply_event(db, e)
    job.status = "Offer"
    db.commit()
    with pytest.raises(email_ingest.ApplyError, match="changed since"):
        email_ingest.undo_event(db, e)


def test_sibling_confirmation_becomes_no_change_after_approval(db):
    first = make_event(db, "confirmation", "Initech", "Software Development Engineer")
    second = make_event(db, "confirmation", "Initech.com", "Software Development Engineer")
    assert first.proposed_action == second.proposed_action == "create"
    job = email_ingest.apply_event(db, first)
    email_ingest.refresh_pending(db)
    assert (second.proposed_action, second.job_id) == ("none", job.id)


def test_confirmation_for_different_role_is_new_application(db):
    # Two similar titles (~83% alike) at one company are two applications.
    make_job(db, "Hooli", "Associate Technical Program Analyst")
    e = make_event(db, "confirmation", "Hooli", "Associate Program Analyst")
    assert (e.proposed_action, e.job_id) == ("create", None)


def test_confirmation_for_same_role_is_duplicate(db):
    job = make_job(db, "Initrode Ltd", "Software Engineer 1")
    e = make_event(db, "confirmation", "Initrode", "Software Engineer 1")
    assert (e.proposed_action, e.job_id) == ("none", job.id)


def test_rejection_still_matches_loosely(db):
    job = make_job(db, "Hooli", "Associate Technical Program Analyst")
    e = make_event(db, "rejection", "Hooli", "Program Analyst")
    assert (e.proposed_action, e.job_id) == ("update", job.id)


def test_assessment_email_moves_job_to_assessment(db):
    job = make_job(db, "Vandelay", "QA Engineer")
    e = make_event(db, "assessment", "Vandelay")
    assert (e.proposed_action, e.proposed_status, e.job_id) == ("update", "Assessment", job.id)
    assert not email_ingest.should_auto_apply(e)  # waits for approval, like interviews
    email_ingest.apply_event(db, e)
    assert job.status == "Assessment"
    email_ingest.undo_event(db, e)
    assert job.status == "Applied"


def test_migration_promotes_jobs_with_assessment_emails(db):
    from backend.db import engine
    from backend.migrations import promote_assessed_jobs

    assessed = make_job(db, "Vandelay", "QA Engineer")
    untouched = make_job(db, "Kramerica", "Analyst")
    # An assessment email applied before the status existed: the job stayed at Applied.
    e = make_event(db, "assessment", "Vandelay")
    e.state, e.proposed_action, e.prev_status = "applied", "none", "Applied"
    db.commit()
    with engine.begin() as conn:
        promote_assessed_jobs(conn)
    db.expire_all()
    assert (db.get(Job, assessed.id).status, db.get(Job, untouched.id).status) == ("Assessment", "Applied")
    email_ingest.undo_event(db, db.get(EmailEvent, e.id))  # undo still works after the migration
    assert db.get(Job, assessed.id).status == "Applied"


def test_auto_apply_rules(db):
    make_job(db, "Stripe", "Backend Engineer")
    assert email_ingest.should_auto_apply(make_event(db, "confirmation", "Acme", "Engineer"))
    assert email_ingest.should_auto_apply(make_event(db, "rejection", "Stripe"))
    assert not email_ingest.should_auto_apply(make_event(db, "rejection", "Stripe", confidence=0.6))
    assert not email_ingest.should_auto_apply(make_event(db, "interview", "Stripe"))  # always reviewed
    assert not email_ingest.should_auto_apply(make_event(db, "rejection", "Unknown Co"))  # review


# â”€â”€ Poller â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


class FakeGmail:
    """Just enough of the Gmail API client for the poller: users().messages()/history()/getProfile()."""

    def __init__(self, messages, history_id="100"):
        self.messages_by_id = {m["id"]: m for m in messages}
        self.history_id = history_id
        self.added = []  # message ids the history API reports as new
        self.full_fetches = []
        self._call = None

    def users(self): return self
    def messages(self): return self
    def history(self): return self

    def getProfile(self, userId):
        self._call = ("profile",)
        return self

    def list(self, userId, **kw):
        self._call = ("history",) if "startHistoryId" in kw else ("list",)
        return self

    def get(self, userId, id, format, **kw):
        self._call = ("get", id, format)
        return self

    def execute(self):
        kind = self._call[0]
        if kind == "profile":
            return {"historyId": self.history_id, "emailAddress": "careers@example.com"}
        if kind == "list":  # newest first, like Gmail
            return {"messages": [{"id": i} for i in reversed(list(self.messages_by_id))]}
        if kind == "history":
            added = [{"messagesAdded": [{"message": {"id": i}}]} for i in self.added]
            return {"history": added, "historyId": self.history_id}
        _, mid, fmt = self._call
        m = self.messages_by_id[mid]
        msg = {"id": mid, "threadId": "t-" + mid, "labelIds": m.get("labels", ["INBOX"]),
               "internalDate": "1763640000000", "snippet": m.get("snippet", ""),
               "payload": {"headers": [{"name": "From", "value": m["from"]}, {"name": "Subject", "value": m["subject"]}]}}
        if fmt == "full":
            self.full_fetches.append(mid)
            msg["payload"]["mimeType"] = "text/plain"
            msg["payload"]["body"] = {"data": _b64(m.get("body", ""))}
        return msg


def fake_classify(sender, subject, received, body):
    if "newsletter" in body:
        return llm.EmailClassification(is_job_application_email=False, event_type="other", company="",
                                       role="", job_reference="", confidence=0.9, summary="Newsletter")
    company = body.split("company=")[1].split()[0]
    event = body.split("event=")[1].split()[0]
    return llm.EmailClassification(is_job_application_email=True, event_type=event, company=company,
                                   role="Software Engineer", job_reference="", confidence=0.95, summary=f"{event} from {company}")


@pytest.fixture()
def gmail_fake():
    return FakeGmail([
        {"id": "a1", "from": "no-reply@greenhouse.io", "subject": "Thanks for applying", "body": "company=Stripe event=confirmation"},
        {"id": "a2", "from": "friend@example.com", "subject": "Lunch?", "body": "tomorrow?"},
        {"id": "a3", "from": "jobs@lever.co", "subject": "Your application", "body": "a newsletter, really"},
        {"id": "a4", "from": "careers@acme.com", "subject": "Your application", "labels": ["SENT"], "body": "company=Acme event=confirmation"},
        {"id": "a5", "from": "no-reply@ashbyhq.com", "subject": "Verify your email", "body": "company=Acme event=other"},
        {"id": "a6", "from": "no-reply@us.greenhouse-mail.io", "subject": "We've received your application",
         "labels": ["SPAM"], "body": "company=Globex event=confirmation"},
    ])


def _poll(db, fake):
    return email_poller.poll(db, service=fake, classify=fake_classify)


def test_first_poll_backfills_and_filters(db, gmail_fake):
    stats = _poll(db, gmail_fake)
    assert stats["status"] == "ok"
    # a2 failed the prefilter, a4 is SENT; a6 is in spam but still checked (ATS mail lands there)
    assert gmail_fake.full_fetches == ["a1", "a3", "a5", "a6"]
    assert stats["classified"] == 4 and stats["pending"] == 2
    pending = db.query(EmailEvent).filter_by(state="pending").order_by(EmailEvent.gmail_id).all()
    assert [(p.company, p.proposed_action) for p in pending] == [("Stripe", "create"), ("Globex", "create")]
    assert db.query(EmailEvent).filter_by(gmail_id="a3").one().state == "dismissed"  # not about an application
    assert db.query(EmailEvent).filter_by(gmail_id="a5").one().state == "dismissed"  # not a status update
    assert crud.get_setting(db, "gmail_history_id") == "100"


def test_second_poll_uses_history_and_dedupes(db, gmail_fake):
    _poll(db, gmail_fake)
    gmail_fake.messages_by_id["b1"] = {"id": "b1", "from": "no-reply@greenhouse.io", "subject": "Update",
                                       "body": "company=Stripe event=rejection"}
    gmail_fake.added = ["a1", "b1"]  # a1 is already stored
    gmail_fake.history_id = "150"
    stats = _poll(db, gmail_fake)
    assert stats["fetched"] == 1 and stats["classified"] == 1
    assert crud.get_setting(db, "gmail_history_id") == "150"


def test_rescan_picks_up_previously_skipped_mail(db, gmail_fake, monkeypatch):
    _poll(db, gmail_fake)
    assert not db.query(EmailEvent).filter_by(gmail_id="a2").count()  # skipped by the prefilter
    monkeypatch.setattr(email_ingest, "prefilter", lambda *a: True)  # simulate a wider prefilter
    gmail_fake.messages_by_id["a2"]["body"] = "company=Stripe event=rejection"
    stats = email_poller.poll(db, service=gmail_fake, classify=fake_classify, rescan_days=30)
    assert stats["classified"] == 1  # only a2; the rest are already stored
    assert db.query(EmailEvent).filter_by(gmail_id="a2").one().event_type == "rejection"


def test_poll_cap_keeps_history_id(db, gmail_fake, monkeypatch):
    monkeypatch.setattr(email_poller.config, "EMAIL_MAX_PER_POLL", 1)
    stats = _poll(db, gmail_fake)
    assert stats["more"] is True and stats["classified"] == 1
    assert crud.get_setting(db, "gmail_history_id") == ""  # next poll backfills again; stored ones are skipped
    monkeypatch.setattr(email_poller.config, "EMAIL_MAX_PER_POLL", 50)
    assert _poll(db, gmail_fake)["classified"] == 3  # a3, a5, a6; a1 is already stored


def test_auto_apply_when_enabled(db, gmail_fake):
    crud.set_setting(db, "email_auto_apply", "true")
    stats = _poll(db, gmail_fake)
    assert stats["auto_applied"] == 2
    assert sorted((j.company, j.status) for j in db.query(Job).all()) == [("Globex", "Applied"), ("Stripe", "Applied")]


class _NotFound(Exception):
    """Shaped like googleapiclient's HttpError for a 404."""

    class resp:  # noqa: N801
        status = 404


def test_vanished_message_is_skipped_not_fatal(db, gmail_fake, monkeypatch):
    # History can list a message (e.g. a draft) that's deleted before it's fetched.
    real_execute = FakeGmail.execute

    def execute(self):
        if self._call[0] == "get" and self._call[1] == "a1":
            raise _NotFound()
        return real_execute(self)

    monkeypatch.setattr(FakeGmail, "execute", execute)
    stats = _poll(db, gmail_fake)
    assert stats["status"] == "ok"
    assert not db.query(EmailEvent).filter_by(gmail_id="a1").count()
    assert db.query(EmailEvent).filter_by(gmail_id="a6").count() == 1  # later mail still processed
    assert crud.get_setting(db, "gmail_history_id") == "100"  # check completed, position saved
    assert crud.get_setting(db, "email_last_error") == ""


def test_retryable_llm_error_aborts_without_advancing(db, gmail_fake):
    def down(*a):
        raise llm.LLMUnavailable("overloaded", retryable=True)

    with pytest.raises(llm.LLMUnavailable):
        email_poller.poll(db, service=gmail_fake, classify=down)
    assert crud.get_setting(db, "gmail_history_id") == ""
    assert "overloaded" in crud.get_setting(db, "email_last_error")


def test_refusal_is_stored_for_review(db, gmail_fake):
    def refuse(*a):
        raise llm.LLMUnavailable("declined", retryable=False)

    email_poller.poll(db, service=gmail_fake, classify=refuse)
    errored = db.query(EmailEvent).filter(EmailEvent.error != "").all()
    assert errored and all(e.proposed_action == "review" for e in errored)


def test_body_text_prefers_plain_and_strips_html():
    html = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/html", "body": {"data": _b64("<p>Hello <b>there</b></p>")}}]}
    assert email_poller.body_text(html) == "Hello\nthere"
    both = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "body": {"data": _b64("plain")}},
        {"mimeType": "text/html", "body": {"data": _b64("<p>html</p>")}}]}
    assert email_poller.body_text(both) == "plain"

# â”€â”€ Inbox API â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def test_inbox_api_flow(client, db):
    job = make_job(db, "Stripe", "Backend Engineer")
    e = make_event(db, "rejection", "Stripe")

    r = client.get("/api/email/status")
    assert r.status_code == 200 and r.json()["pending"] == 1

    events = client.get("/api/email/events").json()
    assert [x["id"] for x in events] == [e.id]
    assert events[0]["job_title"] == "Backend Engineer" and "mail.google.com" in events[0]["gmail_url"]

    r = client.post(f"/api/email/events/{e.id}/apply", json={})
    assert r.status_code == 200 and r.json()["state"] == "applied"
    assert client.get(f"/api/jobs/{job.id}").json()["status"] == "Rejected"
    assert client.get("/api/email/events").json() == []

    r = client.post(f"/api/email/events/{e.id}/undo", json={})
    assert r.json()["state"] == "pending"
    assert client.get(f"/api/jobs/{job.id}").json()["status"] == "Applied"

    assert client.post(f"/api/email/events/{e.id}/dismiss", json={}).json()["state"] == "dismissed"


def test_inbox_api_edit_on_approve(client, db):
    e = make_event(db, "rejection", "Unknown Co")  # review
    r = client.post(f"/api/email/events/{e.id}/apply", json={})
    assert r.status_code == 400  # needs a decision
    r = client.post(f"/api/email/events/{e.id}/apply",
                    json={"action": "create", "company": "Known Co", "role": "SWE", "status": "Rejected"})
    assert r.status_code == 200
    assert db.query(Job).filter_by(company="Known Co").one().status == "Rejected"
    assert client.post(f"/api/email/events/{e.id}/apply", json={"status": "Nope"}).status_code == 400


def test_inbox_api_requires_login(anon_client):
    assert anon_client.get("/api/email/events").status_code == 401
    assert anon_client.post("/api/email/poll", json={}).status_code == 401


def test_poll_endpoint_without_key(client, db):
    r = client.post("/api/email/poll", json={})
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_auto_apply_toggle(client, db):
    assert client.put("/api/email/auto-apply", json={"enabled": True}).json() == {"auto_apply": True}
    assert client.get("/api/email/status").json()["auto_apply"] is True
