"""Greenhouse postings, read from the public Job Board API instead of the page.

Greenhouse job pages carry no JSON-LD, so the generic parser would guess the company from the
subdomain ("Job-Boards") and miss the location. The API returns the real company name,
location, posted date and pay ranges.
"""

import html
import json
import re
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from .text_fields import find_salary, find_work_mode

_HOST = re.compile(r"^(?:job-)?boards(\.eu)?\.greenhouse\.io$")


def greenhouse_ids(url: str) -> tuple[str, str, bool] | None:
    """(board token, job id, is_eu) for a Greenhouse job URL, else None.

    Handles boards.greenhouse.io/<token>/jobs/<id>, job-boards.greenhouse.io/<token>/jobs/<id>
    (and their .eu. hosts) and the embed form /embed/job_app?for=<token>&token=<id>.
    """
    p = urlparse(url)
    m = _HOST.match(p.netloc.lower().removeprefix("www."))
    if not m:
        return None
    eu = bool(m.group(1))
    path = re.match(r"^/([\w-]+)/jobs/(\d+)", p.path)
    if path:
        return path.group(1), path.group(2), eu
    q = parse_qs(p.query)
    if p.path.startswith("/embed/job_app") and q.get("for") and q.get("token", [""])[0].isdigit():
        return q["for"][0], q["token"][0], eu
    return None


def _pay(ranges: list) -> str:
    """'$100,000 – $140,000' from the API's pay_input_ranges (amounts in cents)."""
    for r in ranges or []:
        lo, hi = r.get("min_cents"), r.get("max_cents")
        if not lo:
            continue
        cur = r.get("currency_type") or "USD"
        fmt = (lambda c: f"${c / 100:,.0f}") if cur == "USD" else (lambda c: f"{cur} {c / 100:,.0f}")
        return f"{fmt(lo)} – {fmt(hi)}" if hi and hi != lo else fmt(lo)
    return ""


def scrape_greenhouse(url: str, fetch: Callable[[str], str | None]) -> dict | None:
    """Posting fields from the Job Board API, or None when the URL is not Greenhouse or the call fails."""
    ids = greenhouse_ids(url)
    if not ids:
        return None
    token, job_id, eu = ids
    api = f"https://boards-api{'.eu' if eu else ''}.greenhouse.io/v1/boards/{token}/jobs/{job_id}?pay_transparency=true"
    raw = fetch(api)
    if not raw:
        return None
    try:
        d = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(d, dict) or not d.get("title"):
        return None

    # content is HTML that the API also entity-escapes.
    text = BeautifulSoup(html.unescape(d.get("content") or ""), "lxml").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    location = (d.get("location") or {}).get("name", "") or ""
    return {
        "title": d.get("title", ""),
        "company": d.get("company_name", "") or "",
        "location": location,
        "work_mode": find_work_mode(location, text),
        "salary": _pay(d.get("pay_input_ranges")) or find_salary(text),
        "description": text,
        "date_posted": (d.get("first_published") or d.get("updated_at") or "")[:10],
    }
