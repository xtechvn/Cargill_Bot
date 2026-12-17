"""In-process CMS tools cho test graph (fake client, không mạng)."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import StructuredTool

from cuong_agent.config import ToolAccessLevel
from cuong_agent.mcp.registry import ToolRegistry
from cuong_agent.modes import (
    DRIVER_TOOLS,
    STAFF_READ_TOOLS,
    WRITE_TOOLS,
    ChatMode,
    tools_for_mode,
)


class FakeCmsBackend:
    """Backend giả khớp contract chatbot (driver + staff read + optional write)."""

    def __init__(self) -> None:
        self.writes: list[tuple[str, dict[str, Any]]] = []
        self.allow_writes = True
        self.known_plate = "61C12345"
        self.known_phone_last4 = "4567"
        # Single-match phone 7171 → 30G57372 (my-vehicle có B5; by-plate có 2 chuyến lệch SĐT)
        self.single_phone_last4 = "7171"
        self.single_phone_plate = "30G57372"
        # phone-only ambiguous: same last4, different plates
        # CMS đôi khi trả biển có dấu '-' / '.' — chatbot phải normalize khi hiện
        self.ambiguous_phone_plates = ("50H-182.57", "51C-999.99")
        self.ambiguous_phone_last4_alt = "6299"
        self.ambiguous_phone_plates_alt = ("61C11111", "51C22222")

    def _norm_plate(self, plate: str | None) -> str:
        if not plate:
            return ""
        return "".join(c for c in plate.upper() if c.isalnum())

    def _resolve_driver(
        self, plate: str | None = None, phoneLast4: str | None = None
    ) -> dict[str, Any] | None:
        """
        plate và/hoặc phoneLast4.
        None = found OK; dict = error/ambiguous payload for tool JSON (khớp CMS envelope data).
        """
        from cuong_agent.cms.driver_identity import (
            AMBIGUOUS_VI,
            MISSING_IDENTITY_VI,
            NOT_FOUND_VI,
            ambiguous_payload,
            mask_plate,
            validate_driver_identity,
        )

        ok, err, p, last4 = validate_driver_identity(plate, phoneLast4)
        if not ok:
            return {
                "success": False,
                "code": "VALIDATION_ERROR",
                "message": err or MISSING_IDENTITY_VI,
                "data": None,
            }
        if p and last4:
            if p == self.known_plate and last4 == self.known_phone_last4:
                return None
            return {
                "success": False,
                "code": "NOT_FOUND",
                "message": NOT_FOUND_VI,
                "data": None,
            }
        if p:
            if p == self.known_plate:
                return None
            return {
                "success": False,
                "code": "NOT_FOUND",
                "message": NOT_FOUND_VI,
                "data": None,
            }
        # phone only — single match (sparse) vs ambiguous
        if last4 == self.single_phone_last4:
            return None  # found OK — get_my_vehicle trả payload mỏng
        if last4 == self.known_phone_last4:
            full = list(self.ambiguous_phone_plates)
            masked = [mask_plate(x) for x in full]
            return {
                "success": False,
                "code": "AMBIGUOUS",
                "message": AMBIGUOUS_VI,
                "data": ambiguous_payload(masked, plates=full),
            }
        if last4 == self.ambiguous_phone_last4_alt:
            full = list(self.ambiguous_phone_plates_alt)
            masked = [mask_plate(x) for x in full]
            return {
                "success": False,
                "code": "AMBIGUOUS",
                "message": AMBIGUOUS_VI,
                "data": ambiguous_payload(masked, plates=full),
            }
        return {
            "success": False,
            "code": "NOT_FOUND",
            "message": NOT_FOUND_VI,
            "data": None,
        }

    def _driver_vehicle_ok(self) -> dict[str, Any]:
        return {
            "found": True,
            "vehicleNumber": self.known_plate,
            "recordNumber": 15,
            "loadingOrder": 3,
            "flowStage": "factory",
            "flowStageLabel": "B1 - Đến nhà máy / bảo vệ",
            "driverName": "NGUYỄN VĂN A",
            "customerName": "CÔNG TY ABC",
            "registrationTime": "2026-12-13T08:30:00",
        }

    def _phone_resolve_sparse(self) -> dict[str, Any]:
        """CMS my-vehicle: có bước + giờ đăng ký; chi tiết chuyến lấy từ by-plate khớp SĐT."""
        return {
            "found": True,
            "vehicleNumber": self.single_phone_plate,
            "id": 8601,
            "registrationTime": "2026-12-09T08:21:20",
            "currentStageLabelVi": "B5 — Máng xuất hàng",
            "flowStageLabel": "B5 — Máng xuất hàng",
            "phoneNumber": "***7171",
        }

    def _not_found(self) -> str:
        return json.dumps(
            {"found": False, "message": "Không tìm thấy dữ liệu."},
            ensure_ascii=False,
        )

    # ----- driver -----
    def get_my_vehicle(self, plate: str | None = None, phoneLast4: str | None = None) -> str:
        err = self._resolve_driver(plate, phoneLast4)
        if err is not None:
            return json.dumps(err, ensure_ascii=False)
        from cuong_agent.cms.driver_identity import normalize_phone_last4

        last4 = normalize_phone_last4(phoneLast4)
        if last4 == self.single_phone_last4 and not (plate or "").strip():
            return json.dumps(self._phone_resolve_sparse(), ensure_ascii=False)
        return json.dumps(self._driver_vehicle_ok(), ensure_ascii=False)

    def driver_vehicle_status(
        self, plate: str | None = None, phoneLast4: str | None = None
    ) -> str:
        """Resolve phone/plate + enrich; my-vehicle 404 + có biển → by-plate fallback."""
        from cuong_agent.cms.driver_identity import normalize_phone_last4, normalize_plate
        from cuong_agent.cms.vehicle_answer import compose_driver_vehicle_status

        my_raw = self.get_my_vehicle(plate=plate, phoneLast4=phoneLast4)
        my_obj = json.loads(my_raw)
        last4 = normalize_phone_last4(phoneLast4)
        plate_n = normalize_plate(plate) if plate else ""
        if not plate_n and my_obj.get("success") is not False:
            plate_n = normalize_plate(str(my_obj.get("vehicleNumber") or ""))

        by_plate = self.get_vehicle_by_plate(plate_n) if plate_n else json.dumps({"items": []})
        phone_only = None
        if (
            my_obj.get("success") is False
            and plate_n
            and last4
            and (plate or "").strip()
        ):
            # Thử resolve chỉ theo phone (cùng biển? / lệch biển?)
            phone_only = self.get_my_vehicle(plate=None, phoneLast4=last4)

        result = compose_driver_vehicle_status(
            plate=plate_n or plate,
            phone_last4=last4,
            my_vehicle_result=my_raw,
            by_plate_result=by_plate,
            my_vehicle_phone_only=phone_only,
        )
        return json.dumps(result, ensure_ascii=False)

    def get_queue_position(self, plate: str | None = None, phoneLast4: str | None = None) -> str:
        err = self._resolve_driver(plate, phoneLast4)
        if err is not None:
            return json.dumps(err, ensure_ascii=False)
        return json.dumps(
            {
                "found": True,
                "position": 3,
                "loadingOrder": 3,
                "totalAhead": 2,
                "flowStage": "factory",
            },
            ensure_ascii=False,
        )

    def get_call_status(self, plate: str | None = None, phoneLast4: str | None = None) -> str:
        err = self._resolve_driver(plate, phoneLast4)
        if err is not None:
            return json.dumps(err, ensure_ascii=False)
        return json.dumps(
            {
                "found": True,
                "calledToScale": False,
                "calledToTrough": False,
                "troughType": None,
                "message": "Chưa được gọi cân/máng.",
            },
            ensure_ascii=False,
        )

    def get_driver_inspection(self, plate: str | None = None, phoneLast4: str | None = None) -> str:
        err = self._resolve_driver(plate, phoneLast4)
        if err is not None:
            return json.dumps(err, ensure_ascii=False)
        return json.dumps(
            {
                "found": True,
                "plateNumber": self.known_plate,
                "status": 2,
                "statusLabel": "Còn hạn",
                "expiryDate": "2027-06-01",
                "daysRemaining": 200,
            },
            ensure_ascii=False,
        )

    def get_registration_rules(self) -> str:
        return json.dumps(
            {
                "site": "BINH_DUONG",
                "plateLockMinutes": 15,
                "rateLimitPerMinute": 20,
                "timeReset": "17:55",
                "notes": "STT reset theo TIME_RESET - 5 phut.",
            },
            ensure_ascii=False,
        )

    def _registrations_for_date(self, day: str) -> list[dict[str, Any]]:
        """
        Ground truth live e2e:
        - 2026-12-12: 12 lượt / 10 xe (93H03456 + 61C12372 mỗi biển 2 lần), 11:45-14:54
        - 2026-12-13: 5 xe đăng ký tối 21:14-22:40
        """
        if day == "2026-12-12":
            schedule = [
                ("30G57371", "11:45:00", "registered"),
                ("51C11111", "11:50:00", "registered"),
                ("93H03456", "12:05:00", "registered"),
                ("61C12372", "12:20:00", "factory"),
                ("51C22222", "12:35:00", "factory"),
                ("51C33333", "12:50:00", "processing"),
                ("93H03456", "13:10:00", "registered"),
                ("51C44444", "13:30:00", "processing"),
                ("61C12372", "14:00:00", "call_scale"),
                ("51C55555", "14:15:00", "call_scale"),
                ("51C66666", "14:30:00", "trough"),
                ("51C77777", "14:54:00", "weighed_out"),
            ]
            id_base = 2000
        elif day == "2026-12-13":
            schedule = [
                ("51C90001", "21:14:00", "registered"),
                ("51C90002", "21:30:00", "registered"),
                ("51C90003", "21:55:00", "factory"),
                ("51C90004", "22:20:00", "factory"),
                ("51C90005", "22:40:00", "processing"),
            ]
            id_base = 3000
        else:
            # Ngày khác: trống (tránh bịa số)
            return []
        rows: list[dict[str, Any]] = []
        for i, (plate, hhmmss, stage) in enumerate(schedule, start=1):
            rows.append(
                {
                    "id": id_base + i,
                    "vehicleNumber": plate,
                    "flowStage": stage,
                    "flowStageLabel": "",
                    "registerDateOnline": f"{day}T{hhmmss}",
                }
            )
        return rows

    def _all_known_registrations(self) -> list[dict[str, Any]]:
        return self._registrations_for_date("2026-12-12") + self._registrations_for_date(
            "2026-12-13"
        )

    # ----- staff -----
    def list_vehicles(self, **kwargs: Any) -> str:
        """
        Mô phỏng CMS:
        - date=X → cửa sổ hybrid [X 00:00, X TIME_RESET] (thiếu đăng ký sau chốt).
        - fromDate/toDate → khoảng rộng (ToDate + TIME_RESET).
        - không lọc → board hiện tại (gồm đăng ký tối 13/12 sau TIME_RESET).
        """
        from datetime import date as date_cls
        from datetime import datetime as dt_cls
        from datetime import time as time_cls

        day = kwargs.get("date")
        from_date = kwargs.get("fromDate") or kwargs.get("from_date")
        to_date = kwargs.get("toDate") or kwargs.get("to_date")

        def _as_day(v: Any) -> date_cls | None:
            if v is None:
                return None
            if isinstance(v, date_cls) and not isinstance(v, dt_cls):
                return v
            if isinstance(v, dt_cls):
                return v.date()
            s = str(v).strip()
            if not s:
                return None
            return date_cls.fromisoformat(s[:10])

        d0 = _as_day(from_date)
        d1 = _as_day(to_date)
        d_single = _as_day(day)

        reset_h, reset_m = 17, 55
        all_rows = self._all_known_registrations()

        def _parse(iso: str) -> dt_cls:
            return dt_cls.fromisoformat(iso)

        if d0 is not None or d1 is not None or d_single is not None:
            start_day = d0 or d_single or d1
            end_day = d1 or d_single or d0
            assert start_day is not None and end_day is not None
            start_dt = dt_cls.combine(start_day, time_cls(0, 0))
            # CMS: ToDate rewritten to end_day + TIME_RESET
            end_dt = dt_cls.combine(end_day, time_cls(reset_h, reset_m))
            items = [
                r for r in all_rows if start_dt <= _parse(str(r["registerDateOnline"])) <= end_dt
            ]
            # date= only (no from/to): same hybrid upper bound - evening 13/12 excluded for date=13
            return json.dumps(
                {"items": items, "page": 1, "pageSize": 100, "totalCount": len(items)},
                ensure_ascii=False,
            )

        # Unfiltered live board: evening 13/12 after TIME_RESET
        items = self._registrations_for_date("2026-12-13")
        return json.dumps(
            {"items": items, "page": 1, "pageSize": 100, "totalCount": len(items)},
            ensure_ascii=False,
        )

    def count_registrations(
        self,
        date: str,
        from_time: str | None = None,
        to_time: str | None = None,
    ) -> str:
        """Đếm deterministic theo ngày lịch registerDateOnline."""
        from datetime import date as date_cls
        from datetime import timedelta

        from cuong_agent.cms.counts import build_registration_count

        day = date_cls.fromisoformat(str(date)[:10])
        # Fetch wide window like production tool: fromDate=day, toDate=day+1
        # + merge unfiltered board so post-TIME_RESET evening rows appear
        wide = json.loads(
            self.list_vehicles(
                fromDate=day.isoformat(), toDate=(day + timedelta(days=1)).isoformat()
            )
        )
        live = json.loads(self.list_vehicles())
        by_id: dict[int, dict[str, Any]] = {}
        for it in (wide.get("items") or []) + (live.get("items") or []):
            if isinstance(it, dict) and "id" in it:
                by_id[int(it["id"])] = it
        items = list(by_id.values())
        result = build_registration_count(
            items,
            day=day,
            from_time=from_time,
            to_time=to_time,
            time_reset="17:55",
            truncated=False,
            total_fetched=len(items),
        )
        return json.dumps(result.to_dict(), ensure_ascii=False)

    def _trip_catalog(self) -> dict[int, dict[str, Any]]:
        """Golden trips - net từ OBD/NetWeightKg, không suy từ cân vào/ra."""
        return {
            8690: {
                "id": 8690,
                "vehicleNumber": "89C57182",
                "phoneNumber": "0901234567",
                "flowStage": "weighed_out",
                "registerDateOnline": "2026-12-13T10:00:00",
                "WeighInKg": 18000.0,
                "WeighOutKg": 75702.0,
                "NetWeightKg": 57702.0,
                "ObdTotalKg": 57702.0,
                "netWeightKg": 57702.0,
                "obdList": [{"delivery": "D1", "netWeight": 57702.0}],
                "obdNetWeightTotal": 57702.0,
                "weightApproveStatus": "OK",
            },
            8681: {
                "id": 8681,
                "vehicleNumber": "50H75528",
                "phoneNumber": "0912345678",
                "flowStage": "weighed_out",
                "registerDateOnline": "2026-12-12T13:45:00",
                "WeighInKg": 12000.0,
                "WeighOutKg": 17375.0,
                "NetWeightKg": 5375.0,
                "ObdTotalKg": 5375.0,
                "netWeightKg": 5375.0,
                "obdList": [{"delivery": "D2", "netWeight": 5375.0}],
                "obdNetWeightTotal": 5375.0,
                "weightApproveStatus": "OK",
            },
            8570: {
                "id": 8570,
                "vehicleNumber": "50H75528",
                "phoneNumber": "0912345678",
                "flowStage": "weighed_out",
                "registerDateOnline": "2026-12-08T09:20:00",
                "WeighInKg": 11000.0,
                "WeighOutKg": 31875.0,
                "NetWeightKg": 20875.0,
                "ObdTotalKg": 20875.0,
                "netWeightKg": 20875.0,
                "obdList": [{"delivery": "D3", "netWeight": 20875.0}],
                "obdNetWeightTotal": 20875.0,
                "weightApproveStatus": "OK",
            },
            1234: {
                "id": 1234,
                "vehicleNumber": "61C12345",
                "phoneNumber": "0909994567",
                "flowStage": "weighed_in",
                "registerDateOnline": "2026-12-13T08:30:00",
                "obdAttachments": [{"delivery": 123456, "netWeight": 1000.0}],
                "obdNetWeightTotal": 1000.0,
                "netWeightKg": 1000.0,
                "weighApproval": {"status": "OK", "tareDiff": 5.0, "allowedDiff": 20.0},
            },
            9001: {
                "id": 9001,
                "vehicleNumber": "30G57371",
                "phoneNumber": "0987654321",
                "driverName": "TRẦN VĂN B",
                "customerName": "CÔNG TY XYZ",
                "flowStage": "trough",
                "flowStageLabel": "B5 — Máng xuất hàng",
                "registerDateOnline": "2026-12-14T07:15:00",
                "WeighInKg": 12000.0,
                "NetWeightKg": 18500.0,
                "netWeightKg": 18500.0,
                "ObdTotalKg": 18500.0,
                "obdList": [{"delivery": "D30", "netWeight": 18500.0}],
            },
            # Real e2e 15/12: cùng biển, 2 chuyến — newest B6 SĐT …11 vs matched B5 SĐT …71
            8695: {
                "id": 8695,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0912345611",
                "driverName": "NGUYỄN VĂN C",
                "customerName": "CÔNG TY KHÁC",
                "flowStage": "weighed_out",
                "flowStageLabel": "B6 — Cân ra",
                "registerDateOnline": "2026-12-14T08:36:00",
                "WeighInKg": 14000.0,
                "WeighOutKg": 30000.0,
                "NetWeightKg": 16000.0,
                "netWeightKg": 16000.0,
                "obdList": [{"delivery": "D8695", "netWeight": 16000.0}],
            },
            8601: {
                "id": 8601,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0901237171",
                "driverName": "LÊ VĂN D",
                "customerName": "CÔNG TY 7171",
                "flowStage": "trough",
                "flowStageLabel": "B5 — Máng xuất hàng",
                "registerDateOnline": "2026-12-09T08:21:20",
                "WeighInKg": 12500.0,
                "NetWeightKg": 17200.0,
                "netWeightKg": 17200.0,
                "ObdTotalKg": 17200.0,
                "obdList": [{"delivery": "D8601", "netWeight": 17200.0}],
            },
        }

    def get_vehicle(self, vehicle_id: int) -> str:
        row = self._trip_catalog().get(int(vehicle_id))
        if row:
            return json.dumps(row, ensure_ascii=False)
        return json.dumps(
            {
                "id": vehicle_id,
                "vehicleNumber": "61C12345",
                "phoneNumber": "0909994567",
                "flowStage": "weighed_in",
                "obdList": [{"delivery": 123456, "netWeight": 1000.0}],
                "obdNetWeightTotal": 1000.0,
                "weighApproval": {"status": "OK", "tareDiff": 5.0, "allowedDiff": 20.0},
            },
            ensure_ascii=False,
        )

    def get_vehicle_by_plate(self, plate: str, page: int = 1, pageSize: int = 20) -> str:
        norm = "".join(c for c in plate.upper() if c.isalnum())
        items = [
            dict(row)
            for row in self._trip_catalog().values()
            if str(row.get("vehicleNumber")) == norm
        ]
        # Newest first
        items.sort(key=lambda r: str(r.get("registerDateOnline") or ""), reverse=True)
        if not items:
            items = [
                {
                    "id": 1234,
                    "vehicleNumber": norm,
                    "phoneNumber": "0909994567",
                    "flowStage": "processing",
                    "flowStageLabel": "B2 - CS phân loại",
                    "registerDateOnline": "2026-12-13T08:30:00",
                }
            ]
        return json.dumps({"items": items, "totalCount": len(items)}, ensure_ascii=False)

    def get_vehicle_weights(self, vehicle_id: int) -> str:
        """GET /vehicles/{id}/weights shape - *Kg fields."""
        row = self._trip_catalog().get(int(vehicle_id))
        if not row:
            return json.dumps(
                {
                    "success": False,
                    "code": "NOT_FOUND",
                    "message": "Không tìm thấy xe",
                    "data": None,
                },
                ensure_ascii=False,
            )
        payload = {
            "vehicleId": row["id"],
            "vehicleNumber": row["vehicleNumber"],
            "registerDateOnline": row.get("registerDateOnline"),
            "WeighInKg": row.get("WeighInKg"),
            "WeighOutKg": row.get("WeighOutKg"),
            "NetWeightKg": row.get("NetWeightKg") or row.get("netWeightKg"),
            "ObdTotalKg": row.get("ObdTotalKg") or row.get("obdNetWeightTotal"),
            "netWeightKg": row.get("netWeightKg") or row.get("NetWeightKg"),
            "deliveries": row.get("obdList") or row.get("obdAttachments") or [],
            "troughs": [{"troughType": 3, "weightKg": 500.0}],
            "multiWeightLines": [],
        }
        return json.dumps(payload, ensure_ascii=False)

    def _audio_catalog(self) -> dict[str, dict[str, Any]]:
        """Sample production-like audio URLs (checkReachable demo)."""
        return {
            "50H75528": {
                "plate": "50H75528",
                "trips": [
                    {
                        "vehicleInspectionId": 8263,
                        "registerDate": "2026-11-12T08:28:00",
                        "scaleAudioUrl": (
                            "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/"
                            "audio8263_50h75528_28.mp3"
                        ),
                        "troughAudioUrl": (
                            "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/"
                            "audio8263_50h75528_28_mang.mp3"
                        ),
                        "troughNo": 4,
                        # CMS mới: /audio/trough/so_N.mp3 (reachable) + uploads cũ
                        "troughNumberAudioUrl": (
                            "https://be.cargillbinhduong.vn/audio/trough/so_4.mp3"
                        ),
                        "scaleAudioReachable": True,
                        "troughAudioReachable": True,
                        "troughNumberAudioReachable": True,
                    }
                ],
                "history": [
                    {
                        "url": (
                            "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/"
                            "audio8263_50h75528_28.mp3"
                        ),
                        "kind": "scale",
                        "sourceInspectionId": 8263,
                        "createdAt": "2026-11-12T08:28:00",
                        "reachable": True,
                    },
                    {
                        "url": (
                            "https://be.cargillbinhduong.vn/uploads/audio/so/"
                            "d5HVupAWCwe4e6GvMCAL_4.mp3"
                        ),
                        "kind": "trough",
                        "sourceInspectionId": 8263,
                        "createdAt": "2026-11-12T08:40:00",
                        "reachable": True,
                    },
                ],
                "latest": {
                    "scaleAudioUrl": (
                        "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/"
                        "audio8263_50h75528_28.mp3"
                    ),
                    "troughAudioUrl": (
                        "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/"
                        "audio8263_50h75528_28_mang.mp3"
                    ),
                    "troughNo": 4,
                    "troughNumberAudioUrl": (
                        "https://be.cargillbinhduong.vn/audio/trough/so_4.mp3"
                    ),
                    "troughNumberAudioReachable": True,
                },
                "messageVi": None,
            },
            "89C57182": {
                "plate": "89C57182",
                "trips": [
                    {
                        "vehicleInspectionId": 8690,
                        "registerDate": "2026-12-13T10:00:00",
                        "scaleAudioUrl": (
                            "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/"
                            "audio8690_89c57182_1.mp3"
                        ),
                        "troughAudioUrl": (
                            "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/"
                            "audio8690_89c57182_1_mang.mp3"
                        ),
                        "scaleAudioReachable": True,
                        "troughAudioReachable": False,
                    }
                ],
                "history": [
                    {
                        "url": (
                            "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/"
                            "audio8690_89c57182_1.mp3"
                        ),
                        "kind": "scale",
                        "sourceInspectionId": 8690,
                        "createdAt": "2026-12-13T10:00:00",
                        "reachable": True,
                    }
                ],
                "latest": {
                    "scaleAudioUrl": (
                        "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/"
                        "audio8690_89c57182_1.mp3"
                    ),
                    "troughAudioUrl": (
                        "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/"
                        "audio8690_89c57182_1_mang.mp3"
                    ),
                    "scaleAudioReachable": True,
                    "troughAudioReachable": False,
                },
                "messageVi": None,
            },
        }

    def get_vehicle_audio(
        self,
        plate: str | None = None,
        date: str | None = None,
        vehicle_id: int | None = None,
    ) -> str:
        """GET /vehicles/audio hoặc /vehicles/{id}/audio (checkReachable=true)."""
        from cuong_agent.cms.audio import normalize_audio_response, render_audio_markdown
        from cuong_agent.cms.driver_identity import normalize_plate

        del date  # filter optional; fixture returns catalog trip
        if vehicle_id is not None:
            row = self._trip_catalog().get(int(vehicle_id))
            if not row:
                return json.dumps(
                    {
                        "success": False,
                        "code": "NOT_FOUND",
                        "message": "Không tìm thấy audio cho xe này",
                        "data": {"messageVi": "Không tìm thấy audio cho xe này"},
                    },
                    ensure_ascii=False,
                )
            plate = str(row.get("vehicleNumber") or "")
        norm_plate = normalize_plate(plate)
        if not norm_plate and vehicle_id is None:
            return json.dumps(
                {
                    "success": False,
                    "code": "VALIDATION_ERROR",
                    "message": "Cần biển số hoặc vehicle_id",
                    "data": {"messageVi": "Cần biển số hoặc mã chuyến xe"},
                },
                ensure_ascii=False,
            )
        catalog = self._audio_catalog()
        raw = catalog.get(norm_plate)
        if not raw:
            msg = f"Xe {norm_plate} chưa có audio." if norm_plate else "Xe này chưa có audio."
            return json.dumps(
                {
                    "success": False,
                    "code": "NOT_FOUND",
                    "message": msg,
                    "messageVi": msg,
                    "data": {"messageVi": msg, "plate": norm_plate},
                },
                ensure_ascii=False,
            )
        data = normalize_audio_response(dict(raw))
        data["summaryMarkdown"] = render_audio_markdown(data)
        return json.dumps(data, ensure_ascii=False)

    def list_vehicles_by_stage(
        self, stage: str, plate: str | None = None, page: int = 1, pageSize: int = 20
    ) -> str:
        return json.dumps(
            {
                "items": [
                    {
                        "id": 1234,
                        "vehicleNumber": "61C12345",
                        "flowStage": stage,
                        "flowStageLabel": "",
                    }
                ],
                "totalCount": 1,
            },
            ensure_ascii=False,
        )

    def get_trough_weights(self, vehicle_id: int) -> str:
        return json.dumps(
            [{"id": 1, "vehicleId": vehicle_id, "weight": 500.0, "troughCode": "3"}],
            ensure_ascii=False,
        )

    def get_stats_summary(self, date: str | None = None) -> str:
        from cuong_agent.cms.stats import enrich_stats_summary

        raw = {
            "totalCar": 120,
            "totalCarCompleted": 80,
            "totalCarUnfinished": 40,
            "countsByStage": {"registered": 10, "factory": 8, "processing": 12},
            # Intentionally negative — mirrors real CMS SP bug; must be sanitized
            "avgTimePerCompletedCarHour": -2.39,
        }
        return json.dumps(enrich_stats_summary(raw), ensure_ascii=False)

    def get_counts_by_stage(self) -> str:
        return json.dumps(
            {"registered": 10, "factory": 8, "processing": 12},
            ensure_ascii=False,
        )

    def list_lookup_types(self) -> str:
        return json.dumps(["VEHICLE_STATUS", "LOAD_TYPE"], ensure_ascii=False)

    def get_lookup(self, lookup_type: str) -> str:
        return json.dumps(
            [{"codeValue": 0, "description": "Đã đến NM", "type": lookup_type}],
            ensure_ascii=False,
        )

    def get_troughs_board(self) -> str:
        return json.dumps(
            [
                {
                    "troughType": 1,
                    "troughLabel": "Máng 1",
                    "vehicleId": 1234,
                    "vehicleNumber": "61C12345",
                    "troughStatus": 1,
                    "troughStatusLabel": "Đã gọi",
                }
            ],
            ensure_ascii=False,
        )

    def get_weighing_exceptions(self, date: str | None = None) -> str:
        return json.dumps(
            [
                {
                    "vehicleId": 99,
                    "vehicleNumber": "61C99999",
                    "approvalStatus": "PM REVIEWED",
                    "tareDiff": 55.0,
                    "date": date or "2026-12-13",
                }
            ],
            ensure_ascii=False,
        )

    def get_inspections_expiring(self, days: int = 7) -> str:
        return json.dumps(
            [
                {
                    "plateNumber": "61C88888",
                    "expiryDate": "2026-12-18",
                    "daysRemaining": 5,
                    "status": 3,
                    "statusLabel": "Sắp hết hạn",
                }
            ],
            ensure_ascii=False,
        )

    def get_obd_daily(self, date: str | None = None) -> str:
        return json.dumps(
            [
                {
                    "delivery": 9001,
                    "netWeight": 1200.5,
                    "totalWeight": 1500.0,
                    "material": "CAM",
                    "loadingDate": date or "2026-12-13",
                    "version": 1,
                    "vehicleNumber": "61C12345",
                }
            ],
            ensure_ascii=False,
        )

    def register_vehicle(self, plateNumber: str, queueNumber: int, **kwargs: Any) -> str:
        self.writes.append(
            ("register_vehicle", {"plateNumber": plateNumber, "queueNumber": queueNumber})
        )
        return json.dumps({"id": 999, "alreadyExists": False, "flowStage": "registered"})

    def update_vehicle_status(
        self, vehicle_id: int, type: int, status: int, weight: float = 0, note: str | None = None
    ) -> str:
        payload = {"vehicle_id": vehicle_id, "type": type, "status": status, "note": note}
        self.writes.append(("update_vehicle_status", payload))
        return json.dumps({"ok": True, **payload})

    def update_vehicle_notes(self, vehicle_id: int, **kwargs: Any) -> str:
        self.writes.append(("update_vehicle_notes", {"vehicle_id": vehicle_id, **kwargs}))
        return json.dumps({"ok": True, "vehicle_id": vehicle_id})


_DESCRIPTIONS: dict[str, str] = {
    "get_my_vehicle": "Xe của tài xế (biển và/hoặc 4 số cuối SĐT)",
    "driver_vehicle_status": (
        "Trạng thái xe tài xế: resolve biển/SĐT rồi enrich chuyến khớp phone last-4 "
        "(không lấy chuyến mới nhất của SĐT khác)"
    ),
    "get_queue_position": "Vị trí hàng đợi tài xế",
    "get_call_status": "Trạng thái gọi cân/máng",
    "get_driver_inspection": "Đăng kiểm của xe tài xế",
    "get_registration_rules": "Quy tắc đăng ký công khai",
    "list_vehicles": "Liệt kê xe",
    "count_registrations": "Đếm lượt/xe đăng ký deterministic theo ngày lịch",
    "get_vehicle": "Chi tiết xe",
    "get_vehicle_by_plate": "Tra biển số",
    "list_vehicles_by_stage": "Liệt kê theo stage",
    "get_trough_weights": "Lịch sử cân máng",
    "get_vehicle_weights": "Trọng lượng *Kg (NetWeightKg, WeighIn/Out) theo chuyến",
    "get_vehicle_audio": "Link audio gọi cân / gọi máng theo biển hoặc vehicle id",
    "get_stats_summary": "Thống kê ngày",
    "get_counts_by_stage": "Đếm theo stage",
    "list_lookup_types": "Loại lookup",
    "get_lookup": "Lookup AllCode",
    "get_troughs_board": "Board máng",
    "get_weighing_exceptions": "Ngoại lệ cân",
    "get_inspections_expiring": "Đăng kiểm sắp hết hạn",
    "get_obd_daily": "OBD theo ngày",
    "register_vehicle": "Đăng ký xe",
    "update_vehicle_status": "Cập nhật trạng thái",
    "update_vehicle_notes": "Cập nhật ghi chú",
}


def build_cms_registry(
    backend: FakeCmsBackend | None = None,
    *,
    mode: ChatMode = ChatMode.STAFF,
    enable_write_tools: bool = False,
) -> tuple[ToolRegistry, FakeCmsBackend]:
    backend = backend or FakeCmsBackend()
    allowed = tools_for_mode(mode, enable_write_tools=enable_write_tools)
    tools: list[StructuredTool] = []
    access: dict[str, ToolAccessLevel] = {}
    for name in sorted(allowed):
        fn = getattr(backend, name, None)
        if fn is None:
            continue
        tools.append(
            StructuredTool.from_function(fn, name=name, description=_DESCRIPTIONS.get(name, name))
        )
        access[name] = (
            ToolAccessLevel.REQUIRES_APPROVAL if name in WRITE_TOOLS else ToolAccessLevel.READ_ONLY
        )
    registry = ToolRegistry()
    registry.register(tools, access)
    return registry, backend


def all_tool_names_for_docs() -> list[str]:
    return sorted(DRIVER_TOOLS | STAFF_READ_TOOLS | WRITE_TOOLS)
