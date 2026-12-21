"""Test setup: isolated temporary database and env file, a known password, no headless browser.

Environment variables are set before any `backend` import, so a developer's
`.env` is never read and real data is never touched.
"""

import os
import tempfile
from pathlib import Path

import pytest
from argon2 import PasswordHasher

TEST_PASSWORD = "correct horse battery staple"

_TMP = Path(tempfile.mkdtemp(prefix="jobtracker-test-"))
os.environ["ENV_FILE"] = str(_TMP / "test.env")  # doesn't exist, so nothing is loaded from disk
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["SCRAPE_PLAYWRIGHT"] = "0"
os.environ["APP_ENV"] = "development"
os.environ["ALLOWED_ORIGINS"] = "http://testserver"
os.environ["APP_PASSWORD_HASH"] = PasswordHasher().hash(TEST_PASSWORD)
os.environ["GMAIL_TOKEN"] = str(_TMP / "token.json")  # never the real token
os.environ["GMAIL_CLIENT_SECRET"] = str(_TMP / "client_secret.json")
os.environ["GMAIL_ACCOUNT"] = ""
os.environ["EMAIL_POLL_MINUTES"] = "0"  # no background poller during tests
os.environ["ANTHROPIC_API_KEY"] = ""  # never call the real API


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from backend.auth import throttle

    throttle.reset()
    yield
    throttle.reset()


@pytest.fixture()
def anon_client():
    """HTTP client with no session."""
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as test_client:  # context manager runs the startup hook
        yield test_client


@pytest.fixture()
def client(anon_client):
    """HTTP client signed in as the owner."""
    r = anon_client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    return anon_client


@pytest.fixture()
def tmp_db_path(tmp_path):
    return tmp_path / "scratch.db"
