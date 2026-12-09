"""Authentication for Mission Control: Telegram OTP sessions, Firebase Google Sign-In, and guarded local bypass."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status

from . import telegram
from .config import get_settings
from .db import tx
from .ledger import Principal

_firebase_ready = False


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _verify_firebase_token(id_token: str) -> dict:
    global _firebase_ready
    import firebase_admin
    from firebase_admin import auth as fb_auth

    if not _firebase_ready:
        if not firebase_admin._apps:
            opts = {"projectId": get_settings().firebase_project_id} if get_settings().firebase_project_id else None
            firebase_admin.initialize_app(options=opts)
        _firebase_ready = True
    return fb_auth.verify_id_token(id_token, check_revoked=False)


def resolve_principal(email: str) -> Principal | None:
    email_l = email.lower().strip()
    settings = get_settings()
    if email_l == settings.owner_email.lower():
        return Principal(email=email_l, role="owner", categories=(), max_risk=100)
    with tx() as conn:
        row = conn.execute(
            "SELECT email, role, categories, max_risk, active FROM reviewers WHERE email = %s",
            (email_l,),
        ).fetchone()
    if not row or not row["active"]:
        return None
    return Principal(
        email=row["email"],
        role=row["role"],
        categories=tuple(row["categories"] or ()),
        max_risk=int(row["max_risk"]),
    )


def request_telegram_code(email: str) -> dict:
    """Send a 6-digit single-use login code to an authorised reviewer's Telegram chat."""
    email_l = email.lower().strip()
    with tx() as conn:
        row = conn.execute(
            "SELECT email, telegram_user_id, active FROM reviewers WHERE email = %s",
            (email_l,),
        ).fetchone()
        if not row or not row["active"] or not row["telegram_user_id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No active reviewer with a linked Telegram ID for this email.",
            )
        code = f"{secrets.randbelow(1_000_000):06d}"
        expires = datetime.now(timezone.utc) + timedelta(minutes=10)
        conn.execute(
            "INSERT INTO auth_codes (email, code_hash, expires_at) VALUES (%s, %s, %s)",
            (email_l, _sha256(code), expires),
        )
        chat_id = int(row["telegram_user_id"])

    sent = telegram.send_message(
        chat_id,
        f"*Savesmi Mission Control Login Code:* `{code}`\nValid for 10 minutes. Ignore if you didn't request this.",
    )
    if not sent:
        raise HTTPException(status_code=503, detail="Could not deliver code to Telegram.")
    return {"ok": True, "message": "6-digit code sent to @savesmibot on Telegram."}


def verify_telegram_code(email: str, code: str) -> dict:
    """Verify the 6-digit code and issue a 7-day session token."""
    email_l = email.lower().strip()
    code_h = _sha256(code.strip())
    with tx() as conn:
        row = conn.execute(
            """
            SELECT id FROM auth_codes
            WHERE email = %s AND code_hash = %s AND used = false AND expires_at > now()
            ORDER BY created_at DESC LIMIT 1
            """,
            (email_l, code_h),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired code.")
        conn.execute("UPDATE auth_codes SET used = true WHERE id = %s", (row["id"],))
        token = f"ses_{secrets.token_urlsafe(32)}"
        expires = datetime.now(timezone.utc) + timedelta(days=7)
        conn.execute(
            "INSERT INTO auth_sessions (token_hash, email, expires_at) VALUES (%s, %s, %s)",
            (_sha256(token), email_l, expires),
        )
    principal = resolve_principal(email_l)
    if not principal:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorised.")
    return {"token": token, "email": principal.email, "role": principal.role}


def _verify_session_token(token: str) -> Principal | None:
    with tx() as conn:
        row = conn.execute(
            "SELECT email FROM auth_sessions WHERE token_hash = %s AND expires_at > now()",
            (_sha256(token),),
        ).fetchone()
    if not row:
        return None
    return resolve_principal(row["email"])


def get_principal(request: Request) -> Principal:
    settings = get_settings()
    auth_header = request.headers.get("authorization", "")

    if auth_header.startswith("Bearer "):
        token = auth_header.removeprefix("Bearer ").strip()
        if token.startswith("ses_"):
            principal = _verify_session_token(token)
            if principal is None:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired — sign in again")
            return principal
        try:
            claims = _verify_firebase_token(token)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid token: {exc}")
        if not claims.get("email") or not claims.get("email_verified"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verified email required")
        principal = resolve_principal(claims["email"])
        if principal is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not an authorised reviewer")
        return principal

    # Local-only dev bypass (config.require_safe() refuses this outside SAVESMI_ENV=local).
    if settings.dev_auth_bypass and settings.env == "local":
        as_email = request.headers.get("x-dev-email", settings.owner_email)
        principal = resolve_principal(as_email)
        if principal is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"{as_email} not in reviewers")
        return principal

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in required")


def require_owner(principal: Principal = Depends(get_principal)) -> Principal:
    if principal.role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Owner role required")
    return principal
