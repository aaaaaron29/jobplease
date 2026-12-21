"""Turn application emails into proposed job changes, and apply or undo them.

Pipeline for each new message (fetching lives in email_poller.py):

1. prefilter()   cheap check on sender, subject, and snippet; most mail stops here.
2. llm.classify_email()   company, role, event type, confidence.
3. propose()     match to an existing job and decide create | update | none | review.
4. maybe auto-apply, else leave it pending in the Inbox.

Rules:
- Status never moves backwards automatically (see `advances`).
- Interviews and offers always need approval, even with auto-apply on.
- Every applied change is recorded in StatusHistory with its email and can be undone.
"""

import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parseaddr

from sqlalchemy.orm import Session

from backend import company_names, crud, deadlines, refs, timeutil
from backend.models import Deadline, EmailEvent, Job, StatusHistory

# ── Prefilter ────────────────────────────────────────────────────────────────

ATS_DOMAINS = (
    "greenhouse.io", "greenhouse-mail.io", "lever.co", "hire.lever.co", "ashbyhq.com",
    "myworkday.com", "myworkdayjobs.com", "workday.com", "icims.com", "smartrecruiters.com",
    "linkedin.com", "jobvite.com", "taleo.net", "successfactors.com", "bamboohr.com",
    "workablemail.com", "workable.com", "breezy.hr", "recruitee.com", "jazzhr.com",
    "applytojob.com", "rippling.com", "dover.com", "gem.com", "wellfound.com", "indeed.com",
    "hackerrank.com", "hackerrankforwork.com", "codesignal.com", "codility.com", "hirevue.com",
    # assessment platforms
    "pymetrics.ai", "pymetrics.com", "harver.com", "shl.com", "criteriacorp.com", "testgorilla.com",
    "mettl.com", "karat.com", "karat.io", "vervoe.com", "imocha.io", "modernhire.com", "plum.io",
)

PHRASES = (
    "your application", "thank you for applying", "thanks for applying", "application received",
    "we received your application", "application for", "applied for", "your candidacy",
    "unfortunately", "not moving forward", "move forward with other candidates",
    "other candidates", "decided to pursue", "position has been filled",
    "next steps", "interview", "phone screen", "schedule a call", "availability",
    "assessment", "coding challenge", "take-home", "online test", "hackerrank", "codesignal",
    "skills test", "technical screen", "video interview", "complete the following",
    "offer letter", "pleased to offer", "job offer", "offer of employment",
    "recruiter", "hiring team", "talent acquisition", "talent team",
    "after careful review", "careful consideration", "regret to inform", "not been selected",
    "were not selected", "do not appear to meet", "does not meet", "decided not to proceed",
    "will not be moving", "won't be moving", "pursue other", "no longer under consideration",
    "requirements of the", "req. id", "req id", "requisition",
    "screening process", "screening questions", "pre-screen", "prescreen", "hiring process",
    "interest in joining", "your interest in the",
)

# A subject like "Application Status Update from ACME" is enough on its own, whoever sent it.
SUBJECT_SIGNAL = re.compile(r"applica(tion|nt)|\bapplied\b|candida(cy|te)|interview|requisition|\breq\.? ?id\b|\b(pre-?)?screen(ing)?\b", re.I)

# LinkedIn sends far more than application updates; only these subjects pass on sender alone.
NOISY_SENDER_SUBJECT = re.compile(r"application|applied|interview|offer|update|candidacy", re.I)


def sender_domain(sender: str) -> str:
    return parseaddr(sender)[1].rpartition("@")[2].lower()


def from_ats(sender: str) -> bool:
    domain = sender_domain(sender)
    return any(domain == d or domain.endswith("." + d) for d in ATS_DOMAINS)


def prefilter(sender: str, subject: str, snippet: str) -> bool:
    """True when an email is worth sending to the LLM."""
    domain = sender_domain(sender)
    text = f"{subject}\n{snippet}".lower()
    if domain.endswith("linkedin.com") or domain.endswith("indeed.com"):
        return bool(NOISY_SENDER_SUBJECT.search(subject))
    if from_ats(sender) or SUBJECT_SIGNAL.search(subject):
        return True
    return any(p in text for p in PHRASES)


# ── Status rules ─────────────────────────────────────────────────────────────

