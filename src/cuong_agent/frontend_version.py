"""Một nguồn ASSET_VERSION cho API + index.html."""

from __future__ import annotations

from pathlib import Path

# Bump khi CSS/JS đổi — index.html ?v= phải khớp (test + rewrite lúc serve).
ASSET_VERSION = "20261215d"

_REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = _REPO_ROOT / "frontend"
VERSION_FILE = FRONTEND_DIR / "ASSET_VERSION"


def read_version_file() -> str:
    if VERSION_FILE.exists():
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    return ASSET_VERSION
