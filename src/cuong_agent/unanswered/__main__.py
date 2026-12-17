"""CLI: python -m cuong_agent.unanswered --from ISO --to ISO [--db PATH]"""

from __future__ import annotations

import argparse
from pathlib import Path

from cuong_agent.unanswered.report import render_markdown_report
from cuong_agent.unanswered.store import UnansweredStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Báo cáo câu hỏi chưa trả lời (markdown VI)")
    parser.add_argument("--from", dest="from_iso", required=True, help="ISO datetime bắt đầu")
    parser.add_argument("--to", dest="to_iso", required=True, help="ISO datetime kết thúc")
    parser.add_argument(
        "--db",
        dest="db_path",
        default="data/unanswered.sqlite",
        help="Đường dẫn SQLite unanswered",
    )
    parser.add_argument("-o", "--output", dest="output", default=None, help="Ghi file markdown")
    args = parser.parse_args()

    store = UnansweredStore(Path(args.db_path))
    rows = store.list_between(args.from_iso, args.to_iso)
    md = render_markdown_report(rows, from_iso=args.from_iso, to_iso=args.to_iso)
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(md)


if __name__ == "__main__":
    main()
