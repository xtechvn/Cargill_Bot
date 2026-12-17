"""CMS TLS verify / CA bundle."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from cuong_agent.cms import client as cms_client_mod
from cuong_agent.cms.client import CmsChatbotClient, CmsSettings


def test_resolve_verify_default_true() -> None:
    s = CmsSettings(cms_api_verify_ssl=True, cms_api_ca_bundle=None)
    assert s.resolve_httpx_verify() is True


def test_resolve_verify_false() -> None:
    s = CmsSettings(cms_api_verify_ssl=False)
    assert s.resolve_httpx_verify() is False


def test_ca_bundle_wins_over_bool(tmp_path: Path) -> None:
    bundle = tmp_path / "ca.pem"
    bundle.write_text("dummy", encoding="utf-8")
    s = CmsSettings(cms_api_verify_ssl=False, cms_api_ca_bundle=bundle)
    assert s.resolve_httpx_verify() == str(bundle)


def test_subprocess_env_includes_ssl_flags(tmp_path: Path) -> None:
    bundle = tmp_path / "corp-ca.pem"
    bundle.write_text("x", encoding="utf-8")
    s = CmsSettings(
        cms_api_base_url="https://localhost:64005",
        cms_api_key=SecretStr("k"),
        cms_api_verify_ssl=False,
        cms_api_ca_bundle=bundle,
    )
    env = s.subprocess_env()
    assert env["CMS_API_VERIFY_SSL"] == "false"
    assert env["CMS_API_CA_BUNDLE"] == str(bundle)
    assert env["CMS_API_BASE_URL"] == "https://localhost:64005"
    assert env["CMS_API_KEY"] == "k"


def test_client_uses_verify_false(monkeypatch: pytest.MonkeyPatch) -> None:
    cms_client_mod._ssl_warning_emitted = False
    captured: dict[str, object] = {}

    class FakeClient:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

        def close(self) -> None:
            return None

    monkeypatch.setattr(httpx, "Client", FakeClient)
    settings = CmsSettings(
        cms_api_base_url="https://localhost:64005",
        cms_api_key=SecretStr("k"),
        cms_api_verify_ssl=False,
    )
    client = CmsChatbotClient(settings)
    assert captured["verify"] is False
    assert client._verify is False
    client.close()


def test_client_uses_ca_bundle(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bundle = tmp_path / "ca.pem"
    bundle.write_text("pem", encoding="utf-8")
    captured: dict[str, object] = {}

    class FakeClient:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

        def close(self) -> None:
            return None

    monkeypatch.setattr(httpx, "Client", FakeClient)
    settings = CmsSettings(
        cms_api_base_url="https://be.example",
        cms_api_key=SecretStr("k"),
        cms_api_verify_ssl=True,
        cms_api_ca_bundle=bundle,
    )
    client = CmsChatbotClient(settings)
    assert captured["verify"] == str(bundle)
    client.close()


def test_insecure_ssl_warns_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    cms_client_mod._ssl_warning_emitted = False

    class FakeClient:
        def __init__(self, **kwargs: object) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(httpx, "Client", FakeClient)
    settings = CmsSettings(cms_api_verify_ssl=False, cms_api_key=SecretStr("k"))
    with caplog.at_level("WARNING", logger="cuong_agent.cms"):
        CmsChatbotClient(settings).close()
        CmsChatbotClient(settings).close()
    warnings = [r for r in caplog.records if "VERIFY_SSL=false" in r.getMessage()]
    assert len(warnings) == 1
