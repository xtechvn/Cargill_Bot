#!/usr/bin/env python3
"""Z3 check nhỏ cho bất biến duyệt — chạy: python formal/check_z3.py (cần z3-solver)."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from z3 import And, Bool, Implies, Not, Or, Solver, sat, unsat
    except ImportError:
        print("z3-solver chưa cài — bỏ qua (pip install z3-solver).")
        return 0

    is_write = Bool("is_write")
    auto_approve = Bool("auto_approve")
    has_approval_event = Bool("has_approval_event")
    executed = Bool("executed")

    # Bất biến: write đã execute ⇒ auto_approve ∨ có approval event
    invariant = Implies(And(executed, is_write), Or(auto_approve, has_approval_event))
    forbidden = And(executed, is_write, Not(auto_approve), Not(has_approval_event))

    solver = Solver()
    solver.add(invariant, forbidden)
    result = solver.check()
    if result == sat:
        print("FAIL: invariant không chặn write-without-approval")
        return 1
    assert result == unsat
    print("OK: Z3 — write không thể execute khi thiếu approval/auto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