EVENT_STATUS = {
    "confirmation": "Applied",
    "assessment": "Assessment",
    "interview": "Interview",
    "offer": "Offer",
    "rejection": "Rejected",
}

RANK = {"Saved": 0, "Applied": 1, "Ghosted": 1, "Assessment": 2, "Phone Screen": 3, "Interview": 4, "Offer": 5}

ALWAYS_REVIEW = {"interview", "offer"}
AUTO_APPLY_MIN_CONFIDENCE = 0.85


def advances(current: str, new: str) -> bool:
    """Whether moving `current` → `new` is forward progress (never backwards, never out of Rejected)."""
    if current == new or current == "Rejected":
        return False
    if new == "Rejected":
        return True
    return RANK.get(new, -1) > RANK.get(current, -1)


# ── Matching ─────────────────────────────────────────────────────────────────

_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co", "company",
    "plc", "gmbh", "ag", "sa", "bv", "pty", "group", "holdings", "the",
}


def norm_company(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and ")).split()
    return " ".join(w for w in words if w not in _SUFFIXES)


def norm_role(title: str) -> str:
    title = re.sub(r"\(.*?\)|\[.*?\]", " ", title.lower())
    return " ".join(re.sub(r"[^a-z0-9+# ]+", " ", title).split())


def norm_title_full(title: str) -> str:
    """Like norm_role, but keeps bracketed parts (they often carry the level or track)."""
    return " ".join(re.sub(r"[^a-z0-9+# ]+", " ", title.lower().replace("&", " and ")).split())


def same_company(a: str, b: str) -> bool:
    a, b = norm_company(a), norm_company(b)
    if not a or not b:
        return False
    if a == b:
        return True
    # "Stripe" vs "Stripe Payments": one name's words are a prefix of the other's.
    wa, wb = a.split(), b.split()
    short, long = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    return long[: len(short)] == short


SAME_ROLE = 0.9  # role similarity at which two confirmations are the same application
UNIQUE_REF_LEN = 8  # IDs this long match across company names (e.g. "R100555123", "12345678")
SAVED_ROLE = 0.6  # looser bar for a confirmation matching a Saved job (scraped vs. emailed titles)


def role_similarity(a: str, b: str) -> float:
    a, b = norm_role(a), norm_role(b)
    if not a or not b:
        return 0.0
    if a == b or a in b or b in a:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _same_company_or_unknown(a: str, b: str) -> bool:
    return not a or not b or same_company(a, b)


def find_job(db: Session, event: EmailEvent) -> tuple[Job | None, str]:
    """Return (job, reason). job is None when there's no match or it's ambiguous.

    Signals, strongest first: shared reference ID, same Gmail thread, a Saved job at
    the company with a similar title, then company + role rules.
    """
    jobs = db.query(Job).all()

    # Same posting/requisition ID. Short IDs ("4821") could belong to any employer, so they
    # also need the same company. Long ones ("R100555123") are effectively unique, so they
    # match even when the names differ (a scraped board may show a legal entity name).
    event_refs = refs.split(event.ref_ids)
    if event_refs:
        for job in jobs:
            shared = event_refs & refs.split(job.ref_ids)
            if not shared:
                continue
            ref = max(shared, key=len)
            if len(ref) >= UNIQUE_REF_LEN or _same_company_or_unknown(job.company, event.company):
                return job, f"same job ID ({ref})"

    # Same Gmail thread as an email already linked to a job.
    if event.thread_id:
        linked = (
            db.query(EmailEvent)
            .filter(EmailEvent.thread_id == event.thread_id, EmailEvent.job_id.isnot(None), EmailEvent.id != event.id)
            .order_by(EmailEvent.received_at.desc())
            .first()
        )
        if linked and (job := db.get(Job, linked.job_id)):
            return job, "same email thread as an earlier match"

    candidates = [j for j in jobs if same_company(j.company, event.company)]
    if not candidates:
        return None, "no job at this company"
    return _match_at_company(event, candidates)


def possible_match_elsewhere(db: Session, event: EmailEvent) -> Job | None:
    """A confirmation whose role nearly equals a job you added that no email has confirmed yet,
    filed under a different company name (scraped pages sometimes show a legal entity or the
    career site's subdomain instead of the employer). Suggested, never auto-applied."""
    # Compare full titles, parentheticals included: "Software Engineer I (Entry Level)" is
    # specific, though norm_role() would cut it to "software engineer i".
    role = norm_title_full(event.role)
    # Only specific titles (4+ words): "Software Engineer" at two companies is two jobs.
    if event.event_type != "confirmation" or len(role.split()) < 4:
        return None
    best, best_sim = None, 0.0
    for job in db.query(Job).filter(Job.status.in_(("Saved", "Applied"))).all():
        tags = refs.split(job.source)
        if not ({"url", "manual"} & tags) or job.confirmed_by_email:
            continue
        # Whole-title similarity, not containment: "Analyst" must not match "BI Analyst I".
        sim = SequenceMatcher(None, norm_title_full(job.title), role).ratio()
        if sim >= 0.95 and sim > best_sim:
            best, best_sim = job, sim
    return best


def _match_at_company(event: EmailEvent, candidates: list[Job]) -> tuple[Job | None, str]:
    """Pick among jobs at the email's company (candidates is non-empty)."""
    # A confirmation most likely follows a posting saved earlier from its URL. Scraped
    # titles and email role names differ in detail, so match Saved jobs loosely.
    if event.event_type == "confirmation":
        saved = sorted(
            ((role_similarity(j.title, event.role) if event.role else 0.0, j) for j in candidates if j.status == "Saved"),
            key=lambda x: x[0], reverse=True,
        )
        if len(saved) == 1 and (not event.role or not saved[0][1].title or saved[0][0] >= SAVED_ROLE):
            return saved[0][1], "Saved job at this company"
        if len(saved) > 1 and event.role and saved[0][0] >= SAVED_ROLE and saved[0][0] - saved[1][0] >= 0.1:
            return saved[0][1], "closest Saved job at this company"

    # A confirmation for a different role is a separate application, so it must match a
    # role closely. Other emails (rejections, interviews) often omit or shorten the role.
    if event.event_type == "confirmation" and event.role:
        scored = sorted(((role_similarity(j.title, event.role), j) for j in candidates), key=lambda x: x[0], reverse=True)
        best, job = scored[0]
        if best >= SAME_ROLE or not job.title:
            return job, "same role at this company"
        return None, "no job at this company for this role"

    if len(candidates) == 1:
        job = candidates[0]
        if not event.role or not job.title or role_similarity(job.title, event.role) >= 0.5:
            return job, "only job at this company"
        return None, f"only job at this company has a different role ({job.title})"

    scored = sorted(((role_similarity(j.title, event.role), j) for j in candidates), key=lambda x: x[0], reverse=True)
    (best, job), (second, _) = scored[0], scored[1]
    if event.role and best >= 0.75 and best - second >= 0.15:
        return job, "closest role at this company"
    return None, f"{len(candidates)} jobs at this company; pick one"


def propose(db: Session, event: EmailEvent) -> None:
    """Fill proposed_action / proposed_status / job_id / reason on a classified event."""
    target = EVENT_STATUS.get(event.event_type, "")
    event.proposed_status = target
    event.job_id = None

    if event.error:
        event.proposed_action, event.reason = "review", "classification failed"
        return
    if not target:
        event.proposed_action, event.reason = "none", "not an application update"
        return
    if not event.company:
        event.proposed_action, event.reason = "review", "company not identified"
        return

    job, reason = find_job(db, event)
    if job:
        event.job_id = job.id
        if advances(job.status, target):
            event.proposed_action, event.reason = "update", f"{reason}: {job.status} → {target}"
        else:
            event.proposed_action, event.reason = "none", f"{reason}; already {job.status}"
        return
    if event.event_type == "confirmation" and reason.startswith("no job at this company"):
        if similar := possible_match_elsewhere(db, event):
            # Same role, different company name: likely the same application. Ask, pre-selected.
            event.job_id = similar.id
            event.proposed_action = "review"
            event.reason = f"possible match: {similar.company} — {similar.title} (company name differs)"
            return
        event.proposed_action, event.reason = "create", "new application"
        return
    event.proposed_action, event.reason = "review", reason


def refresh_pending(db: Session) -> None:
    """Recompute proposals for pending events against the current jobs.

    Proposals are made when an email arrives. Approving one email (e.g. creating
    the job) changes the right answer for its siblings — a second confirmation
    for the same application should then say "already Applied", not "create".
    """
    for event in db.query(EmailEvent).filter_by(state="pending").all():
        if not event.error:
            propose(db, event)
    db.commit()


def should_auto_apply(event: EmailEvent) -> bool:
    return (
        event.proposed_action in {"create", "update"}
        and event.event_type not in ALWAYS_REVIEW
        and event.event_type in {"confirmation", "rejection"}
        and event.confidence >= AUTO_APPLY_MIN_CONFIDENCE
    )


def auto_apply_enabled(db: Session) -> bool:
    return crud.get_setting(db, "email_auto_apply", "false") == "true"


# ── Apply / dismiss / undo ───────────────────────────────────────────────────

class ApplyError(ValueError):
    pass


def add_source(job: Job, tag: str) -> None:
    job.source = refs.join(refs.split(job.source) - {"manual"} | {tag})


def link_job(job: Job, event: EmailEvent) -> None:
    """Record on the job that this email belongs to it: its IDs and the email source tag."""
    job.ref_ids = refs.join(refs.split(job.ref_ids) | refs.split(event.ref_ids))
    add_source(job, "email")


STRONG_REASONS = ("same job ID", "same email thread")


def clean_company_name(job: Job, event: EmailEvent, approved_by_hand: bool) -> bool:
    """Adopt the email's company name on a scraped job when it's a high-confidence improvement.

    Only jobs whose name came from scraping (source "url") are touched; names typed by hand
    are kept. The old name is saved on the event so undoing the email restores it.
    """
    if "url" not in refs.split(job.source) or event.created_job:
        return False
    strong = approved_by_hand or (event.reason or "").startswith(STRONG_REASONS)
    new = company_names.cleaner_name(job.company, event.company, event.confidence or 0.0, strong)
    if not new:
        return False
    event.prev_company = job.company
    job.company = new
    return True


# ── Matching a pasted posting to existing jobs ───────────────────────────────

def _norm_url(url: str) -> str:
    from urllib.parse import urlparse

    p = urlparse(url.strip())
    return f"{(p.hostname or '').lower().removeprefix('www.')}{p.path.rstrip('/')}"


def posting_matches(db: Session, url: str, company: str, title: str, ref: str, limit: int = 3) -> list[dict]:
    """Existing jobs a new posting (pasted URL or a job being created by hand) may belong to, best first.

    Covers the email-first order too: a confirmation created the job under the employer's
    name, and the pasted posting arrives later under a scraped name ("Careers-Acmehealth").
    """
    found: list[tuple[int, Job, str]] = []
    target = _norm_url(url) if url else ""
    title_full = norm_title_full(title or "")
    for job in db.query(Job).all():
        companies_match = bool(company) and (
            same_company(job.company, company) or company_names.related(job.company, company)
        )
        if target and job.url and _norm_url(job.url) == target:
            found.append((0, job, "already tracked (same URL)"))
        elif ref and ref in refs.split(job.ref_ids) and (
            len(ref) >= UNIQUE_REF_LEN or _same_company_or_unknown(job.company, company)
        ):
            found.append((1, job, f"same job ID ({ref})"))
        elif companies_match:
            if not job.title or not title:
                found.append((3, job, "same company"))
            elif (sim := role_similarity(job.title, title)) >= 0.6:
                found.append((2 if sim >= 0.9 else 3, job, "similar title at this company"))
        elif (len(title_full.split()) >= 4 and job.title
              and SequenceMatcher(None, norm_title_full(job.title), title_full).ratio() >= 0.95):
            # Same specific title under a different company name; only worth asking about
            # for jobs that came from an email and haven't been given a posting yet.
            if not job.url and "email" in refs.split(job.source):
                found.append((2, job, "same title (company name differs)"))
    # Prefer jobs still missing a URL, i.e. created from an email and waiting for details.
    found.sort(key=lambda x: (x[0], bool(x[1].url)))
    return [
        {"id": j.id, "company": j.company, "title": j.title, "status": j.status, "source": j.source or "",
         "reason": reason, "already_tracked": rank == 0}
        for rank, j, reason in found[:limit]
    ]


FILLABLE = ("title", "company", "location", "work_mode", "salary", "description", "summary", "date_posted", "url")


def fill_from_posting(db: Session, job: Job, data: dict) -> Job:
    """Fill a job's blank fields from a scraped posting. Never overwrites existing values."""
    for field in FILLABLE:
        value = (data.get(field) or "").strip()
        if value and not (getattr(job, field) or "").strip():
            setattr(job, field, value)
    if ref := refs.ref_from_url(data.get("url") or ""):
        job.ref_ids = refs.join(refs.split(job.ref_ids) | {ref})
    if data.get("url"):
        add_source(job, "url")
    db.commit()
    db.refresh(job)
    return job


class MergeError(ValueError):
    pass


def merge_jobs(db: Session, src: Job, dst: Job) -> Job:
    """Merge duplicate `src` (typically created by an email) into `dst`, then delete `src`.

    - dst keeps its values; its blank fields are filled from src. The earlier date applied wins.
    - Emails, outreach contacts, deadlines, IDs and source tags move to dst.
    - dst's status moves forward to src's when that is progress (e.g. Saved → Applied, or a
      rejection that reached the duplicate). Nothing moves backwards or out of Rejected.
    - Moved emails stay undoable: undoing one never deletes dst; undoing the email whose status
      was carried over restores dst's previous status.
    """
    if src.id == dst.id:
        raise MergeError("Pick a different job to merge into.")
    from backend.models import OutreachContact  # local: avoids widening the module's imports

    for field in FILLABLE + ("resume_version",):
        value = (getattr(src, field) or "").strip()
        if value and not (getattr(dst, field) or "").strip():
            setattr(dst, field, value)
    dates = [d for d in (dst.date_applied, src.date_applied) if d]
    dst.date_applied = min(dates) if dates else ""
    if src.notes and src.notes.strip() not in (dst.notes or ""):
        dst.notes = (dst.notes.rstrip() + "\n" if dst.notes else "") + src.notes.strip()
    dst.ref_ids = refs.join(refs.split(dst.ref_ids) | refs.split(src.ref_ids))
    for tag in refs.split(src.source):
        add_source(dst, tag)

    # The email (if any) behind src's current status, so the carried-over change stays attributable.
    status_event_id = next(
        (h.email_event_id for h in sorted(src.history, key=lambda h: h.changed_at or datetime.min, reverse=True)
         if h.status == src.status),
        None,
    )
    now = _utcnow()
    prev_status, prev_changed = dst.status, dst.status_changed_at
    carried = advances(dst.status, src.status)
    if carried:
        dst.status, dst.status_changed_at = src.status, now
        db.add(StatusHistory(job_id=dst.id, status=src.status, changed_at=now, email_event_id=status_event_id))

    for event in db.query(EmailEvent).filter_by(job_id=src.id).all():
        event.job_id = dst.id
        event.created_job = False  # undoing it must not delete dst
        if carried and event.id == status_event_id:
            event.prev_status, event.prev_status_changed_at = prev_status, prev_changed
        else:
            event.prev_status, event.prev_status_changed_at = "", None  # nothing of dst's to restore
        event.prev_company = ""
    for contact in db.query(OutreachContact).filter_by(job_id=src.id).all():
        contact.job_id = dst.id
    for deadline in db.query(Deadline).filter_by(job_id=src.id).all():
        deadline.job_id = dst.id

    db.flush()
    db.expire(src)  # reload its collections so the delete cascade only sees what's left on it
    db.delete(src)
    db.commit()
    db.refresh(dst)
    return dst


def clean_existing_company_names(db: Session, apply: bool = False) -> list[tuple[int, str, str, str]]:
    """Run the company-name cleanup over jobs whose emails were applied before it existed.

    Returns (job id, old name, new name, email subject) for each change. Writes only when
    apply=True; each change is recorded on its email so undoing that email restores the name.
    """
    changes = []
    for job in db.query(Job).all():
        if "url" not in refs.split(job.source):
            continue
        events = sorted(
            (e for e in job.email_events if e.state == "applied" and not e.created_job and e.company),
            key=lambda e: (e.event_type == "confirmation", e.confidence or 0.0), reverse=True,
        )
        for e in events:
            strong = not e.auto_applied or (e.reason or "").startswith(STRONG_REASONS)
            new = company_names.cleaner_name(job.company, e.company, e.confidence or 0.0, strong)
            if new:
                changes.append((job.id, job.company, new, e.subject or ""))
                if apply:
                    e.prev_company, job.company = job.company, new
                break
    if apply:
        db.commit()
    return changes


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def apply_event(
    db: Session,
    event: EmailEvent,
    *,
    action: str | None = None,
    job_id: int | None = None,
    status: str | None = None,
    company: str | None = None,
    role: str | None = None,
    auto: bool = False,
) -> Job | None:
    """Apply an event. Explicit arguments come from an edit in the Inbox and override the proposal.

    A manual approval may set any status (it's the user's decision); auto-apply only moves forward.
    """
    if event.state == "applied":
        raise ApplyError("Already applied.")

    action = action or event.proposed_action
    company = (company if company is not None else event.company).strip()
    role = (role if role is not None else event.role).strip()
    status = status or event.proposed_status
    job_id = job_id if job_id is not None else event.job_id
    now = _utcnow()

    if action == "create":
        if not company:
            raise ApplyError("Company is required to create a job.")
        status = status or "Applied"
        job = Job(
            company=company,
            title=role,
            status=status,
            date_applied=timeutil.local_date(event.received_at).isoformat() if status != "Saved" else "",
            notes=f"Added from email: {event.subject}",
            status_changed_at=now,
            ref_ids=event.ref_ids or "",
            source="email",
        )
        db.add(job)
        db.flush()
        db.add(StatusHistory(job_id=job.id, status=job.status, changed_at=now, email_event_id=event.id))
        event.created_job, event.prev_status, event.prev_status_changed_at = True, "", None
    elif action == "update":
        job = db.get(Job, job_id) if job_id else None
        if not job:
            raise ApplyError("Choose a job to update.")
        if not status:
            raise ApplyError("Choose a status.")
        if auto and not advances(job.status, status):
            raise ApplyError("Auto-apply never moves a status backwards.")
        event.prev_status, event.prev_status_changed_at, event.created_job = job.status, job.status_changed_at, False
        if job.status != status:
            job.status = status
            job.status_changed_at = now
            if status != "Saved" and not job.date_applied:
                job.date_applied = timeutil.local_date(event.received_at).isoformat()
            db.add(StatusHistory(job_id=job.id, status=status, changed_at=now, email_event_id=event.id))
    elif action == "none":
        job = db.get(Job, job_id) if job_id else None
        event.prev_status, event.created_job = (job.status if job else ""), False
    else:
        raise ApplyError("This email needs a decision: create a job or pick one to update.")

    event.company, event.role = company, role
    if job:
        link_job(job, event)
        clean_company_name(job, event, approved_by_hand=not auto)
    event.job_id = job.id if job else None
    deadlines.sync_from_event(db, event, job)
    event.state = "applied"
    event.auto_applied = auto
    event.applied_at = now.replace(tzinfo=None)
    db.commit()
    return job


def dismiss_event(db: Session, event: EmailEvent) -> None:
    if event.state == "applied":
        raise ApplyError("Undo it first.")
    event.state = "dismissed"
    db.commit()


def undo_event(db: Session, event: EmailEvent) -> None:
    """Revert an applied or dismissed event back to pending."""
    if event.state == "dismissed":
        event.state = "pending"
        db.commit()
        return
    if event.state != "applied":
        raise ApplyError("Nothing to undo.")

    deadlines.remove_for_event(db, event)
    job = db.get(Job, event.job_id) if event.job_id else None
    if job and event.created_job:
        db.delete(job)
        event.job_id = None
    elif job:
        rows = db.query(StatusHistory).filter_by(job_id=job.id, email_event_id=event.id).all()
        if rows and job.status != rows[-1].status:
            raise ApplyError(f"The job's status changed since ({job.status}); edit it directly instead.")
        for row in rows:
            db.delete(row)
        if rows and event.prev_status:
            job.status = event.prev_status
            job.status_changed_at = event.prev_status_changed_at or job.status_changed_at
        if event.prev_company and job.company == event.company:
            job.company = event.prev_company  # undo the company-name cleanup

    event.prev_company = ""
    event.state = "pending"
    event.auto_applied = False
    event.applied_at = None
    event.created_job = False
    event.prev_status = ""
    event.prev_status_changed_at = None
    db.commit()
