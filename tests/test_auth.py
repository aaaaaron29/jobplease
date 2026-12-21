"""Login, sessions, throttling, CSRF, and scraper SSRF protection."""

import socket
from datetime import timedelta

import pytest
from dotenv import dotenv_values

from conftest import TEST_PASSWORD

PROTECTED = [
    ("GET", "/api/jobs"),
    ("GET", "/api/stats"),
    ("GET", "/api/stats/goals"),
    ("GET", "/api/settings"),
    ("GET", "/api/outreach"),
    ("GET", "/api/export/csv"),
    ("POST", "/api/jobs/scrape"),
    ("POST", "/api/jobs"),
]


# ── Access control ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("method,path", PROTECTED)
def test_protected_routes_need_a_session(anon_client, method, path):
    r = anon_client.request(method, path, json={} if method == "POST" else None)
    assert r.status_code == 401


def test_health_and_me_without_session(anon_client):
    assert anon_client.get("/api/health").status_code == 200
    assert anon_client.get("/api/auth/me").status_code == 401


def test_login_sets_secure_cookie_attributes(anon_client):
    r = anon_client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "jt_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert anon_client.get("/api/auth/me").status_code == 200
    assert anon_client.get("/api/jobs").status_code == 200


def test_wrong_password_rejected(anon_client):
    r = anon_client.post("/api/auth/login", json={"password": "nope"})
    assert r.status_code == 401
    assert "set-cookie" not in r.headers


def test_token_is_stored_hashed(client):
    from backend.db import SessionLocal
    from backend.models import AuthSession

    token = client.cookies.get("jt_session")
    with SessionLocal() as db:
        ids = [s.id for s in db.query(AuthSession).all()]
    assert token not in ids
    assert all(len(i) == 64 for i in ids)


def test_logout_revokes_the_token(client):
    token = client.cookies.get("jt_session")
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set("jt_session", token)  # replaying the old cookie must not work
    assert client.get("/api/auth/me").status_code == 401


def test_login_rotates_the_session(client):
    old = client.cookies.get("jt_session")
    assert client.post("/api/auth/login", json={"password": TEST_PASSWORD}).status_code == 200
    new = client.cookies.get("jt_session")
    assert new != old
    client.cookies.set("jt_session", old)
    assert client.get("/api/auth/me").status_code == 401


def test_expired_session_rejected(client):
    from backend.auth import utcnow
    from backend.db import SessionLocal
    from backend.models import AuthSession

    with SessionLocal() as db:
        for s in db.query(AuthSession).all():
            s.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_no_password_configured(anon_client, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "APP_PASSWORD_HASH", "")
    r = anon_client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert r.status_code == 503


# ── Throttling ────────────────────────────────────────────────────────────────

def test_lockout_after_repeated_failures(anon_client):
    from backend.auth import throttle

    for _ in range(throttle.FREE_ATTEMPTS):
        assert anon_client.post("/api/auth/login", json={"password": "bad"}).status_code == 401

    # Locked: even the correct password is refused, with Retry-After.
    r = anon_client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0

    throttle.locked_until = 0  # lock expires
    assert anon_client.post("/api/auth/login", json={"password": TEST_PASSWORD}).status_code == 200
    assert throttle.failures == 0


def test_lockout_escalates():
    from backend.auth import LoginThrottle

    t = LoginThrottle()
    waits = []
    for _ in range(t.FREE_ATTEMPTS + 3):
        t.record_failure()
        waits.append(t.retry_after())
    assert waits[: t.FREE_ATTEMPTS - 1] == [0] * (t.FREE_ATTEMPTS - 1)
    assert waits[t.FREE_ATTEMPTS - 1 :] == [60, 300, 900, 900]


# ── CSRF ──────────────────────────────────────────────────────────────────────

