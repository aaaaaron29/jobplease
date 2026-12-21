"""Fetch new Gmail messages and feed them through email_ingest.

- First poll: messages from the last EMAIL_BACKFILL_DAYS days, then remember the
  mailbox's current history ID.
- Later polls: Gmail's history API from the stored ID, so nothing is missed
  after downtime. If the ID has expired (about a week), fall back to the last 7 days.
- Each message is fetched as metadata first; only those that pass the prefilter
  are fetched in full and sent to the LLM. Bodies are never stored.
- A message is stored at most once (unique gmail_id), so overlapping runs are harmless.
"""

import base64
import logging
import threading
from datetime import datetime, timezone

from bs4 import BeautifulSoup
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend import config, crud, deadlines, email_ingest, gmail, llm, refs, timeutil
from backend.models import EmailEvent, Job

log = logging.getLogger(__name__)

# Spam is NOT skipped: Gmail often files ATS confirmations there. Spam still has to pass
# the prefilter, and the LLM only ever reads email text as data.
SKIP_LABELS = {"SENT", "DRAFT", "TRASH", "CHAT"}
EXPIRED_HISTORY_FALLBACK_DAYS = 7
_lock = threading.Lock()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ── Gmail helpers ────────────────────────────────────────────────────────────

def _list_ids(service, query: str) -> list[str]:
    ids, token = [], None
    while True:
        resp = service.users().messages().list(userId="me", q=query, pageToken=token, maxResults=500).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token:
            return ids


def _history_ids(service, start: str) -> tuple[list[str], str]:
    ids, token, latest = [], None, start
    while True:
        resp = service.users().history().list(
            userId="me", startHistoryId=start, historyTypes=["messageAdded"], pageToken=token, maxResults=500
        ).execute()
        for h in resp.get("history", []):
            ids += [m["message"]["id"] for m in h.get("messagesAdded", [])]
        latest = resp.get("historyId", latest)
        token = resp.get("nextPageToken")
        if not token:
            return ids, latest


