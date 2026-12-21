"""Gmail connection (plan step 1.3). Google is mocked; nothing hits the network."""

import json
from datetime import datetime, timedelta

import pytest
from google.oauth2.credentials import Credentials

from backend import cli, config, gmail

READONLY = "https://www.googleapis.com/auth/gmail.readonly"


def make_creds(scopes=(READONLY,), refresh_token="r-token", expired=False):
    expiry = datetime.utcnow() + (timedelta(hours=-1) if expired else timedelta(hours=1))
    return Credentials(
        token="a-token",
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id="cid",
        client_secret="csecret",
        scopes=list(scopes),
        expiry=expiry,
    )


class FakeService:
    def __init__(self, address):
        self.address = address

    def users(self):
        return self

    def getProfile(self, userId):
        assert userId == "me"
        return self

    def execute(self):
        return {"emailAddress": self.address}


@pytest.fixture
def token_path(tmp_path, monkeypatch):
    path = tmp_path / "token.json"
    monkeypatch.setattr(config, "GMAIL_TOKEN", path)
    monkeypatch.setattr(config, "GMAIL_CLIENT_SECRET", tmp_path / "client_secret.json")
    monkeypatch.setattr(config, "GMAIL_ACCOUNT", "careers@example.com")
    return path


def test_scope_is_readonly_only():
    assert gmail.SCOPES == [READONLY]
    gmail.check_scopes([READONLY])
    with pytest.raises(gmail.GmailNotConnected, match="beyond"):
        gmail.check_scopes([READONLY, "https://www.googleapis.com/auth/gmail.modify"])
    with pytest.raises(gmail.GmailNotConnected, match="missing"):
        gmail.check_scopes([])


def test_save_and_load_roundtrip(token_path):
    gmail.save_token(make_creds(), token_path)
    assert json.loads(token_path.read_text())["refresh_token"] == "r-token"
    assert not token_path.with_suffix(".json.tmp").exists()
    assert gmail.load_credentials(token_path).token == "a-token"


def test_load_missing_token_explains_fix(token_path):
    with pytest.raises(gmail.GmailNotConnected, match="gmail-auth"):
        gmail.load_credentials(token_path)


def test_load_rejects_broader_scopes(token_path):
    gmail.save_token(make_creds(scopes=("https://mail.google.com/",)), token_path)
    with pytest.raises(gmail.GmailNotConnected):
        gmail.load_credentials(token_path)


def test_expired_token_is_refreshed_and_resaved(token_path, monkeypatch):
    gmail.save_token(make_creds(expired=True), token_path)

    def fake_refresh(self, request):
        self.token = "fresh-token"
        self.expiry = datetime.utcnow() + timedelta(hours=1)

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)
    assert gmail.load_credentials(token_path).token == "fresh-token"
    assert json.loads(token_path.read_text())["token"] == "fresh-token"


def test_failed_refresh_explains_fix(token_path, monkeypatch):
    gmail.save_token(make_creds(expired=True), token_path)

    def boom(self, request):
        raise RuntimeError("invalid_grant")

    monkeypatch.setattr(Credentials, "refresh", boom)
    with pytest.raises(gmail.GmailNotConnected, match="gmail-auth"):
        gmail.load_credentials(token_path)


def test_auth_flow_requires_client_file(token_path):
    with pytest.raises(gmail.GmailNotConnected, match="not found"):
        gmail.run_auth_flow(config.GMAIL_CLIENT_SECRET)


def _fake_flow(monkeypatch, address):
    monkeypatch.setattr(gmail, "run_auth_flow", lambda path, open_browser=True: make_creds())
    monkeypatch.setattr(gmail, "build_service", lambda creds=None: FakeService(address))


def test_cli_saves_token_for_expected_account(token_path, monkeypatch, capsys):
    _fake_flow(monkeypatch, "Careers@Example.com")
    cli.main(["gmail-auth"])
    assert token_path.exists()
    assert "careers@example.com" in capsys.readouterr().out


def test_cli_refuses_wrong_account(token_path, monkeypatch):
    _fake_flow(monkeypatch, "personal@example.com")
    with pytest.raises(SystemExit, match="Token not saved"):
        cli.main(["gmail-auth"])
    assert not token_path.exists()


def test_cli_check_without_token_fails_cleanly(token_path):
    with pytest.raises(SystemExit, match="gmail-auth"):
        cli.main(["gmail-auth", "--check"])
