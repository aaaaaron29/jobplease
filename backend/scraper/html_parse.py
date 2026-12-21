"""Generic HTML parsing fallback using BeautifulSoup heuristics."""

import re
from urllib.parse import urlparse
from bs4 import BeautifulSoup


def _meta(soup, *names):
    for n in names:
        tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
        if tag and tag.get("content"):
            return tag["content"].strip()
    return ""


def _domain_company(url: str) -> str:
    try:
        host = urlparse(url).netloc.replace("www.", "")
        return host.split(".")[0].title()
    except Exception:
        return ""


def parse_html(html: str, url: str = "") -> dict:
    soup = BeautifulSoup(html, "lxml")

    title = _meta(soup, "og:title", "twitter:title")
    if not title and soup.title:
        title = soup.title.get_text(strip=True)
    # Strip " - Company" / " | Company" suffixes that often pollute og:title
    title = re.sub(r"\s*[\|\-–—]\s*[^|\-–—]+$", "", title) if title else ""

    description = _meta(soup, "og:description", "twitter:description", "description")

    # Try common job-content selectors
    body_text = ""
    for sel in [
        '[class*="job-description"]',
        '[class*="jobDescription"]',
        '[class*="description"]',
        "main",
        "article",
    ]:
        node = soup.select_one(sel)
        if node:
            body_text = node.get_text(" ", strip=True)
            if len(body_text) > 200:
                break

    if not body_text:
        body_text = soup.get_text(" ", strip=True)
    body_text = re.sub(r"\s+", " ", body_text)[:8000]

    company = _meta(soup, "og:site_name") or _domain_company(url)

    # Light location/remote heuristics
    work_mode = ""
    blob = (description + " " + body_text).lower()
    if "remote" in blob[:1500]:
        work_mode = "Remote"
    elif "hybrid" in blob[:1500]:
        work_mode = "Hybrid"
    elif "on-site" in blob[:1500] or "onsite" in blob[:1500]:
        work_mode = "Onsite"

    salary = ""
    m = re.search(r"\$\s?\d{2,3}[,\d]*\s?(?:[-–to]+\s?\$?\s?\d{2,3}[,\d]*)?(?:\s?(?:k|K|/yr|per year))?", body_text)
    if m:
        salary = m.group(0).strip()

    return {
        "title": title,
        "company": company,
        "location": "",
        "work_mode": work_mode,
        "salary": salary,
        "description": body_text,
        "summary": description[:400] if description else "",
        "date_posted": "",
    }
