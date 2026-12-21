"""Job reference IDs: the posting or requisition ID that ties a job URL to its emails.

A reference is a normalized ID token (uppercase, no dashes or spaces), e.g.
"12345678" (a numeric posting ID) or "R0456789" (Workday). The ATS isn't part of it:
an email says "ID: 12345678" while the URL says amazon.jobs/en/jobs/12345678. Jobs and
email events store a space-separated set; a shared reference at the same company
means the same application. Extraction is regex-only (no LLM).
"""

import re
from urllib.parse import parse_qs, urlparse

# (host pattern, path pattern). The first capture group is the ID.
_URL_RULES = [
    (r"(^|\.)greenhouse\.io$", r"/jobs/(\d{4,})"),
    (r"(^|\.)lever\.co$", r"^/[^/]+/([0-9a-f]{8}-[0-9a-f-]{27,})"),
    (r"(^|\.)ashbyhq\.com$", r"^/[^/]+/([0-9a-f]{8}-[0-9a-f-]{27,})"),
    (r"(^|\.)smartrecruiters\.com$", r"^/[^/]+/(\d{6,})"),
    (r"(^|\.)workable\.com$", r"/jobs/(\d{5,})"),
    (r"(^|\.)workable\.com$", r"/j/([0-9A-F]{6,})"),
    (r"(^|\.)icims\.com$", r"/jobs/(\d{3,})"),
    (r"(^|\.)linkedin\.com$", r"/jobs/view/(?:[^/]*?-)?(\d{6,})"),
    (r"(^|\.)amazon\.jobs$", r"/jobs/(\d{5,})"),
]
# Query parameters that carry a job ID on any host (e.g. a careers page embedding Greenhouse).
_QUERY_KEYS = ("gh_jid", "currentJobId", "jk", "jobId", "job_id", "reqId")

# Workday: .../job/<Location>/<Title>_R-12345  or  ..._JR0123456
_WORKDAY_REQ = re.compile(r"_((?:[A-Z]{1,4}-?)?\d{3,}(?:-\d+)?)(?:[/?#]|$)", re.I)

_TEXT_PATTERNS = [
    # "Req. ID: 4821", "Requisition #R-12345", "Job ID: JR0123", "Job Number 2024-1234"
    re.compile(r"\b(?:req(?:uisition)?|job|posting|position)\.?\s*(?:id|#|no\.?|number)\s*[:#.]?\s*"
               r"([A-Z]{0,4}[-\s]?\d{3,}(?:-\d+)?)\b", re.I),
    re.compile(r"\brequisition\s*[:#]?\s*([A-Z]{0,4}-?\d{3,})\b", re.I),
    # "(ID: 12345678)"
    re.compile(r"\bID\s*[:#]\s*([A-Z]{0,4}-?\d{4,})\b"),
    # Bare Workday-style requisitions: R0456789, JR-012345, REQ-12345
    re.compile(r"\b((?:JR|REQ|R)-?\d{5,})\b"),
]
_URL_IN_TEXT = re.compile(r"https?://[^\s<>\"')\]]+")


def norm(value: str) -> str:
    return re.sub(r"[\s-]", "", value).upper()


def ref_from_url(url: str) -> str:
    """The posting's reference for a job URL, or "" if the URL isn't recognised."""
    try:
        parts = urlparse(url.strip())
    except ValueError:
        return ""
    host = (parts.hostname or "").lower()
    query = parse_qs(parts.query)
    for key in _QUERY_KEYS:
        if query.get(key) and re.fullmatch(r"[\w-]{4,}", query[key][0]):
            return norm(query[key][0])
    for host_pat, path_pat in _URL_RULES:
        if re.search(host_pat, host):
            m = re.search(path_pat, parts.path, re.I)
            if m:
                return norm(m.group(1))
    if "myworkdayjobs.com" in host or "workday" in host:
        m = _WORKDAY_REQ.search(parts.path)
        if m:
            return norm(m.group(1))
    return ""


def refs_from_text(text: str) -> set[str]:
    """References in an email: ID patterns in the text plus IDs from recognised job links."""
    text = text or ""
    refs = {norm(m) for pattern in _TEXT_PATTERNS for m in pattern.findall(text)}
    for url in _URL_IN_TEXT.findall(text):
        if ref := ref_from_url(url.rstrip(".,;")):
            refs.add(ref)
    return {r for r in refs if len(r) >= 4 or r.isdigit()}


def split(value: str | None) -> set[str]:
    return set((value or "").split())


def join(refs: set[str]) -> str:
    return " ".join(sorted(r for r in refs if r))
