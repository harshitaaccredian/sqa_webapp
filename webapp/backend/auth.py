"""
Lightweight HMAC-signed admin authentication for the React webapp backend.

Zero external dependencies (uses Python standard library only).
Configure credentials in your `.env`:
    WEBAPP_ADMIN_EMAIL=admin@accredian.com
    WEBAPP_ADMIN_PASSWORD=your-strong-password
    WEBAPP_ADMIN_NAME=Administrator
    WEBAPP_AUTH_SECRET=random-secret-key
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


def get_admin_credentials() -> tuple[str, str, str]:
    """Return (email, password, display_name) from environment with safe local defaults."""
    email = os.environ.get("WEBAPP_ADMIN_EMAIL", "admin@accredian.com").strip().lower()
    password = os.environ.get("WEBAPP_ADMIN_PASSWORD", "admin123")
    name = os.environ.get("WEBAPP_ADMIN_NAME", "Administrator").strip() or "Administrator"
    return email, password, name


def verify_admin_credentials(email: str, password: str) -> Optional[dict[str, str]]:
    expected_email, expected_password, display_name = get_admin_credentials()
    cand_email = (email or "").strip().lower()
    cand_password = password or ""

    email_ok = hmac.compare_digest(cand_email, expected_email)
    pass_ok = hmac.compare_digest(cand_password, expected_password)
    if not (email_ok and pass_ok):
        return None
    return {
        "email": expected_email,
        "name": display_name,
        "role": "admin",
    }


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(user: dict[str, Any]) -> str:
    payload = {
        "email": user["email"],
        "name": user["name"],
        "role": user.get("role", "admin"),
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
            "role": payload.get("role", "admin"),
        }
    except Exception:
        return None


def get_current_admin(authorization: Optional[str] = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated.")
    token = authorization.split(" ", 1)[1].strip()
    user = decode_access_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please sign in again.")
    return user
