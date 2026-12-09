"""Authentication for Mission Control (Firebase Google Sign-In) and internal GCP push endpoints."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from .config import get_settings
from .db import tx
from .ledger import Principal

_firebase_ready = False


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
    email_l = email.lower()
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


def get_principal(request: Request) -> Principal:
    settings = get_settings()
    auth_header = request.headers.get("authorization", "")

    if auth_header.startswith("Bearer "):
        token = auth_header.removeprefix("Bearer ").strip()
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
