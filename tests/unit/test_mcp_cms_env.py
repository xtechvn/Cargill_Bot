"""MCP stdio env forwards CMS SSL settings."""

from __future__ import annotations

import os

from pydantic import SecretStr

from cuong_agent.cms.client import CmsSettings
from cuong_agent.mcp.client import _stdio_env


def test_stdio_env_injects_cms_ssl() -> None:
    # Ensure settings come from explicit CmsSettings via env
    os.environ["CMS_API_BASE_URL"] = "https://localhost:64005"
    os.environ["CMS_API_VERIFY_SSL"] = "false"
    os.environ["CMS_API_KEY"] = "dev-key"
    try:
        env = _stdio_env({"EXTRA": "1"}, inject_cms=True)
        assert env["CMS_API_VERIFY_SSL"] == "false"
        assert env["CMS_API_BASE_URL"] == "https://localhost:64005"
        assert env["CMS_API_KEY"] == "dev-key"
        assert env["EXTRA"] == "1"
        # parent PATH preserved
        assert "PATH" in env
    finally:
        for k in ("CMS_API_BASE_URL", "CMS_API_VERIFY_SSL", "CMS_API_KEY"):
            os.environ.pop(k, None)


def test_subprocess_env_helper_roundtrip() -> None:
    s = CmsSettings(cms_api_verify_ssl=True, cms_api_key=SecretStr("k"))
    assert s.subprocess_env()["CMS_API_VERIFY_SSL"] == "true"
