"""Headless-browser fallback for JS-rendered job sites (Workday, LinkedIn, etc.)."""

import logging
from urllib.parse import urlsplit

from .url_guard import BlockedURLError, check_url

logger = logging.getLogger(__name__)


def _make_guard():
    """Route handler that aborts any browser request to a non-public address.
    Results are cached per scheme+host+port for the life of one page load."""
    verdicts: dict[str, bool] = {}

    def guard(route, request):
        parts = urlsplit(request.url)
        if parts.scheme in ("data", "blob", "about"):
            return route.continue_()
        key = f"{parts.scheme}://{parts.netloc}"
        if key not in verdicts:
            try:
                check_url(request.url)
                verdicts[key] = True
            except BlockedURLError:
                verdicts[key] = False
        return route.continue_() if verdicts[key] else route.abort()

    return guard


def fetch_with_playwright(url: str, timeout_ms: int = 20000) -> str | None:
    """Render the page in headless Chromium and return the final HTML, or None on failure."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.warning("Playwright not installed; skipping JS render tier.")
        return None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 900},
            )
            ctx.route("**/*", _make_guard())
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            html = page.content()
            browser.close()
            return html
    except Exception as e:
        logger.warning(f"Playwright fetch failed: {e}")
        return None
