"""Golden SSO token vector — must match CMS PR exactly."""

from __future__ import annotations

import pytest

from cuong_agent.auth.nonces import MemoryNonceStore
from cuong_agent.auth.sso import (
    GOLDEN_SSO_PAYLOAD_JSON,
    GOLDEN_SSO_SECRET,
    GOLDEN_SSO_TOKEN,
    SsoError,
    build_payload_json,
    sign_token,
    verify_token,
)


def test_golden_token_string_exact() -> None:
    payload = build_payload_json(
        sub="42",
        name="Test User",
        uname="test",
        roles=["ADMIN"],
        iat=1765900000,
        exp=1765900120,
        nonce="00112233445566778899aabbccddeeff",
    )
    assert payload == GOLDEN_SSO_PAYLOAD_JSON
    token = sign_token(payload, GOLDEN_SSO_SECRET)
    assert token == GOLDEN_SSO_TOKEN


@pytest.mark.asyncio
async def test_golden_token_accepted_at_iat_clock() -> None:
    store = MemoryNonceStore()
    claims = await verify_token(
        GOLDEN_SSO_TOKEN,
        secret=GOLDEN_SSO_SECRET,
        nonce_store=store,
        now=1765900000 + 30,
    )
    assert claims.sub == "42"
    assert claims.name == "Test User"
    assert claims.roles == ("ADMIN",)


@pytest.mark.asyncio
async def test_golden_token_rejected_when_expired_wall_clock() -> None:
    """Real wall-clock (now ≫ exp) → reject; inject clock for determinism."""
    store = MemoryNonceStore()
    # Far after exp=1765900120 (token from Dec 2025 era vs "now" Dec 2026+)
    with pytest.raises(SsoError) as ei:
        await verify_token(
            GOLDEN_SSO_TOKEN,
            secret=GOLDEN_SSO_SECRET,
            nonce_store=store,
            now=1_800_000_000,
        )
    assert ei.value.code == "SSO_EXPIRED"


@pytest.mark.asyncio
async def test_nonce_single_use() -> None:
    store = MemoryNonceStore()
    await verify_token(
        GOLDEN_SSO_TOKEN,
        secret=GOLDEN_SSO_SECRET,
        nonce_store=store,
        now=1765900060,
    )
    with pytest.raises(SsoError) as ei:
        await verify_token(
            GOLDEN_SSO_TOKEN,
            secret=GOLDEN_SSO_SECRET,
            nonce_store=store,
            now=1765900060,
        )
    assert ei.value.code == "SSO_NONCE"