def _headers(msg: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def body_text(payload: dict) -> str:
    """Plain-text body, falling back to HTML converted to text."""
    plain, html = [], []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            html.append(_decode(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    if html:
        return BeautifulSoup("\n".join(html), "lxml").get_text("\n", strip=True)
    return ""


def gmail_link(gmail_id: str) -> str:
    account = f"?authuser={config.GMAIL_ACCOUNT}" if config.GMAIL_ACCOUNT else ""
    return f"https://mail.google.com/mail/{account}#all/{gmail_id}"


# ── Poll ─────────────────────────────────────────────────────────────────────

def _is_not_found(exc: Exception) -> bool:
    return getattr(getattr(exc, "resp", None), "status", None) == 404


def _get_message(service, gmail_id: str, **kwargs) -> dict | None:
    """Fetch a message, or None if it no longer exists.

    History lists every message added since the last check, including drafts and mail
    deleted moments later; fetching those returns 404. Skipping them keeps one vanished
    message from failing (and endlessly repeating) the whole check.
    """
    try:
        return service.users().messages().get(userId="me", id=gmail_id, **kwargs).execute()
    except Exception as e:
        if _is_not_found(e):
            log.info("Email %s no longer exists; skipped", gmail_id)
            return None
        raise


def _process(db: Session, service, gmail_id: str, classify, stats: dict) -> None:
    meta = _get_message(service, gmail_id, format="metadata", metadataHeaders=["From", "Subject"])
    if meta is None:
        stats["skipped"] += 1
        return
    if SKIP_LABELS & set(meta.get("labelIds", [])):
        stats["skipped"] += 1
        return
    h = _headers(meta)
    sender, subject, snippet = h.get("from", ""), h.get("subject", ""), meta.get("snippet", "")
    if not email_ingest.prefilter(sender, subject, snippet):
        stats["skipped"] += 1
        return

    received = datetime.fromtimestamp(int(meta.get("internalDate", "0")) / 1000, timezone.utc).replace(tzinfo=None)
    event = EmailEvent(
        gmail_id=gmail_id, thread_id=meta.get("threadId", ""), received_at=received,
        sender=sender[:300], subject=subject[:500], snippet=snippet[:300], created_at=_utcnow(),
    )

    full = _get_message(service, gmail_id, format="full")
    if full is None:  # deleted between the two fetches
        stats["skipped"] += 1
        return
    body = body_text(full.get("payload", {}))
    found_refs = refs.refs_from_text(f"{subject}\n{body}")
    event.ref_ids = refs.join(found_refs)
    try:
        result = classify(sender, subject, timeutil.to_local(received).isoformat(), body)
    except llm.LLMUnavailable as e:
        if e.retryable:
            raise  # abort the poll; the history ID isn't advanced, so this email is retried next time
        event.error = str(e)[:500]
        stats["errors"] += 1
    else:
        event.event_type, event.company, event.role = result.event_type, result.company, result.role
        event.confidence, event.summary = result.confidence, result.summary[:500]
        deadlines.set_from_classification(event, result)
        if result.job_reference.strip():
            event.ref_ids = refs.join(found_refs | {refs.norm(result.job_reference)})
        if not result.is_job_application_email:
            event.event_type, event.state, event.proposed_action = "other", "dismissed", "none"
            event.reason = "not about an application"
        elif result.event_type == "other":  # e.g. "verify your account" from an ATS
            event.state, event.proposed_action = "dismissed", "none"
            event.reason = "about an application, but not a status update"
    stats["classified"] += 1

    try:
        db.add(event)
        db.flush()
    except IntegrityError:  # another run stored it first
        db.rollback()
        return
    if event.state != "dismissed":
        email_ingest.propose(db, event)
    db.commit()

    if event.state == "pending" and email_ingest.should_auto_apply(event) and email_ingest.auto_apply_enabled(db):
        try:
            email_ingest.apply_event(db, event, auto=True)
            stats["auto_applied"] += 1
        except email_ingest.ApplyError:
            db.rollback()
    if event.state == "pending":
        stats["pending"] += 1


def poll(db: Session, service=None, classify=None, rescan_days: int = 0) -> dict:
    """Run one poll. Returns counts; raises gmail.GmailNotConnected if Gmail isn't connected.

    rescan_days > 0 re-lists the last N days instead of using history, so emails an
    earlier prefilter skipped get another look. Stored emails are never reclassified.
    """
    classify = classify or llm.classify_email
    if not _lock.acquire(blocking=False):
        return {"status": "busy"}
    try:
        if classify is llm.classify_email and not llm.is_configured():
            raise llm.LLMUnavailable("ANTHROPIC_API_KEY is not set, so emails can't be classified.")
        service = service or gmail.build_service()
        stats = {"status": "ok", "fetched": 0, "skipped": 0, "classified": 0, "pending": 0,
                 "auto_applied": 0, "errors": 0, "more": False}

        start = crud.get_setting(db, "gmail_history_id", "")
        if rescan_days > 0:
            latest = service.users().getProfile(userId="me").execute()["historyId"]
            ids = _list_ids(service, f"newer_than:{rescan_days}d in:anywhere")
        elif start:
            try:
                ids, latest = _history_ids(service, start)
            except Exception as e:  # HttpError 404: history ID too old
                if not _is_not_found(e):
                    raise
                latest = service.users().getProfile(userId="me").execute()["historyId"]
                ids = _list_ids(service, f"newer_than:{EXPIRED_HISTORY_FALLBACK_DAYS}d in:anywhere")
        else:
            latest = service.users().getProfile(userId="me").execute()["historyId"]
            ids = _list_ids(service, f"newer_than:{config.EMAIL_BACKFILL_DAYS}d in:anywhere")

        known = {g for (g,) in db.query(EmailEvent.gmail_id).filter(EmailEvent.gmail_id.in_(ids)).all()} if ids else set()
        new_ids = list(dict.fromkeys(i for i in reversed(ids) if i not in known))  # oldest first, deduped
        stats["fetched"] = len(new_ids)

        for gmail_id in new_ids:
            if stats["classified"] >= config.EMAIL_MAX_PER_POLL:
                stats["more"] = True  # keep the old history ID so the next poll continues here
                break
            _process(db, service, gmail_id, classify, stats)

        if not stats["more"]:
            crud.set_setting(db, "gmail_history_id", str(latest))
        crud.set_setting(db, "email_last_poll_at", timeutil.iso_utc(_utcnow()))
        crud.set_setting(db, "email_last_error", "")
        return stats
    except Exception as e:
        db.rollback()
        crud.set_setting(db, "email_last_error", str(e)[:500])
        raise
    finally:
        _lock.release()


def backfill_refs(db: Session, service=None) -> dict:
    """One-time pass for data stored before reference IDs existed (plan step 1.6).

    Re-reads stored emails from Gmail (no LLM) to find their IDs, and derives each
    job's ID from its URL. Only adds IDs; never changes statuses or merges jobs.
    """

    service = service or gmail.build_service()
    stats = {"emails": 0, "jobs": 0}
    for event in db.query(EmailEvent).all():
        full = _get_message(service, event.gmail_id, format="full")
        if full is None:
            continue
        found = refs.refs_from_text(f"{event.subject}\n{body_text(full.get('payload', {}))}")
        merged = refs.split(event.ref_ids) | found
        if merged != refs.split(event.ref_ids):
            event.ref_ids = refs.join(merged)
            stats["emails"] += 1
    db.flush()
    for job in db.query(Job).all():
        before = (job.ref_ids or "", job.source or "")
        ids = refs.split(job.ref_ids)
        if ref := refs.ref_from_url(job.url or ""):
            ids.add(ref)
        sources = refs.split(job.source)
        linked = db.query(EmailEvent).filter_by(job_id=job.id, state="applied").all()
        for event in linked:
            ids |= refs.split(event.ref_ids)
        if linked:
            sources.add("email")
        if job.url:
            sources.add("url")
        if not sources:
            sources.add("manual")
        job.ref_ids, job.source = refs.join(ids), refs.join(sources)
        if (job.ref_ids, job.source) != before:
            stats["jobs"] += 1
    db.commit()
    return stats


# ── Background thread (in-app scheduler) ─────────────────────────────────────

_stop = threading.Event()


def _loop(minutes: int) -> None:
    from backend.db import SessionLocal

    if _stop.wait(20):  # let startup finish first
        return
    while True:
        if config.GMAIL_TOKEN.exists() and llm.is_configured():
            try:
                with SessionLocal() as db:
                    log.info("Email poll: %s", poll(db))
            except Exception as e:
                log.warning("Email poll failed: %s", e)
        if _stop.wait(minutes * 60):
            return


def start_background(minutes: int) -> threading.Thread | None:
    if minutes <= 0:
        return None
    _stop.clear()
    thread = threading.Thread(target=_loop, args=(minutes,), name="email-poller", daemon=True)
    thread.start()
    return thread


def stop_background() -> None:
    _stop.set()


DATED_TYPES = ("assessment", "interview", "offer")


def backfill_deadlines(db: Session, service=None, classify=None) -> dict:
    """One-time pass for assessment, interview and offer emails stored before due dates existed.

    Re-reads each one from Gmail and asks the classifier again, keeping only the due date
    (its other fields, and anything already reviewed, are left alone). Applied emails get
    their Deadline row on the job.
    """
    service = service or gmail.build_service()
    classify = classify or llm.classify_email
    stats = {"checked": 0, "dated": 0, "undated": 0}
    events = db.query(EmailEvent).filter(
        EmailEvent.event_type.in_(DATED_TYPES), EmailEvent.state.in_(("applied", "pending")),
        EmailEvent.due_at.is_(None), or_(EmailEvent.due_kind.is_(None), EmailEvent.due_kind == ""),
    ).all()
    for event in events:
        full = _get_message(service, event.gmail_id, format="full")
        if full is None:
            continue
        result = classify(event.sender, event.subject, timeutil.to_local(event.received_at).isoformat(),
                          body_text(full.get("payload", {})))
        stats["checked"] += 1
        deadlines.set_from_classification(event, result)
        if event.due_kind:
            stats["dated" if event.due_at else "undated"] += 1
            if event.state == "applied":
                deadlines.sync_from_event(db, event, db.get(Job, event.job_id) if event.job_id else None)
    db.commit()
    return stats

