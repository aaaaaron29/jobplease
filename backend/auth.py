"""Single-user authentication.

- Password: one Argon2 hash in `APP_PASSWORD_HASH` (see `python -m backend.cli set-password`).
- Sessions: a random token in an HttpOnly cookie; the database stores only its
  SHA-256, so a leaked database can't be replayed as a login. Logout deletes
  the row, and changing the password deletes every row.
- Throttling: a single global counter, not per-IP, because requests arrive
  through Vercel's proxy and client IPs can't be trusted.
- CSRF: SameSite=Lax cookies, plus `csrf_guard` on state-changing requests.
"""

import hashlib
import math
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend import config
from backend.db import get_db
from backend.models import AuthSession

COOKIE_NAME = "jt_session"
_hasher = PasswordHasher()


def utcnow() -> datetime:
    """Naive UTC, matching how SQLite returns DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ── Passwords ─────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str) -> bool:
    stored = config.APP_PASSWORD_HASH
    if not stored:
        return False
    try:
        return _hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


# ── Throttling ────────────────────────────────────────────────────────────────

class LoginThrottle:
    """After FREE_ATTEMPTS consecutive failures, each further failure locks login
    for the next LOCKOUT_SECONDS step. A successful login resets it. Lockouts are
    short so an attacker can't keep the owner out for long."""

    FREE_ATTEMPTS = 5
    LOCKOUT_SECONDS = (60, 300, 900)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.failures = 0
        self.locked_until = 0.0

    def retry_after(self) -> int:
        """Seconds until login is allowed again (0 when not locked)."""
        with self._lock:
            return max(0, math.ceil(self.locked_until - time.monotonic()))

    def record_failure(self) -> None:
        with self._lock:
            self.failures += 1
            step = self.failures - self.FREE_ATTEMPTS
            if step >= 0:
                seconds = self.LOCKOUT_SECONDS[min(step, len(self.LOCKOUT_SECONDS) - 1)]
                self.locked_until = time.monotonic() + seconds

    def record_success(self) -> None:
        with self._lock:
            self.reset()


throttle = LoginThrottle()


# ── Sessions ──────────────────────────────────────────────────────────────────

def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user_agent: str = "") -> str:
    now = utcnow()
    token = secrets.token_urlsafe(32)
    db.query(AuthSession).filter(AuthSession.expires_at <= now).delete()
    db.add(AuthSession(
        id=_token_id(token),
        created_at=now,
        expires_at=now + timedelta(days=config.SESSION_DAYS),
        user_agent=(user_agent or "")[:200],
    ))
    db.commit()
    return token


def find_session(db: Session, token: str | None) -> AuthSession | None:
    if not token:
        return None
    session = db.get(AuthSession, _token_id(token))
    if session is None or session.expires_at <= utcnow():
        return None
    return session


def delete_session(db: Session, token: str | None) -> None:
    if token:
        db.query(AuthSession).filter(AuthSession.id == _token_id(token)).delete()
        db.commit()


def delete_all_sessions(db: Session) -> int:
    count = db.query(AuthSession).delete()
    db.commit()
    return count


def require_session(request: Request, db: Session = Depends(get_db)) -> AuthSession:
    """Dependency for every protected route."""
    session = find_session(db, request.cookies.get(COOKIE_NAME))
    if session is None:
        raise HTTPException(401, "Not authenticated")
    return session


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=config.SESSION_DAYS * 86400,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


# ── CSRF ──────────────────────────────────────────────────────────────────────

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


async def csrf_guard(request: Request, call_next):
    """Reject cross-site writes: a present Origin must be allowed, and a request
    body must be JSON (HTML forms can't send JSON cross-site without a preflight)."""
    if request.method in _UNSAFE_METHODS and request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        if origin is not None and origin.rstrip("/") not in config.ALLOWED_ORIGINS:
            return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        has_body = int(request.headers.get("content-length") or 0) > 0 or "transfer-encoding" in request.headers
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if has_body and content_type != "application/json":
            return JSONResponse({"detail": "Content-Type must be application/json"}, status_code=415)
    return await call_next(request)


# ── Routes ────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


@router.post("/login")
def login(data: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    if not config.APP_PASSWORD_HASH:
        raise HTTPException(503, "No password set. Run: python -m backend.cli set-password")

    wait = throttle.retry_after()
    if wait:
        raise HTTPException(429, f"Too many failed attempts. Try again in {wait} seconds.",
                            headers={"Retry-After": str(wait)})

    if not verify_password(data.password):
        throttle.record_failure()
        raise HTTPException(401, "Incorrect password")

    throttle.record_success()
    delete_session(db, request.cookies.get(COOKIE_NAME))  # rotate: never reuse a pre-login token
    _set_cookie(response, create_session(db, request.headers.get("user-agent", "")))
    return {"authenticated": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    delete_session(db, request.cookies.get(COOKIE_NAME))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"authenticated": False}


@router.get("/me")
def me(session: AuthSession = Depends(require_session)):
    return {"authenticated": True, "expires_at": session.expires_at.isoformat() + "Z"}
