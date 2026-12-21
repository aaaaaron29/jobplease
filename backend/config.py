"""Runtime configuration, read from environment variables.

A `.env` file in the repo root is loaded if present. Variables already set in
the environment take precedence over `.env`.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = Path(os.environ.get("ENV_FILE") or ROOT / ".env").resolve()
load_dotenv(ENV_FILE)


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "on"}


# "production" disables the interactive API docs.
APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"

# Localhost by default. In production a reverse proxy terminates HTTPS in front of it.
HOST = os.environ.get("HOST", "127.0.0.1").strip()
PORT = int(os.environ.get("PORT", "8000"))

# ── Auth ──────────────────────────────────────────────────────────────────────
# Argon2 hash of the single user's password. Set with: python -m backend.cli set-password
APP_PASSWORD_HASH = os.environ.get("APP_PASSWORD_HASH", "").strip()
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "30"))
# Secure cookies need HTTPS, so they're off by default for local http://127.0.0.1.
COOKIE_SECURE = _bool("COOKIE_SECURE", IS_PRODUCTION)
# Origins allowed to make state-changing API requests (comma-separated, no trailing slash).
_DEFAULT_ORIGINS = ",".join(
    f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (PORT, 5173)
)
ALLOWED_ORIGINS = {
    origin.strip().rstrip("/")
    for origin in os.environ.get("ALLOWED_ORIGINS", _DEFAULT_ORIGINS).split(",")
    if origin.strip()
}

# IANA timezone for calendar days (date applied, "today", weeks). Datetimes are stored in UTC.
APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "America/New_York").strip()

DB_PATH = Path(os.environ.get("DB_PATH") or ROOT / "jobs.db").resolve()

# Headless-Chromium scrape tier. Disabled on the VPS (memory, and datacenter IPs get blocked).
SCRAPE_PLAYWRIGHT = _bool("SCRAPE_PLAYWRIGHT", True)

# ── Gmail ─────────────────────────────────────────────────────────────────────
# OAuth Desktop client from Google Cloud, and the token written by `gmail-auth`.
GMAIL_CLIENT_SECRET = Path(os.environ.get("GMAIL_CLIENT_SECRET") or ROOT / "client_secret.json").resolve()
GMAIL_TOKEN = Path(os.environ.get("GMAIL_TOKEN") or ROOT / "token.json").resolve()
# When set, `gmail-auth` refuses a token for any other mailbox.
GMAIL_ACCOUNT = os.environ.get("GMAIL_ACCOUNT", "").strip().lower()

# ── Email capture ─────────────────────────────────────────────────────────────
# In-app poll interval. 0 disables it (e.g. when a systemd timer runs `poll-email`).
EMAIL_POLL_MINUTES = int(os.environ.get("EMAIL_POLL_MINUTES", "10"))
# How far back the first poll looks, before history IDs take over.
EMAIL_BACKFILL_DAYS = int(os.environ.get("EMAIL_BACKFILL_DAYS", "30"))
# Body characters sent to the LLM per email. Bodies are never stored.
EMAIL_BODY_CHARS = int(os.environ.get("EMAIL_BODY_CHARS", "6000"))
# Max emails classified per poll, to cap API spend after a long gap.
EMAIL_MAX_PER_POLL = int(os.environ.get("EMAIL_MAX_PER_POLL", "50"))

# ── LLM ───────────────────────────────────────────────────────────────────────
# Haiku: email classification and page extraction are simple, high-volume tasks.
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5").strip()
LLM_EFFORT = os.environ.get("LLM_EFFORT", "low").strip()  # low | medium | high
