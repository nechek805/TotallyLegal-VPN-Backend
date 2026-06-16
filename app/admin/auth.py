"""Simple session-cookie based admin auth (no JWT — admin panel is server-rendered)."""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, HTTPException, status

# In-memory session store (sufficient for single-instance MVP)
_sessions: dict[str, dict] = {}
SESSION_TTL_HOURS = 8


def create_session(user_id: int, email: str) -> str:
    token = secrets.token_urlsafe(32)
    _sessions[token] = {
        "user_id": user_id,
        "email": email,
        "expires_at": datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS),
    }
    return token


def get_session(token: str) -> dict | None:
    s = _sessions.get(token)
    if not s:
        return None
    if s["expires_at"] < datetime.now(timezone.utc):
        _sessions.pop(token, None)
        return None
    return s


def delete_session(token: str) -> None:
    _sessions.pop(token, None)


def require_admin_session(admin_session: str | None = Cookie(default=None)) -> dict:
    if not admin_session:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/admin/login"})
    session = get_session(admin_session)
    if not session:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/admin/login"})
    return session
