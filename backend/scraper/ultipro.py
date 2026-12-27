"""UKG Pro Recruiting (UltiPro) postings, read from the JSON the page embeds.

The page is rendered by JavaScript, so the generic parser sees an empty shell and names the
company "Recruiting" after the subdomain. The server still embeds the posting as
`new US.Opportunity.CandidateOpportunityDetail({...})`: title, locations, description, posted
date and pay fields. The company name is not in it, so it comes from the employer's logo link
(`logoHref: 'https://www.acme.edu/'`), expanded to the full name the description uses.
"""

import html as html_lib
import json
import re
from collections import Counter
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .text_fields import find_salary, find_work_mode

_MARKER = "CandidateOpportunityDetail("


def is_ultipro(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return host.endswith("ultipro.com") or host.endswith("rec.pro.ukg.net")


def _company(page: str, text: str) -> str:
    """'Acme University' from logoHref 'https://www.acme.edu/' and a description naming it."""
    m = re.search(r"logoHref:\s*['\"](https?://[^'\"]+)['\"]", page)
    if not m:
        return ""
    host = urlparse(m.group(1)).netloc.lower().removeprefix("www.")
    stem = host.split(".")[0]
    if not stem or stem in {"ultipro", "ukg", "careers", "jobs"}:
        return ""
    # A capitalized phrase in the text that starts with the domain's name: multi-word names first, then the most common.
    found = Counter(
        p.strip() for p in re.findall(rf"\b((?i:{re.escape(stem)})(?:\s+(?:of\s+)?[A-Z][\w&'.-]*){{0,3}})", text)
        if p[:1].isupper()
    )
    if found:
        best = max(found.items(), key=lambda kv: (" " in kv[0], kv[1], len(kv[0])))[0]
        return best.rstrip(".,")
    return stem.title()


def _pay(d: dict) -> str:
    def money(v, cur):
        return f"${v:,.0f}" if cur in ("", "USD", None) else f"{cur} {v:,.0f}"

    cur = d.get("CompensationCurrencyCode") or d.get("PayRangeCurrencyCode") or "USD"
    for lo_k, hi_k, unit in (("CompensationAnnualMinimum", "CompensationAnnualMaximum", " a year"),
                             ("CompensationHourlyMinimum", "CompensationHourlyMaximum", " an hour")):
        lo, hi = d.get(lo_k), d.get(hi_k)
        if lo:
            return (f"{money(lo, cur)} – {money(hi, cur)}" if hi and hi != lo else money(lo, cur)) + unit
    pr = d.get("PayRange") or {}
    if d.get("PayRangeVisible") and pr.get("PayRangeMinimum"):
        lo, hi = pr["PayRangeMinimum"], pr.get("PayRangeMaximum")
        return f"{money(lo, cur)} – {money(hi, cur)}" if hi and hi != lo else money(lo, cur)
    return ""


def parse_ultipro(page: str) -> dict | None:
    """Posting fields from an UltiPro opportunity page, or None when the JSON is not there."""
    i = page.find(_MARKER)
    if i < 0:
        return None
    try:
        d, _ = json.JSONDecoder().raw_decode(page[i + len(_MARKER):])
    except ValueError:
        return None
    if not isinstance(d, dict) or not d.get("Title"):
        return None

    text = BeautifulSoup(d.get("Description") or "", "lxml").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", html_lib.unescape(text))
    names = []
    for loc in d.get("Locations") or []:
        addr = loc.get("Address") or {}
        name = loc.get("LocalizedName") or ", ".join(
            p for p in [addr.get("City"), (addr.get("State") or {}).get("Code")] if p)
        if name and name not in names:
            names.append(name)
    location = "; ".join(names)
    return {
        "title": d["Title"],
        "company": _company(page, text),
        "location": location,
        "work_mode": find_work_mode(location, text),
        "salary": _pay(d) or find_salary(text),
        "description": text,
        "date_posted": (d.get("PostedDate") or "")[:10],
    }
