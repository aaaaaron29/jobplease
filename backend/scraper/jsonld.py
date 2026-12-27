"""Extract JobPosting data from JSON-LD <script> tags."""

import json
import re
from bs4 import BeautifulSoup

from .text_fields import find_salary, find_work_mode


def _walk(obj):
    """Yield every dict in a nested JSON structure."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def _strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", " ", s or "").strip()


def extract_jsonld(html: str) -> dict | None:
    soup = BeautifulSoup(html, "lxml")
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text() or ""
        try:
            data = json.loads(raw)
        except Exception:
            try:
                # Some sites embed multiple JSON objects concatenated
                data = json.loads(raw.replace("\n", " "))
            except Exception:
                continue
        for node in _walk(data):
            t = node.get("@type")
            types = t if isinstance(t, list) else [t]
            if "JobPosting" in types:
                return _from_jobposting(node)
    return None


def _from_jobposting(node: dict) -> dict:
    out = {
        "title": node.get("title", "") or "",
        "company": "",
        "location": "",
        "work_mode": "",
        "salary": "",
        "description": _strip_html(node.get("description", "")),
        "date_posted": (node.get("datePosted") or "")[:10],
    }

    org = node.get("hiringOrganization") or {}
    if isinstance(org, dict):
        out["company"] = org.get("name", "") or ""

    loc = node.get("jobLocation")
    if isinstance(loc, list) and loc:
        loc = loc[0]
    if isinstance(loc, dict):
        addr = loc.get("address") or {}
        if isinstance(addr, dict):
            parts = [addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry")]
            out["location"] = ", ".join(p for p in parts if p)

    job_type = node.get("jobLocationType") or ""
    if "TELECOMMUTE" in str(job_type).upper() or node.get("applicantLocationRequirements"):
        out["work_mode"] = "Remote"

    salary = node.get("baseSalary")
    if isinstance(salary, dict):
        val = salary.get("value") or {}
        if isinstance(val, dict):
            mn, mx, unit = val.get("minValue"), val.get("maxValue"), val.get("unitText", "")
            cur = salary.get("currency", "")
            if mn and mx:
                out["salary"] = f"{cur} {mn}-{mx} {unit}".strip()
            elif val.get("value"):
                out["salary"] = f"{cur} {val.get('value')} {unit}".strip()

    # Many boards leave these out of the JSON-LD but state them in the description.
    out["salary"] = out["salary"] or find_salary(out["description"])
    out["work_mode"] = out["work_mode"] or find_work_mode(out["location"], out["description"])
    return out
