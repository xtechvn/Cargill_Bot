#!/usr/bin/env python3
"""Windows-friendly equivalent of `make check` — chạy: python scripts/check.py"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> int:
    py = [sys.executable, "-m"]
    # Prefer uv run when available
    try:
        subprocess.run(["uv", "--version"], check=True, capture_output=True)
        prefix = ["uv", "run"]
    except (FileNotFoundError, subprocess.CalledProcessError):
        prefix = py

    run([*prefix, "ruff", "format", "src", "sample_mcp", "tests", "evals", "scripts"])
    run([*prefix, "ruff", "check", "--fix", "src", "sample_mcp", "tests", "evals"])
    run([*prefix, "ruff", "check", "src", "sample_mcp", "tests", "evals"])
    run([*prefix, "mypy", "src/cuong_agent", "sample_mcp"])
    run([*prefix, "lint-imports"])
    run([*prefix, "vulture", "src", "sample_mcp"])
    run([*prefix, "python", "-m", "cuong_agent.tools_catalog", "-o", "docs/tools.md"])
    run([*prefix, "python", "-m", "cuong_agent.tools_catalog", "--check"])
    run([*prefix, "pytest", "-q", "--tb=short"])
    print("OK: check passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
