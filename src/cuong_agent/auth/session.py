"""Signed httpOnly session cookies (staff CMS / driver anon)."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Any, Literal

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

OwnerKind = Literal["cms", "anon"]
ChatModeKind = Literal["staff", "driver"]

STAFF_COOKIE = "cargill_staff_session"
ANON_COOKIE = "cargill_anon_id"
STAFF_MAX_AGE_S = 12 * 60 * 60
ANON_MAX_AGE_S = 365 * 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class SessionUser:
    owner_id: str
    owner_kind: OwnerKind
    name: str
    roles: tuple[str, ...]
    uname: str = ""


def _serializer(secret: str, salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key=secret, salt=salt)


def sign_staff_session(
    secret: str,
    *,
    sub: str,
    name: str,
    roles: list[str] | tuple[str, ...],
    uname: str = "",
) -> str:
    ser = _serializer(secret, "staff-session-v1")
    return str(
        ser.dumps(
            {
                "sub": str(sub),
                "name": str(name),
                "uname": str(uname),
                "roles": list(roles),
                "kind": "cms",
            }
        )
    )


def load_staff_session(secret: str, token: str | None) -> SessionUser | None:
    if not token or not secret:
        return None
    ser = _serializer(secret, "staff-session-v1")
    try:
        data: dict[str, Any] = ser.loads(token, max_age=STAFF_MAX_AGE_S)
    except (BadSignature, SignatureExpired):
        return None
    roles = tuple(str(r) for r in (data.get("roles") or []))
    return SessionUser(
        owner_id=str(data.get("sub") or ""),
        owner_kind="cms",
        name=str(data.get("name") or ""),
        uname=str(data.get("uname") or ""),
        roles=roles,
    )


def sign_anon_id(secret: str, anon_id: str | None = None) -> tuple[str, str]:
    """Return (anon_id, signed_cookie_value)."""
    aid = anon_id or secrets.token_hex(16)
    ser = _serializer(secret, "anon-id-v1")
    return aid, str(ser.dumps({"id": aid, "kind": "anon", "iat": int(time.time())}))


def load_anon_id(secret: str, token: str | None) -> str | None:
    if not token or not secret:
        return None
    ser = _serializer(secret, "anon-id-v1")
    try:
        data: dict[str, Any] = ser.loads(token, max_age=ANON_MAX_AGE_S)
    except (BadSignature, SignatureExpired):
        return None
    aid = str(data.get("id") or "")
    return aid or None


def safe_next_path(next_path: str | None) -> str:
    """Chỉ cho phép path tương đối nội bộ (tránh open redirect)."""
    if not next_path:
        return "/"
    n = next_path.strip()
    if not n.startswith("/") or n.startswith("//") or "://" in n:
        return "/"
    return n