def test_foreign_origin_blocked(client):
    r = client.post("/api/jobs", json={"title": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_allowed_origin_accepted(client):
    r = client.post("/api/jobs", json={"title": "x"}, headers={"Origin": "http://testserver"})
    assert r.status_code == 200


def test_form_content_type_blocked(client):
    r = client.post("/api/jobs", content="title=x",
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415


def test_login_from_foreign_origin_blocked(anon_client):
    r = anon_client.post("/api/auth/login", json={"password": TEST_PASSWORD},
                         headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


# ── SSRF ──────────────────────────────────────────────────────────────────────

def _fake_dns(monkeypatch, mapping):
    def getaddrinfo(host, port, *args, **kwargs):
        if host not in mapping:
            raise socket.gaierror("not found")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (mapping[host], port))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/",
    "http://localhost:8000/api/jobs",
    "http://10.0.0.5/",
    "http://192.168.1.1/",
    "http://169.254.169.254/latest/meta-data/",
    "http://100.100.100.100/",          # CGNAT / Tailscale
    "http://0.0.0.0/",
    "http://[::1]/",
    "http://[::ffff:127.0.0.1]/",
    "file:///etc/passwd",
    "ftp://example.com/",
    "http:///nohost",
])
def test_check_url_blocks_non_public(url):
    from backend.scraper.url_guard import BlockedURLError, check_url

    with pytest.raises(BlockedURLError):
        check_url(url)


def test_check_url_allows_public_and_blocks_rebinding(monkeypatch):
    from backend.scraper.url_guard import BlockedURLError, check_url

    _fake_dns(monkeypatch, {"jobs.example.com": "93.184.216.34", "evil.example.com": "10.1.2.3"})
    check_url("https://jobs.example.com/posting/1")
    with pytest.raises(BlockedURLError):
        check_url("https://evil.example.com/")


def test_redirect_to_private_address_not_followed(monkeypatch):
    from backend.scraper import orchestrator

    _fake_dns(monkeypatch, {"jobs.example.com": "93.184.216.34"})
    monkeypatch.setattr(orchestrator.time, "sleep", lambda s: None)
    calls = []

    class Redirect:
        is_redirect = True
        status_code = 302
        headers = {"location": "http://127.0.0.1:8000/api/jobs"}

    def fake_get(url, **kwargs):
        calls.append(url)
        assert kwargs.get("allow_redirects") is False
        return Redirect()

    monkeypatch.setattr(orchestrator.requests, "get", fake_get)
    assert orchestrator._fetch("https://jobs.example.com/a") is None
    assert calls == ["https://jobs.example.com/a"]


def test_scrape_route_rejects_private_url(client):
    r = client.post("/api/jobs/scrape", json={"url": "http://127.0.0.1:8000/api/jobs"})
    assert r.status_code == 400
    assert "not allowed" in r.json()["detail"]


# ── CLI ───────────────────────────────────────────────────────────────────────

def test_write_env_var_replaces_and_preserves(tmp_path):
    from backend.cli import write_env_var

    env = tmp_path / ".env"
    env.write_text("HOST=127.0.0.1\nAPP_PASSWORD_HASH=old\nPORT=8000\n")
    write_env_var(env, "APP_PASSWORD_HASH", "'new'")
    write_env_var(env, "EXTRA", "1")
    assert dotenv_values(env) == {"HOST": "127.0.0.1", "APP_PASSWORD_HASH": "new", "PORT": "8000", "EXTRA": "1"}


def test_set_password_cli_roundtrip(tmp_path, monkeypatch, client):
    import io

    from argon2 import PasswordHasher

    from backend import cli, config

    env = tmp_path / ".env"
    monkeypatch.setattr(config, "ENV_FILE", env)
    monkeypatch.setattr("sys.stdin", io.StringIO("a brand new password\n"))
    cli.main(["set-password", "--stdin"])

    stored = dotenv_values(env)["APP_PASSWORD_HASH"]
    assert stored.startswith("$argon2id$")  # quotes stripped, `$` not interpolated
    assert PasswordHasher().verify(stored, "a brand new password")
    assert client.get("/api/auth/me").status_code == 401  # existing sessions signed out


def test_set_password_rejects_short(tmp_path, monkeypatch):
    import io

    from backend import cli, config

    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    with pytest.raises(SystemExit):
        cli.main(["set-password", "--stdin"])
    assert not (tmp_path / ".env").exists()
