"""ASSET_VERSION một nguồn — app.py, file, index.html khớp."""

from __future__ import annotations

import re
from pathlib import Path

from cuong_agent.api.app import ASSET_VERSION as APP_VER
from cuong_agent.frontend_version import ASSET_VERSION, VERSION_FILE, read_version_file

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "frontend" / "index.html"


def test_asset_version_single_source() -> None:
    file_ver = read_version_file()
    html = HTML.read_text(encoding="utf-8")
    versions = set(re.findall(r"\?v=([A-Za-z0-9._-]+)", html))
    assert APP_VER == ASSET_VERSION == file_ver
    assert versions == {ASSET_VERSION}, versions
    assert VERSION_FILE.read_text(encoding="utf-8").strip() == ASSET_VERSION
