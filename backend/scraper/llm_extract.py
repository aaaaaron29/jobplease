"""LLM-powered structured extraction (final scraper fallback), via backend.llm."""

import logging
import re

from bs4 import BeautifulSoup

from backend import llm

log = logging.getLogger(__name__)


def _clean_html(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    return text[:12000]


def llm_extract(html: str, url: str) -> dict | None:
    if not llm.is_configured():
        return None
    try:
        posting = llm.extract_posting(_clean_html(html), url)
    except llm.LLMUnavailable as e:
        log.warning("LLM scrape tier skipped: %s", e)
        return None
    return {k: (v or "").strip() for k, v in posting.model_dump().items()}
