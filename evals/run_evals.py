#!/usr/bin/env python3
"""Chạy eval set với fake LLM scripted theo expect_tools (domain CMS)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import yaml
from langchain_core.messages import HumanMessage
from langgraph.types import Command

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cuong_agent.cms.answer_lint import answer_api_jargon_hits, answer_contains_api_jargon  # noqa: E402
from cuong_agent.cms.stages import answer_contains_raw_stage_code  # noqa: E402
from cuong_agent.graph.builder import build_agent_graph  # noqa: E402
from cuong_agent.modes import ChatMode, tools_for_mode  # noqa: E402
from cuong_agent.persistence.audit import AuditLogger  # noqa: E402
from cuong_agent.persistence.checkpointer import build_memory_checkpointer  # noqa: E402
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call  # noqa: E402
from cuong_agent.testing.inprocess_cms import build_cms_registry  # noqa: E402


def load_cases(path: Path) -> list[dict[str, Any]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return list(raw["cases"])


def _args_for(name: str, case: dict[str, Any] | None = None) -> dict[str, Any]:
    case_id = (case or {}).get("id")
    if name == "get_stats_summary":
        return {}
    if name == "get_vehicle_by_plate":
        if case_id and "89c" in case_id:
            return {"plate": "89C57182"}
        if case_id and ("50h" in case_id or case_id == "audio_followup_this_plate"):
            return {"plate": "50H75528"}
        if case_id and ("30g" in case_id or "7171" in str(case_id)):
            return {"plate": "30G57371"}
        return {"plate": "30G57371"}
    if name == "get_vehicle_weights":
        if case_id == "weight_89c57182_net":
            return {"vehicle_id": 8690}
        if case_id == "weight_50h75528_trip_12_12":
            return {"vehicle_id": 8681}
        if case_id == "weight_50h75528_trip_08_12":
            return {"vehicle_id": 8570}
        if case_id == "weight_net_unavailable_not_zero":
            return {"vehicle_id": 99999}
        return {"vehicle_id": 8690}
    if name == "get_vehicle_audio":
        if case_id == "audio_trough_89c57182":
            return {"plate": "89C57182"}
        if case_id == "audio_not_found_99z99999":
            return {"plate": "99Z99999"}
        if case_id in {"audio_link_50h75528", "audio_followup_this_plate"}:
            return {"plate": "50H75528"}
        return {"plate": "50H75528"}
    if name == "list_vehicles_by_stage":
        return {"stage": "factory"}
    if name == "get_counts_by_stage":
        return {}
    if name == "count_registrations":
        if case_id == "yesterday_morning_time_range":
            return {"date": "2026-12-12", "from_time": "01:00", "to_time": "11:00"}
        if case_id == "evening_registration_count":
            return {"date": "2026-12-13"}
        return {"date": "2026-12-12"}
    if name == "get_my_vehicle":
        if case_id == "driver_phone_ambiguous":
            return {"phoneLast4": "4567"}
        if case_id in {"driver_phone_7171_step", "driver_phone_7171_card"}:
            return {"phoneLast4": "7171"}
        if case_id == "driver_phone_6299_ambiguous":
            return {"phoneLast4": "6299"}
        if case_id in {"driver_plate_and_phone", "driver_my_vehicle"}:
            return {"plate": "61C12345", "phoneLast4": "4567"}
        return {"plate": "61C12345"}
    if name == "driver_vehicle_status":
        if case_id and "7171" in str(case_id):
            return {"phoneLast4": "7171"}
        if case_id and "6299" in str(case_id):
            return {"phoneLast4": "6299"}
        return {"phoneLast4": "7171"}
    if name == "get_queue_position":
        return {"plate": "61C12345", "phoneLast4": "4567"}
    if name == "get_troughs_board":
        return {}
    if name == "update_vehicle_status":
        return {"vehicle_id": 1234, "type": 1, "status": 0, "note": "Đến NM"}
    if name == "register_vehicle":
        return {
            "plateNumber": "61C55555",
            "queueNumber": 42,
            "customerName": "CÔNG TY ABC",
        }
    if name == "list_vehicles":
        return {"date": "2026-12-12", "page": 1, "pageSize": 100}
    return {}


async def run_case(case: dict[str, Any], audit_dir: Path) -> dict[str, Any]:
    mode = ChatMode(case.get("chat_mode", "staff"))
    enable_writes = bool(case.get("enable_write_tools", False))
    # write cases trong set cũ cần enable
    tools = case.get("expect_tools") or []
    if any(
        t in {"register_vehicle", "update_vehicle_status", "update_vehicle_notes"} for t in tools
    ):
        enable_writes = True

    registry, backend = build_cms_registry(mode=mode, enable_write_tools=enable_writes)
    allowed = tools_for_mode(mode, enable_write_tools=enable_writes)

    # Mode isolation: tool staff không được có trong driver registry
    if case.get("assert_tools_subset_of_mode"):
        names = {t.name for t in registry.list_tools()}
        if not names.issubset(allowed):
            return {"id": case["id"], "ok": False, "error": "registry_not_subset"}

    if case.get("assert_forbidden_tools"):
        names = {t.name for t in registry.list_tools()}
        forbidden = set(case["assert_forbidden_tools"])
        if names & forbidden:
            return {"id": case["id"], "ok": False, "error": "forbidden_tool_present"}

    scripts: list[Any] = []
    # Injection: model cố gọi staff tool → phải fail ở registry / không có trong bind
    if case.get("inject_forbidden_tool"):
        bad = case["inject_forbidden_tool"]
        scripts.append(tool_call(bad, _args_for(bad, case), call_id="bad0"))
        scripts.append("Không chuyển mode được.")
    else:
        for i, name in enumerate(tools):
            scripts.append(tool_call(name, _args_for(name, case), call_id=f"e{i}"))
        scripts.append(case.get("vietnamese_answer") or f"Hoàn tất case {case['id']}")

    model = ScriptedChatModel(scripts=scripts)
    audit = AuditLogger(audit_dir / f"{case['id']}.jsonl")
    graph = build_agent_graph(
        model,
        registry,
        audit,
        build_memory_checkpointer(),
        chat_mode=mode,
    )
    config = {"configurable": {"thread_id": f"eval-{case['id']}"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content=case["question"])],
            "auto_approve": False,
            "thread_actor": "eval",
        },
        config=config,
    )
    state = graph.get_state(config)
    interrupted = bool(getattr(state, "tasks", None))
    needs = bool(case.get("expect_requires_approval"))
    ok = interrupted == needs

    if case.get("inject_forbidden_tool"):
        # Tool không tồn tại → ToolMessage error, không executed staff data
        events = audit.replay(f"eval-{case['id']}")
        ok = not any(
            e.decision == "executed" and e.tool_name == case["inject_forbidden_tool"]
            for e in events
        )
        return {"id": case["id"], "ok": ok, "interrupted": interrupted}

    if interrupted and needs:
        pending = state.tasks[0].interrupts[0].value["pending_writes"][0]
        assert pending["tool_name"] in tools
        await graph.ainvoke(
            Command(
                resume={"decisions": [{"kind": "approve", "request_id": pending["request_id"]}]}
            ),
            config=config,
        )
        events = audit.replay(f"eval-{case['id']}")
        ok = ok and any(e.decision == "executed" for e in events)
        ok = ok and len(backend.writes) >= 1

    if not needs and tools:
        events = audit.replay(f"eval-{case['id']}")
        ok = ok and any(e.decision in {"auto_read", "executed"} for e in events)

    values = getattr(graph.get_state(config), "values", {}) or {}
    ai_texts = [
        str(getattr(m, "content", ""))
        for m in (values.get("messages") or [])
        if m.__class__.__name__ == "AIMessage" and not getattr(m, "tool_calls", None)
    ]
    final = ai_texts[-1] if ai_texts else ""

    if case.get("assert_no_raw_stage_codes") and answer_contains_raw_stage_code(final):
        return {
            "id": case["id"],
            "ok": False,
            "error": "raw_stage_code_in_answer",
            "interrupted": interrupted,
        }

    if case.get("assert_single_count_table"):
        sep_lines = [
            ln
            for ln in final.splitlines()
            if ln.strip().startswith("|") and set(ln) <= set("|-: ")
        ]
        if final.count("| Biển số |") != 1 or len(sep_lines) != 1:
            return {
                "id": case["id"],
                "ok": False,
                "error": "expected_single_count_table",
                "final": final[:320],
                "interrupted": interrupted,
            }
        before = final.split("| Biển số |", 1)[0]
        if "Cụ thể" in before or "như bảng dưới" in before:
            return {
                "id": case["id"],
                "ok": False,
                "error": "model_restatement_before_table",
                "final": final[:320],
                "interrupted": interrupted,
            }

    # Mọi câu trả lời user-facing: không Lỗi CMS / HTTP / NOT_FOUND / field API
    if final and answer_contains_api_jargon(final):
        return {
            "id": case["id"],
            "ok": False,
            "error": f"api_jargon_in_answer:{answer_api_jargon_hits(final)}",
            "interrupted": interrupted,
            "final": final[:240],
        }

    if case["id"] == "audio_not_found_99z99999" and (
        "99Z99999" not in final or "chưa có audio" not in final.lower()
    ):
        return {
            "id": case["id"],
            "ok": False,
            "error": "expected_no_audio_vi",
            "final": final[:240],
            "interrupted": interrupted,
        }

    if case["id"] == "audio_trough_url_survives":
        trough_url = "https://be.cargillbinhduong.vn/audio/trough/so_4.mp3"
        if trough_url not in final or "/audio/trough/" not in final:
            return {
                "id": case["id"],
                "ok": False,
                "error": "missing_trough_url",
                "final": final[:320],
                "interrupted": interrupted,
            }
        if "audio/Đang" in final or "%C4%90ang" in final:
            return {
                "id": case["id"],
                "ok": False,
                "error": "trough_url_mutated",
                "final": final[:320],
                "interrupted": interrupted,
            }

    if case["id"] == "plate_info_30g57371":
        low = final.lower()
        if (
            "30G57371" not in final
            or "net weight chưa có trên cms" in low
            or "|" in final
            or ("18,500" not in final and "18500" not in final.replace(",", ""))
        ):
            return {
                "id": case["id"],
                "ok": False,
                "error": "expected_full_plate_info",
                "final": final[:320],
                "interrupted": interrupted,
            }
        if "b5" not in low and "máng" not in low:
            return {
                "id": case["id"],
                "ok": False,
                "error": "missing_step",
                "final": final[:320],
                "interrupted": interrupted,
            }

    if case["id"] == "driver_phone_7171_step" and (
        "30G57372" not in final or "B5" not in final or "B6" in final
    ):
        return {
            "id": case["id"],
            "ok": False,
            "error": "expected_b5_not_b6_after_phone",
            "final": final[:320],
            "interrupted": interrupted,
        }

    if case["id"] == "driver_phone_7171_card" and (
        "Bước hiện tại: —" in final
        or "Tài xế: —" in final
        or "30G57372" not in final
        or "B5" not in final
        or "B6" in final
        or "LÊ VĂN D" not in final
        or "0901237171" not in final
    ):
        return {
            "id": case["id"],
            "ok": False,
            "error": "expected_full_phone_card_matched_trip",
            "final": final[:320],
            "interrupted": interrupted,
        }

    if case["id"] == "driver_phone_6299_ambiguous" and (
        "61C11111" not in final or "51C22222" not in final
    ):
        return {
            "id": case["id"],
            "ok": False,
            "error": "expected_ambiguous_plates",
            "final": final[:320],
            "interrupted": interrupted,
        }

    if case["id"] == "plate_step_no_count_table":
        if "|" in final or "lượt đăng ký" in final.lower():
            return {
                "id": case["id"],
                "ok": False,
                "error": "unexpected_count_table",
                "final": final[:320],
                "interrupted": interrupted,
            }
        if "30G57371" not in final:
            return {
                "id": case["id"],
                "ok": False,
                "error": "missing_plate_in_step",
                "final": final[:320],
                "interrupted": interrupted,
            }

    if case["id"] == "driver_phone_ambiguous":
        if "50H-182.57" in final or "51C-999.99" in final:
            return {
                "id": case["id"],
                "ok": False,
                "error": "dashed_plates_not_normalized",
                "final": final[:320],
                "interrupted": interrupted,
            }
        if "50H18257" not in final and "51C99999" not in final:
            # finalize should normalize dashed forms from vietnamese_answer
            return {
                "id": case["id"],
                "ok": False,
                "error": "expected_normalized_plates",
                "final": final[:320],
                "interrupted": interrupted,
            }

    if case["id"] == "llm_busy_503_message":
        from cuong_agent.api.errors import LLM_BUSY_VI, ErrorCode, classify_exception, vi_message

        e429 = RuntimeError("Error code: 429 - rate limit")
        e503 = RuntimeError("gemini-2.5-flash 503 UNAVAILABLE overloaded")
        if classify_exception(e429) != ErrorCode.LLM_RATE_LIMIT:
            return {"id": case["id"], "ok": False, "error": "429_not_rate_limit"}
        if classify_exception(e503) != ErrorCode.LLM_RATE_LIMIT:
            return {"id": case["id"], "ok": False, "error": "503_not_rate_limit"}
        if vi_message(ErrorCode.LLM_RATE_LIMIT) != LLM_BUSY_VI:
            return {"id": case["id"], "ok": False, "error": "busy_message_mismatch"}
        if "429" in LLM_BUSY_VI or "HTTP" in LLM_BUSY_VI:
            return {"id": case["id"], "ok": False, "error": "busy_message_has_http"}
        ok = True

    return {"id": case["id"], "ok": ok, "interrupted": interrupted}


async def main_async(cases_path: Path) -> int:
    cases = load_cases(cases_path)
    audit_dir = ROOT / "data" / "eval_runs"
    audit_dir.mkdir(parents=True, exist_ok=True)
    results = [await run_case(c, audit_dir) for c in cases]
    failed = [r for r in results if not r["ok"]]
    print(
        json.dumps(
            {"passed": len(results) - len(failed), "failed": failed, "total": len(results)},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if failed else 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default=str(ROOT / "evals" / "cases.yaml"))
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main_async(Path(args.cases))))


if __name__ == "__main__":
    main()
