"""
Lightweight HMAC-signed multi-user authentication for the React webapp backend.

Supports 1 Admin + up to N standard Users (default 3 users):
  Admin env vars:
    WEBAPP_ADMIN_EMAIL=admin@accredian.com
    WEBAPP_ADMIN_PASSWORD=admin123
    WEBAPP_ADMIN_NAME=Administrator

  Standard user env vars (optional overrides, or WEBAPP_USERS_JSON):
    WEBAPP_USER_1_EMAIL=user1@accredian.com
    WEBAPP_USER_1_PASSWORD=user123
    WEBAPP_USER_1_NAME=QA Reviewer 1
    WEBAPP_USER_2_EMAIL=user2@accredian.com
    ...
    WEBAPP_USER_3_EMAIL=user3@accredian.com
    ...
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Optional

from fastapi import Header, HTTPException

_TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days
_EPHEMERAL_SECRET = secrets.token_urlsafe(32)


def _get_secret() -> str:
    return os.environ.get("WEBAPP_AUTH_SECRET", "").strip() or _EPHEMERAL_SECRET


def get_all_accounts() -> list[dict[str, str]]:
    """Return all configured accounts (1 admin + 3 standard users)."""
    accounts: list[dict[str, str]] = [
        {
            "email": os.environ.get("WEBAPP_ADMIN_EMAIL", "admin@accredian.com").strip().lower(),
            "password": os.environ.get("WEBAPP_ADMIN_PASSWORD", "admin123"),
            "name": os.environ.get("WEBAPP_ADMIN_NAME", "Administrator").strip() or "Administrator",
            "role": "admin",
        }
    ]

    users_json = os.environ.get("WEBAPP_USERS_JSON", "").strip()
    if users_json:
        try:
            parsed = json.loads(users_json)
            if isinstance(parsed, list):
                for idx, u in enumerate(parsed, 1):
                    em = str(u.get("email") or "").strip().lower()
                    pw = str(u.get("password") or "")
                    nm = str(u.get("name") or f"User {idx}").strip()
                    if em and pw:
                        accounts.append({"email": em, "password": pw, "name": nm, "role": "user"})
                return accounts
        except Exception:
            pass

    for idx in (1, 2, 3):
        em = os.environ.get(f"WEBAPP_USER_{idx}_EMAIL", f"user{idx}@accredian.com").strip().lower()
        pw = os.environ.get(f"WEBAPP_USER_{idx}_PASSWORD", f"user{idx}123")
        nm = os.environ.get(f"WEBAPP_USER_{idx}_NAME", f"QA User {idx}").strip() or f"QA User {idx}"
        if em and pw:
            accounts.append({"email": em, "password": pw, "name": nm, "role": "user"})

    return accounts


def verify_credentials(email: str, password: str) -> Optional[dict[str, str]]:
    cand_email = (email or "").strip().lower()
    cand_password = password or ""
    for acc in get_all_accounts():
        email_ok = hmac.compare_digest(cand_email, acc["email"])
        pass_ok = hmac.compare_digest(cand_password, acc["password"])
        if email_ok and pass_ok:
            return {
                "email": acc["email"],
                "name": acc["name"],
                "role": acc["role"],
            }
    return None


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(user: dict[str, Any]) -> str:
    payload = {
        "email": user["email"],
        "name": user["name"],
        "role": user.get("role", "user"),
        "exp": int(time.time()) + _TOKEN_TTL_SECONDS,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        _get_secret().encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Optional[dict[str, Any]]:
    try:
        parts = (token or "").split(".")
        if len(parts) != 2:
            return None
        payload_b64, sig_b64 = parts
        expected_sig = hmac.new(
            _get_secret().encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(sig_b64, _b64url_encode(expected_sig)):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return {
            "email": payload.get("email"),
            "name": payload.get("name"),
            "role": payload.get("role", "user"),
        }
    except Exception:
        return None


def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated.")
    token = authorization.split(" ", 1)[1].strip()
    user = decode_access_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please sign in again.")
    return user


def get_optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[dict[str, Any]]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return decode_access_token(authorization.split(" ", 1)[1].strip())


def get_current_admin(authorization: Optional[str] = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user
