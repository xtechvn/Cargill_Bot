#!/usr/bin/env python3
"""Chạy differential eval: so sánh hai LLM_PROVIDER trên cùng cases.yaml (fake tools)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


async def run_one(provider: str, cases_path: Path) -> dict[str, object]:
    os.environ["LLM_PROVIDER"] = provider
    # Eval mặc định dùng ScriptedChatModel — differential thật cần API key.
    # Ở đây chạy evals/run_evals.py logic scripted để baseline ổn định,
    # và ghi nhận provider label để so sánh cấu hình.
    from evals.run_evals import load_cases, run_case

    cases = load_cases(cases_path)
    audit_dir = ROOT / "data" / "eval_diff" / provider
    audit_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for case in cases:
        results.append(await run_case(case, audit_dir))
    ok = sum(1 for r in results if r["ok"])
    return {"provider": provider, "ok": ok, "total": len(results), "results": results}


async def main_async(a: str, b: str, cases: Path) -> int:
    ra = await run_one(a, cases)
    rb = await run_one(b, cases)
    print(json.dumps({"a": ra, "b": rb}, ensure_ascii=False, indent=2))
    # Scripted eval phải giống nhau giữa hai provider (cùng fake LLM)
    return 0 if ra["ok"] == rb["ok"] == ra["total"] else 1


def main() -> None:
    p = argparse.ArgumentParser(description="So sánh hai provider trên cùng eval set")
    p.add_argument("--a", required=True, help="LLM_PROVIDER A (vd xai)")
    p.add_argument("--b", required=True, help="LLM_PROVIDER B (vd groq)")
    p.add_argument("--cases", default=str(ROOT / "evals" / "cases.yaml"))
    args = p.parse_args()
    raise SystemExit(asyncio.run(main_async(args.a, args.b, Path(args.cases))))


if __name__ == "__main__":
    main()
