"""CMS → Chatbot SSO token (HMAC-SHA256, base64url, single-use nonce)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any, Protocol

# Golden vector (BOTH repos) — secret is TEST ONLY, never production.
GOLDEN_SSO_SECRET = "test-secret-0123456789abcdef0123456789abcdef"
GOLDEN_SSO_PAYLOAD_JSON = (
    '{"v":1,"sub":"42","name":"Test User","uname":"test","roles":["ADMIN"],'
    '"iat":1765900000,"exp":1765900120,"nonce":"00112233445566778899aabbccddeeff"}'
)
GOLDEN_SSO_TOKEN = (
    "eyJ2IjoxLCJzdWIiOiI0MiIsIm5hbWUiOiJUZXN0IFVzZXIiLCJ1bmFtZSI6InRlc3Qi"
    "LCJyb2xlcyI6WyJBRE1JTiJdLCJpYXQiOjE3NjU5MDAwMDAsImV4cCI6MTc2NTkwMDEy"
    "MCwibm9uY2UiOiIwMDExMjIzMzQ0NTU2Njc3ODg5OWFhYmJjY2RkZWVmZiJ9"
    ".MzmWQExOUM_rlqF8u2cZIST6wS1OEc4ErYBIfU2CcNw"
)

CLOCK_SKEW_S = 30
IAT_FUTURE_MAX_S = 5 * 60


class NonceStore(Protocol):
    async def try_consume(self, nonce: str, *, expires_at_unix: int) -> bool:
        """True nếu nonce mới (được ghi); False nếu đã dùng."""


@dataclass(frozen=True, slots=True)
class SsoClaims:
    sub: str
    name: str
    uname: str
    roles: tuple[str, ...]
    iat: int
    exp: int
    nonce: str
    v: int = 1


class SsoError(Exception):
    def __init__(self, code: str, message: str = "SSO token không hợp lệ") -> None:
        self.code = code
        super().__init__(message)


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def build_payload_json(
    *,
    sub: str,
    name: str,
    uname: str,
    roles: list[str] | tuple[str, ...],
    iat: int,
    exp: int,
    nonce: str,
    v: int = 1,
) -> str:
    """Compact JSON, keys đúng thứ tự contract (không khoảng trắng)."""
    roles_json = json.dumps(list(roles), ensure_ascii=False, separators=(",", ":"))
    return (
        f'{{"v":{int(v)},"sub":{json.dumps(str(sub), ensure_ascii=False)},'
        f'"name":{json.dumps(str(name), ensure_ascii=False)},'
        f'"uname":{json.dumps(str(uname), ensure_ascii=False)},'
        f'"roles":{roles_json},'
        f'"iat":{int(iat)},"exp":{int(exp)},'
        f'"nonce":{json.dumps(str(nonce), ensure_ascii=False)}}}'
    )


def sign_token(payload_json: str, secret: str) -> str:
    payload_b64 = b64url_encode(payload_json.encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{b64url_encode(sig)}"


def issue_token(
    *,
    secret: str,
    sub: str,
    name: str,
    uname: str,
    roles: list[str] | tuple[str, ...] = (),
    now: int | None = None,
    ttl_s: int = 120,
    nonce: str | None = None,
) -> str:
    iat = int(now if now is not None else time.time())
    exp = iat + int(ttl_s)
    nonce_hex = nonce or secrets.token_hex(16)
    payload = build_payload_json(
        sub=sub, name=name, uname=uname, roles=roles, iat=iat, exp=exp, nonce=nonce_hex
    )
    return sign_token(payload, secret)


def _parse_claims(payload_obj: dict[str, Any]) -> SsoClaims:
    if int(payload_obj.get("v", -1)) != 1:
        raise SsoError("SSO_VERSION", "Phiên bản token không hỗ trợ")
    roles_raw = payload_obj.get("roles") or []
    if not isinstance(roles_raw, list):
        raise SsoError("SSO_ROLES", "roles phải là mảng")
    roles = tuple(str(r) for r in roles_raw)
    return SsoClaims(
        sub=str(payload_obj["sub"]),
        name=str(payload_obj.get("name") or ""),
        uname=str(payload_obj.get("uname") or ""),
        roles=roles,
        iat=int(payload_obj["iat"]),
        exp=int(payload_obj["exp"]),
        nonce=str(payload_obj["nonce"]),
        v=1,
    )


async def verify_token(
    token: str,
    *,
    secret: str,
    nonce_store: NonceStore,
    now: int | None = None,
) -> SsoClaims:
    """Verify HMAC (constant-time), clock skew, single-use nonce."""
    if not secret or len(secret.encode("utf-8")) < 32:
        raise SsoError("SSO_CONFIG", "SSO chưa cấu hình")
    parts = (token or "").split(".")
    if len(parts) != 2:
        raise SsoError("SSO_FORMAT")
    payload_b64, sig_b64 = parts
    try:
        expected = hmac.new(
            secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        got = b64url_decode(sig_b64)
    except Exception as exc:
        raise SsoError("SSO_FORMAT") from exc
    if not hmac.compare_digest(expected, got):
        raise SsoError("SSO_SIG")
    try:
        raw = b64url_decode(payload_b64).decode("utf-8")
        obj = json.loads(raw)
    except Exception as exc:
        raise SsoError("SSO_PAYLOAD") from exc
    if not isinstance(obj, dict):
        raise SsoError("SSO_PAYLOAD")
    claims = _parse_claims(obj)
    ts = int(now if now is not None else time.time())
    if claims.exp + CLOCK_SKEW_S < ts:
        raise SsoError("SSO_EXPIRED", "Token đã hết hạn")
    if claims.iat > ts + IAT_FUTURE_MAX_S:
        raise SsoError("SSO_IAT", "Token iat không hợp lệ")
    consumed = await nonce_store.try_consume(claims.nonce, expires_at_unix=claims.exp + 300)
    if not consumed:
        raise SsoError("SSO_NONCE", "Token đã dùng")
    return claims
