"""
MCP server: bọc CMS Cargill Bình Dương `/api/chatbot`.

Đăng ký tool theo CHAT_MODE + ENABLE_WRITE_TOOLS (mặc định false).
Write tools vẫn có trong code (HITL) nhưng không đăng ký khi tắt.

Chạy: cuong-cms-mcp  hoặc  python -m sample_mcp.cms_server
Env: CMS_API_*, CHAT_MODE=driver|staff, ENABLE_WRITE_TOOLS=true|false
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import date as date_type
from datetime import datetime
from typing import Any

from mcp.server.fastmcp import FastMCP

from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.errors import CmsApiError
from cuong_agent.cms.models import (
    ListVehiclesParams,
    RegisterVehicleRequest,
    UpdateNotesRequest,
    UpdateStatusRequest,
)
from cuong_agent.modes import ChatMode, tools_for_mode

mcp = FastMCP("cargill-bd-cms-chatbot")
_client: CmsChatbotClient | None = None


def get_client() -> CmsChatbotClient:
    global _client
    if _client is None:
        _client = CmsChatbotClient(CmsSettings())
    return _client


def _ok(data: Any) -> str:
    return json.dumps({"success": True, "data": data}, ensure_ascii=False, default=str)


def _err(exc: CmsApiError) -> str:
    # message / messageVi = tiếng Việt cho người dùng (không code/HTTP).
    # code chỉ nằm ở field structured để agent xử lý.
    user_msg = exc.to_user_message()
    data = exc.data
    if isinstance(data, dict):
        data = dict(data)
        data.setdefault("messageVi", user_msg)
    elif data is None:
        data = {"messageVi": user_msg}
    return json.dumps(
        {
            "success": False,
            "code": exc.code,
            "message": user_msg,
            "messageVi": user_msg,
            "data": data,
            "llmHint": exc.to_llm_message(),
        },
        ensure_ascii=False,
        default=str,
    )


def _run(fn: Callable[[], Any]) -> str:
    try:
        return _ok(fn())
    except CmsApiError as exc:
        return _err(exc)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _chat_mode() -> ChatMode:
    raw = (os.environ.get("CHAT_MODE") or "staff").strip().lower()
    return ChatMode.DRIVER if raw == "driver" else ChatMode.STAFF


# ----- DRIVER -----
def get_my_vehicle(plate: str | None = None, phoneLast4: str | None = None) -> str:
    """Xe của tài xế: biển số và/hoặc 4 số cuối SĐT (ít nhất một). Không lộ SĐT đầy đủ."""
    return _run(lambda: get_client().get_my_vehicle(plate, phoneLast4))


def driver_vehicle_status(plate: str | None = None, phoneLast4: str | None = None) -> str:
    """
    Resolve biển/SĐT rồi enrich chuyến khớp phone last-4 (deterministic).
    Driver demo: my-vehicle 404 theo biển → fallback staff by-plate (newest / khớp SĐT).
    """
    from cuong_agent.cms.driver_identity import normalize_phone_last4, normalize_plate
    from cuong_agent.cms.vehicle_answer import compose_driver_vehicle_status

    def _call() -> Any:
        client = get_client()
        last4 = normalize_phone_last4(phoneLast4)
        plate_n = normalize_plate(plate) if plate else ""
        my: Any = None
        my_err: CmsApiError | None = None
        try:
            my = client.get_my_vehicle(plate, phoneLast4)
        except CmsApiError as exc:
            my_err = exc
            if exc.code != "NOT_FOUND":
                raise
            my = {
                "success": False,
                "code": exc.code,
                "message": exc.to_user_message(),
                "messageVi": exc.to_user_message(),
                "data": exc.data,
            }

        if isinstance(my, dict) and my.get("vehicleNumber"):
            plate_n = plate_n or normalize_plate(str(my.get("vehicleNumber") or ""))

        by_plate: Any = {"items": []}
        if plate_n:
            try:
                by_plate = client.get_vehicle_by_plate(plate_n, page=1, page_size=20)
            except CmsApiError:
                by_plate = {"items": []}

        phone_only: Any = None
        if my_err is not None and plate_n and last4 and (plate or "").strip():
            try:
                phone_only = client.get_my_vehicle(None, last4)
            except CmsApiError as phone_exc:
                phone_only = {
                    "success": False,
                    "code": phone_exc.code,
                    "message": phone_exc.to_user_message(),
                    "data": phone_exc.data,
                }

        return compose_driver_vehicle_status(
            plate=plate_n or plate,
            phone_last4=last4,
            my_vehicle_result=my,
            by_plate_result=by_plate,
            my_vehicle_phone_only=phone_only,
        )

    try:
        result = _call()
        if isinstance(result, dict) and result.get("success") is False:
            return json.dumps(result, ensure_ascii=False, default=str)
        return _ok(result)
    except CmsApiError as exc:
        return _err(exc)


def get_queue_position(plate: str | None = None, phoneLast4: str | None = None) -> str:
    """Vị trí hàng đợi của xe tài xế (biển và/hoặc 4 số cuối SĐT)."""
    return _run(lambda: get_client().get_queue_position(plate, phoneLast4))


def get_call_status(plate: str | None = None, phoneLast4: str | None = None) -> str:
    """Trạng thái gọi cân / gọi máng (biển và/hoặc 4 số cuối SĐT)."""
    return _run(lambda: get_client().get_call_status(plate, phoneLast4))


def get_driver_inspection(plate: str | None = None, phoneLast4: str | None = None) -> str:
    """Đăng kiểm xe tài xế (biển và/hoặc 4 số cuối SĐT)."""
    return _run(lambda: get_client().get_driver_inspection(plate, phoneLast4))


def get_registration_rules() -> str:
    """Quy tắc đăng ký công khai: khóa biển, rate-limit, giờ reset đợt."""
    return _run(lambda: get_client().get_registration_rules())


# ----- STAFF READ -----
def list_vehicles(
    plate: str | None = None,
    phone: str | None = None,
    stage: str | None = None,
    loadType: int | None = None,
    vehicleStatus: int | None = None,
    date: str | None = None,
    fromDate: str | None = None,
    toDate: str | None = None,
    page: int = 1,
    pageSize: int = 100,
) -> str:
    """Liệt kê / tìm xe trên các board CMS (stage, biển số, SĐT, ngày YYYY-MM-DD)."""

    def _call() -> Any:
        # Khi lọc theo ngày: mặc định pageSize lớn hơn để đếm đủ lượt
        size = pageSize
        if (date or fromDate or toDate) and pageSize < 100:
            size = 100
        params = ListVehiclesParams(
            plate=plate,
            phone=phone,
            stage=stage,
            loadType=loadType,
            vehicleStatus=vehicleStatus,
            date=date_type.fromisoformat(date) if date else None,
            fromDate=date_type.fromisoformat(fromDate) if fromDate else None,
            toDate=date_type.fromisoformat(toDate) if toDate else None,
            page=page,
            pageSize=size,
        )
        return get_client().list_vehicles(params)

    return _run(_call)


def get_vehicle(vehicle_id: int) -> str:
    """Chi tiết một xe theo id CMS (cân, OBD, duyệt cân, ghi chú)."""
    return _run(lambda: get_client().get_vehicle(vehicle_id))


def get_vehicle_by_plate(plate: str, page: int = 1, pageSize: int = 20) -> str:
    """Tra cứu xe theo biển số (ưu tiên board hôm nay)."""
    return _run(lambda: get_client().get_vehicle_by_plate(plate, page=page, page_size=pageSize))


def list_vehicles_by_stage(
    stage: str,
    plate: str | None = None,
    page: int = 1,
    pageSize: int = 20,
) -> str:
    """Liệt kê xe theo bước luồng: registered|factory|processing|call_scale|weighed_in|trough|weighed_out."""
    return _run(
        lambda: get_client().list_vehicles_by_stage(
            stage, plate=plate, page=page, page_size=pageSize
        )
    )


def get_trough_weights(vehicle_id: int) -> str:
    """Lịch sử cân máng theo vehicle id (trọng lượng máng, kg)."""
    return _run(lambda: get_client().get_trough_weights(vehicle_id))


def get_vehicle_weights(vehicle_id: int) -> str:
    """
    Trọng lượng chi tiết theo vehicle id: WeighInKg, WeighOutKg, NetWeightKg,
    ObdTotalKg, tare, deliveries, troughs. Net ≠ cân ra - cân vào.
    Endpoint mới - nếu CMS chưa có (404) fallback detail hoặc báo WEIGHTS_UNAVAILABLE.
    """

    def _call() -> Any:
        from cuong_agent.cms.weights import resolve_net_weight_kg, weight_context_block

        try:
            return get_client().get_vehicle_weights(vehicle_id)
        except CmsApiError as exc:
            if exc.status_code not in {404, 405} and exc.code not in {
                "NOT_FOUND",
                "ENDPOINT_MISSING",
            }:
                raise
            try:
                detail = get_client().get_vehicle(vehicle_id)
            except CmsApiError as detail_exc:
                raise CmsApiError(
                    "CMS chưa có GET /vehicles/{id}/weights và không lấy được chi tiết xe. "
                    "Không suy net từ cân vào/ra.",
                    code="WEIGHTS_UNAVAILABLE",
                    status_code=404,
                    data={"vehicleId": vehicle_id},
                ) from detail_exc
            if not isinstance(detail, dict):
                raise CmsApiError(
                    "WEIGHTS_UNAVAILABLE",
                    code="WEIGHTS_UNAVAILABLE",
                    status_code=404,
                ) from exc
            enriched = weight_context_block(detail)
            enriched["source"] = "fallback_vehicle_detail"
            enriched["weightsEndpointMissing"] = True
            if resolve_net_weight_kg(detail) is None:
                raise CmsApiError(
                    "CMS chưa có /vehicles/{id}/weights và detail không có NetWeightKg. "
                    "Không suy net từ cân vào/ra.",
                    code="WEIGHTS_UNAVAILABLE",
                    status_code=404,
                    data=enriched,
                ) from exc
            return enriched

    return _run(_call)


def get_stats_summary(date: str | None = None) -> str:
    """Tổng hợp ngày: tổng xe, hoàn tất, chưa xong, countsByStage. date=YYYY-MM-DD."""
    from cuong_agent.cms.stats import enrich_stats_summary

    def _call() -> Any:
        raw = get_client().get_stats_summary(date)
        if isinstance(raw, dict):
            return enrich_stats_summary(raw)
        return raw

    return _run(_call)


def get_counts_by_stage() -> str:
    """Đếm số xe theo từng board/stage hiện tại."""
    return _run(lambda: get_client().get_counts_by_stage())


def count_registrations(
    date: str,
    from_time: str | None = None,
    to_time: str | None = None,
) -> str:
    """
    Đếm lượt đăng ký deterministic theo ngày lịch (registerDateOnline).
    date=YYYY-MM-DD; from_time/to_time tùy chọn (HH:MM hoặc Nh).
    Trả về trips, unique_plates, missing_time, rows, summaryMarkdown - không tự đếm.
    """
    from datetime import timedelta

    from cuong_agent.cms.counts import build_registration_count, extract_items

    def _call() -> Any:
        day = date_type.fromisoformat(date[:10])
        # CMS ?date=X cắt ở TIME_RESET → thiếu đăng ký tối; lấy [day, day+1] + board live
        wide = get_client().list_vehicles(
            ListVehiclesParams(
                fromDate=day,
                toDate=day + timedelta(days=1),
                page=1,
                pageSize=100,
            )
        )
        live = get_client().list_vehicles(ListVehiclesParams(page=1, pageSize=100))
        by_id: dict[int, dict[str, Any]] = {}
        for payload in (wide, live):
            items, _ = extract_items(payload)
            for it in items:
                vid = it.get("id")
                if vid is not None:
                    by_id[int(vid)] = it
        items = list(by_id.values())
        rules_reset = "17:55"
        try:
            rules = get_client().get_registration_rules()
            if isinstance(rules, dict) and rules.get("timeReset"):
                rules_reset = str(rules["timeReset"])
        except CmsApiError:
            pass
        truncated = False
        # Heuristic truncation if either page full
        for payload in (wide, live):
            items_p, total = extract_items(payload)
            if total is not None and total > len(items_p):
                truncated = True
        result = build_registration_count(
            items,
            day=day,
            from_time=from_time,
            to_time=to_time,
            time_reset=rules_reset,
            truncated=truncated,
            total_fetched=len(items),
        )
        return result.to_dict()

    return _run(_call)


def list_lookup_types() -> str:
    """Danh sách loại AllCode lookup được phép."""
    return _run(lambda: get_client().list_lookup_types())


def get_lookup(lookup_type: str) -> str:
    """Nhãn trạng thái theo type (VD VEHICLE_STATUS, LOAD_TYPE)."""
    return _run(lambda: get_client().get_lookup(lookup_type))


def get_troughs_board() -> str:
    """Board máng hiện tại (xe theo máng 1-9)."""
    return _run(lambda: get_client().get_troughs_board())


def get_weighing_exceptions(date: str | None = None) -> str:
    """Xe có ngoại lệ / cần duyệt cân trong ngày (date=YYYY-MM-DD)."""
    return _run(lambda: get_client().get_weighing_exceptions(date))


def get_inspections_expiring(days: int = 7) -> str:
    """Đăng kiểm sắp hết hạn trong N ngày (mặc định 7)."""
    return _run(lambda: get_client().get_inspections_expiring(days))


def get_obd_daily(date: str | None = None) -> str:
    """Danh sách OBD / kế hoạch giao hàng theo ngày (date=YYYY-MM-DD)."""
    return _run(lambda: get_client().get_obd_daily(date))


def get_vehicle_audio(
    plate: str | None = None,
    date: str | None = None,
    vehicle_id: int | None = None,
) -> str:
    """
    Link audio gọi cân / gọi máng theo biển hoặc vehicle id.
    Luôn checkReachable=true. Trả plate, trips, history, latest + messageVi.
    """
    from cuong_agent.cms.audio import normalize_audio_response, render_audio_markdown

    def _call() -> Any:
        data = get_client().get_vehicle_audio(
            plate=plate,
            date_value=date,
            vehicle_id=vehicle_id,
            check_reachable=True,
        )
        if not isinstance(data, dict):
            return {"plate": plate, "trips": [], "history": [], "latest": {}}
        norm = normalize_audio_response(data)
        norm["summaryMarkdown"] = render_audio_markdown(norm)
        norm["_instruction"] = (
            "Dùng summaryMarkdown để trả lời. Không bịa URL audio. Không in tên field API."
        )
        return norm

    return _run(_call)


# ----- WRITE (chỉ đăng ký khi ENABLE_WRITE_TOOLS=true) -----
def register_vehicle(
    plateNumber: str,
    queueNumber: int,
    registrationTime: str | None = None,
    phoneNumber: str | None = None,
    customerName: str | None = None,
    driverName: str | None = None,
    vehicleLoad: str | None = None,
    camp: str | None = None,
) -> str:
    """Đăng ký xe mới vào CMS (ghi - cần duyệt). queueNumber = STT đăng ký (>0)."""

    def _call() -> Any:
        reg_time = datetime.fromisoformat(registrationTime) if registrationTime else None
        body = RegisterVehicleRequest(
            plateNumber=plateNumber,
            queueNumber=queueNumber,
            registrationTime=reg_time,
            phoneNumber=phoneNumber,
            customerName=customerName,
            driverName=driverName,
            vehicleLoad=vehicleLoad,
            camp=camp,
        )
        return get_client().register_vehicle(body)

    return _run(_call)


def update_vehicle_status(
    vehicle_id: int,
    type: int,
    status: int,
    weight: float = 0,
    note: str | None = None,
) -> str:
    """
    Cập nhật trạng thái xe theo trạm (ghi - cần duyệt).
    type: 1 B1 bảo vệ, 2 B2 phân loại, 8 B2 HTTC, 3 B3 gọi cân, 9 B4 cân vào, 7 B6 cân ra.
    Không hỗ trợ type 4/6 (máng) - dùng UI CMS.
    """

    def _call() -> Any:
        body = UpdateStatusRequest(type=type, status=status, weight=weight, note=note)
        return get_client().update_vehicle_status(vehicle_id, body)

    return _run(_call)


def update_vehicle_notes(
    vehicle_id: int,
    protectNotes: str | None = None,
    csNotes: str | None = None,
    csInternalNotes: str | None = None,
    note: str | None = None,
) -> str:
    """Cập nhật ghi chú xe (ghi - cần duyệt). Chỉ field gửi lên mới ghi đè."""

    def _call() -> Any:
        body = UpdateNotesRequest(
            protectNotes=protectNotes,
            csNotes=csNotes,
            csInternalNotes=csInternalNotes,
            note=note,
        )
        return get_client().update_vehicle_notes(vehicle_id, body)

    return _run(_call)


_TOOL_IMPLS: dict[str, Callable[..., str]] = {
    "get_my_vehicle": get_my_vehicle,
    "driver_vehicle_status": driver_vehicle_status,
    "get_queue_position": get_queue_position,
    "get_call_status": get_call_status,
    "get_driver_inspection": get_driver_inspection,
    "get_registration_rules": get_registration_rules,
    "list_vehicles": list_vehicles,
    "count_registrations": count_registrations,
    "get_vehicle": get_vehicle,
    "get_vehicle_by_plate": get_vehicle_by_plate,
    "list_vehicles_by_stage": list_vehicles_by_stage,
    "get_trough_weights": get_trough_weights,
    "get_vehicle_weights": get_vehicle_weights,
    "get_vehicle_audio": get_vehicle_audio,
    "get_stats_summary": get_stats_summary,
    "get_counts_by_stage": get_counts_by_stage,
    "list_lookup_types": list_lookup_types,
    "get_lookup": get_lookup,
    "get_troughs_board": get_troughs_board,
    "get_weighing_exceptions": get_weighing_exceptions,
    "get_inspections_expiring": get_inspections_expiring,
    "get_obd_daily": get_obd_daily,
    "register_vehicle": register_vehicle,
    "update_vehicle_status": update_vehicle_status,
    "update_vehicle_notes": update_vehicle_notes,
}


def register_tools_for_env(
    mode: ChatMode | None = None,
    *,
    enable_write_tools: bool | None = None,
) -> list[str]:
    """Đăng ký tool với FastMCP theo mode; trả về danh sách tên đã đăng ký."""
    chat_mode = mode or _chat_mode()
    writes = (
        _env_bool("ENABLE_WRITE_TOOLS", False) if enable_write_tools is None else enable_write_tools
    )
    allowed = tools_for_mode(chat_mode, enable_write_tools=writes)
    registered: list[str] = []
    for name in sorted(allowed):
        fn = _TOOL_IMPLS.get(name)
        if fn is None:
            continue
        mcp.tool(name=name)(fn)
        registered.append(name)
    return registered


# Đăng ký khi import (MCP stdio / production)
REGISTERED_TOOL_NAMES = register_tools_for_env()


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
