"""Gmail API access: read-only, one mailbox.

`gmail-auth` (backend/cli.py) runs Google's Desktop OAuth flow once on a
machine with a browser and saves `token.json`. The server and poller only ever
load that file and refresh it; they never run an OAuth redirect themselves.
"""

import json
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from backend import config

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class GmailNotConnected(RuntimeError):
    """No usable token: run `python -m backend.cli gmail-auth`."""


def save_token(creds: Credentials, path: Path) -> None:
    """Write the token readable by the owner only (where the OS supports it)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(creds.to_json(), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)


def check_scopes(granted: list[str] | None) -> None:
    """Refuse tokens that carry anything beyond gmail.readonly."""
    extra = set(granted or []) - set(SCOPES)
    if extra:
        raise GmailNotConnected(f"Token has scopes beyond gmail.readonly: {sorted(extra)}")
    if not set(SCOPES) <= set(granted or []):
        raise GmailNotConnected("Token is missing the gmail.readonly scope.")


def run_auth_flow(client_secret: Path, open_browser: bool = True) -> Credentials:
    if not client_secret.exists():
        raise GmailNotConnected(f"OAuth client file not found: {client_secret}")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), scopes=SCOPES)
    # prompt=consent guarantees a refresh token even on re-authorisation.
    creds = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        open_browser=open_browser,
        access_type="offline",
        prompt="consent",
        login_hint=config.GMAIL_ACCOUNT or None,
    )
    if not creds.refresh_token:
        raise GmailNotConnected("Google returned no refresh token. Run gmail-auth again.")
    check_scopes(list(creds.scopes or []))
    return creds


def load_credentials(path: Path | None = None) -> Credentials:
    """Load token.json, refreshing (and re-saving) the access token when expired."""
    path = path or config.GMAIL_TOKEN
    if not path.exists():
        raise GmailNotConnected(f"No Gmail token at {path}. Run: python -m backend.cli gmail-auth")
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GmailNotConnected(f"Unreadable Gmail token at {path}: {e}") from e
    check_scopes(info.get("scopes"))
    creds = Credentials.from_authorized_user_info(info, SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise GmailNotConnected("Gmail token has no refresh token. Run gmail-auth again.")
        try:
            creds.refresh(Request())
        except Exception as e:  # google.auth.exceptions.RefreshError and transport errors
            raise GmailNotConnected(f"Gmail token refresh failed ({e}). Run gmail-auth again.") from e
        save_token(creds, path)
    return creds


def build_service(creds: Credentials | None = None):
    return build("gmail", "v1", credentials=creds or load_credentials(), cache_discovery=False)


def mailbox_address(service) -> str:
    return service.users().getProfile(userId="me").execute()["emailAddress"].lower()
