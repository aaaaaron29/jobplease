"""Tiered scraper: board APIs → JSON-LD → BS4 → Playwright → optional LLM extraction."""

import html
import logging
import time
import requests
from urllib.parse import urljoin
from backend import config, llm
from .url_guard import BlockedURLError, check_url
from .greenhouse import scrape_greenhouse
from .jsonld import extract_jsonld
from .ultipro import is_ultipro, parse_ultipro
from .html_parse import parse_html
from .playwright_scrape import fetch_with_playwright
from .llm_extract import llm_extract

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def _empty(d: dict) -> bool:
    return not (d.get("title") and d.get("company"))


MAX_REDIRECTS = 5


def _fetch(url: str) -> str | None:
    """GET with redirects followed by hand, so every hop passes the SSRF check."""
    try:
        time.sleep(0.4)  # politeness
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            check_url(current)
            r = requests.get(current, headers={"User-Agent": USER_AGENT}, timeout=15,
                             allow_redirects=False)
            if r.is_redirect:
                location = r.headers.get("location")
                if not location:
                    return None
                current = urljoin(current, location)
                continue
            if r.status_code == 200:
                return r.text
            logger.warning(f"HTTP {r.status_code} for {current}")
            return None
        logger.warning(f"Too many redirects for {url}")
    except BlockedURLError as e:
        logger.warning(f"Blocked fetch: {e}")
    except Exception as e:
        logger.warning(f"requests fetch failed: {e}")
    return None


def scrape_job(url: str) -> dict:
    """Scrape a posting. String fields are HTML-unescaped ("&amp;" in JSON-LD → "&")."""
    result = _scrape_job(url)
    for key, value in result.items():
        if isinstance(value, str) and key != "url":
            # Twice: some boards double-encode ("&amp;amp;").
            result[key] = html.unescape(html.unescape(value)).strip()
    return result


def _scrape_job(url: str) -> dict:
    """
    Returns a dict with as many fields as we could extract:
    title, company, location, work_mode, salary, description, summary,
    date_posted, url, source, partial (bool).
    """
    result = {
        "title": "",
        "company": "",
        "location": "",
        "work_mode": "",
        "salary": "",
        "description": "",
        "summary": "",
        "date_posted": "",
        "url": url,
        "source": "manual",
        "partial": True,
    }

    # Tier 0: boards with a public API (Greenhouse pages have no JSON-LD).
    data = scrape_greenhouse(url, _fetch)
    if data and not _empty(data):
        result.update(data)
        result["source"] = "greenhouse"
        result["partial"] = False
        return result

    html = _fetch(url)

    # UltiPro pages are rendered by JavaScript but embed the posting as JSON.
    if html and is_ultipro(url):
        data = parse_ultipro(html)
        if data and not _empty(data):
            result.update(data)
            result["source"] = "ultipro"
            result["partial"] = False
            return result

    # Tier 1: JSON-LD
    if html:
        data = extract_jsonld(html)
        if data and not _empty(data):
            result.update(data)
            result["source"] = "jsonld"
            result["partial"] = False
            return result

    # Tier 2: BS4 HTML parse
    if html:
        data = parse_html(html, url)
        if data and not _empty(data):
            result.update(data)
            result["source"] = "html"
            result["partial"] = False
            return result
        # keep partial data so the form is at least pre-filled
        if data:
            result.update({k: v for k, v in data.items() if v})

    # Tier 3: Playwright (JS-rendered sites). Off when SCRAPE_PLAYWRIGHT=0.
    rendered = fetch_with_playwright(url) if config.SCRAPE_PLAYWRIGHT else None
    if rendered:
        data = extract_jsonld(rendered) or parse_html(rendered, url)
        if data and not _empty(data):
            result.update(data)
            result["source"] = "playwright"
            result["partial"] = False
            return result
        if data:
            result.update({k: v for k, v in data.items() if v})
        html = rendered  # use the rendered HTML for LLM tier

    # Tier 4: LLM extraction (only if API key set and we have *some* HTML)
    if html and llm.is_configured():
        try:
            data = llm_extract(html, url)
            if data and not _empty(data):
                result.update(data)
                result["source"] = "llm"
                result["partial"] = False
                return result
        except Exception as e:
            logger.warning(f"LLM extraction failed: {e}")

    return result
