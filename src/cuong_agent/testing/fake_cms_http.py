"""Fake CMS HTTP ASGI/MockTransport khớp contract /api/chatbot (tests)."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

DRIVER_KEY = "driver-key"
READ_KEY = "read-key"
WRITE_KEY = "write-key"


def _envelope(
    data: Any,
    *,
    success: bool = True,
    code: str = "OK",
    status: int = 200,
    message: str | None = None,
) -> httpx.Response:
    return httpx.Response(
        status,
        json={
            "success": success,
            "code": code,
            "message": message if message is not None else (None if success else code),
            "data": data,
        },
    )


def _forbid() -> httpx.Response:
    return _envelope(None, success=False, code="FORBIDDEN", status=403)


def _unauth() -> httpx.Response:
    return _envelope(None, success=False, code="UNAUTHORIZED", status=401)


def _not_found(message: str = "Không tìm thấy xe phù hợp") -> httpx.Response:
    return _envelope(None, success=False, code="NOT_FOUND", status=404, message=message)


def _validation(message: str) -> httpx.Response:
    return httpx.Response(
        400,
        json={
            "success": False,
            "code": "VALIDATION_ERROR",
            "message": message,
            "data": None,
        },
    )


def _ambiguous(masked_plates: list[str], *, plates: list[str] | None = None) -> httpx.Response:
    from cuong_agent.cms.driver_identity import AMBIGUOUS_VI, ambiguous_payload

    return httpx.Response(
        409,
        json={
            "success": False,
            "code": "AMBIGUOUS",
            "message": AMBIGUOUS_VI,
            "data": ambiguous_payload(masked_plates, plates=plates),
        },
    )


class FakeCmsHttp:
    """httpx MockTransport handler."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []  # method, path, key

    def __call__(self, request: httpx.Request) -> httpx.Response:
        key = request.headers.get("X-Api-Key", "")
        parsed = urlparse(str(request.url))
        path = parsed.path
        qs = parse_qs(parsed.query)
        method = request.method.upper()
        self.calls.append((method, path, key))

        if not key:
            return _unauth()

        def q(name: str) -> str | None:
            vals = qs.get(name)
            return vals[0] if vals else None

        # Driver scope
        if (
            path.startswith("/api/chatbot/driver/")
            or path == "/api/chatbot/info/registration-rules"
        ):
            if key not in {DRIVER_KEY, READ_KEY, WRITE_KEY}:
                return _unauth()
            if key == READ_KEY and path.startswith("/api/chatbot/driver/"):
                # read key may lack driver scope in real CMS - fake allows READ for tests
                # of client wiring; dedicated driver tests use DRIVER_KEY
                pass
            return self._driver(path, q)

        # Writes
        if method in {"POST", "PATCH", "PUT", "DELETE"}:
            if key != WRITE_KEY:
                return _forbid()
            return self._write(method, path)

        # Staff reads
        if key not in {READ_KEY, WRITE_KEY}:
            return _forbid()
        return self._staff_read(path, q)

    def _driver(self, path: str, q: Any) -> httpx.Response:
        from cuong_agent.cms.driver_identity import (
            MISSING_IDENTITY_VI,
            mask_plate,
            validate_driver_identity,
        )

        if path == "/api/chatbot/info/registration-rules":
            return _envelope(
                {
                    "site": "BINH_DUONG",
                    "plateLockMinutes": 15,
                    "rateLimitPerMinute": 20,
                    "timeReset": "17:55",
                }
            )

        ok, err, plate, last4 = validate_driver_identity(q("plate"), q("phoneLast4"))
        if not ok:
            return _validation(err or MISSING_IDENTITY_VI)

        known_plate = "61C12345"
        known_last4 = "4567"
        # phone-only → multiple plates sharing last4
        ambiguous_plates = ["50H-182.57", "51C-999.99"]

        matched = False
        if plate and last4:
            matched = plate == known_plate and last4 == known_last4
        elif plate:
            matched = plate == known_plate
        elif last4:
            if last4 == known_last4:
                # Simulate >1 distinct plates for this last4
                return _ambiguous(
                    [mask_plate(p) for p in ambiguous_plates],
                    plates=ambiguous_plates,
                )
            matched = False

        if not matched:
            return _not_found()

        if path.endswith("/my-vehicle"):
            return _envelope(
                {
                    "found": True,
                    "vehicleNumber": known_plate,
                    "recordNumber": 15,
                    "loadingOrder": 3,
                    "queueNumber": 3,
                    "flowStage": "factory",
                    "flowStageLabel": "B1",
                    "registrationTime": "2026-12-13T08:30:00",
                }
            )
        if path.endswith("/queue-position"):
            return _envelope(
                {
                    "found": True,
                    "position": 3,
                    "loadingOrder": 3,
                    "totalAhead": 2,
                    "flowStage": "factory",
                }
            )
        if path.endswith("/call-status"):
            return _envelope(
                {
                    "found": True,
                    "calledToScale": False,
                    "calledToTrough": False,
                    "message": "Chưa gọi",
                }
            )
        if path.endswith("/inspection"):
            return _envelope(
                {
                    "found": True,
                    "plateNumber": known_plate,
                    "status": 2,
                    "statusLabel": "Còn hạn",
                    "expiryDate": "2027-06-01",
                    "daysRemaining": 200,
                }
            )
        return _not_found()

    def _staff_read(self, path: str, q: Any) -> httpx.Response:
        if path == "/api/chatbot/vehicles":
            return _envelope(
                {
                    "items": [
                        {
                            "id": 1234,
                            "vehicleNumber": "61C12345",
                            "flowStage": "factory",
                            "flowStageLabel": "B1",
                        }
                    ],
                    "page": 1,
                    "pageSize": 20,
                    "totalCount": 1,
                    "totalPages": 1,
                }
            )
        if path.startswith("/api/chatbot/vehicles/by-plate/"):
            return _envelope(
                {"items": [{"id": 1234, "vehicleNumber": "61C12345", "flowStage": "processing"}]}
            )
        if path.startswith("/api/chatbot/vehicles/stage/"):
            stage = path.rsplit("/", 1)[-1]
            return _envelope(
                {
                    "items": [{"id": 1234, "vehicleNumber": "61C12345", "flowStage": stage}],
                    "totalCount": 1,
                }
            )
        if path.endswith("/trough-weights"):
            return _envelope([{"id": 1, "vehicleId": 1234, "weight": 500.0, "troughCode": "3"}])
        if path == "/api/chatbot/vehicles/audio" or (
            path.endswith("/audio") and "/vehicles/" in path
        ):
            return self._vehicle_audio(path, q)
        if path.endswith("/weights") and "/vehicles/" in path:
            # GET /api/chatbot/vehicles/{id}/weights
            vid_s = path.rstrip("/").split("/")[-2]
            try:
                vid = int(vid_s)
            except ValueError:
                vid = 0
            catalog = {
                8690: {
                    "vehicleId": 8690,
                    "vehicleNumber": "89C57182",
                    "registerDateOnline": "2026-12-13T10:00:00",
                    "WeighInKg": 18000.0,
                    "WeighOutKg": 75702.0,
                    "NetWeightKg": 57702.0,
                    "ObdTotalKg": 57702.0,
                    "netWeightKg": 57702.0,
                },
                8681: {
                    "vehicleId": 8681,
                    "vehicleNumber": "50H75528",
                    "registerDateOnline": "2026-12-12T13:45:00",
                    "WeighInKg": 12000.0,
                    "WeighOutKg": 17375.0,
                    "NetWeightKg": 5375.0,
                    "ObdTotalKg": 5375.0,
                    "netWeightKg": 5375.0,
                },
                8570: {
                    "vehicleId": 8570,
                    "vehicleNumber": "50H75528",
                    "registerDateOnline": "2026-12-08T09:20:00",
                    "WeighInKg": 11000.0,
                    "WeighOutKg": 31875.0,
                    "NetWeightKg": 20875.0,
                    "ObdTotalKg": 20875.0,
                    "netWeightKg": 20875.0,
                },
            }
            if vid in catalog:
                return _envelope(catalog[vid])
            return _not_found("Không có weights cho xe này")
        if path.startswith("/api/chatbot/vehicles/") and path.count("/") == 4:
            return _envelope(
                {
                    "id": 1234,
                    "vehicleNumber": "61C12345",
                    "obdAttachments": [{"delivery": 1, "netWeight": 100.0}],
                    "weighApproval": {"status": "OK", "tareDiff": 2.0},
                }
            )
        if path == "/api/chatbot/stats/summary":
            return _envelope(
                {"totalCarUnfinished": 40, "countsByStage": {"registered": 10, "factory": 8}}
            )
        if path == "/api/chatbot/stats/counts-by-stage":
            return _envelope({"registered": 10, "factory": 8, "processing": 12})
        if path == "/api/chatbot/lookups":
            return _envelope(["VEHICLE_STATUS", "LOAD_TYPE"])
        if path.startswith("/api/chatbot/lookups/"):
            return _envelope(
                [{"codeValue": 0, "description": "Đã đến NM", "type": "VEHICLE_STATUS"}]
            )
        if path == "/api/chatbot/troughs/board":
            return _envelope(
                [
                    {
                        "troughType": 1,
                        "vehicleNumber": "61C12345",
                        "troughStatus": 1,
                        "troughStatusLabel": "Đã gọi",
                    }
                ]
            )
        if path == "/api/chatbot/weighing/exceptions":
            return _envelope(
                [{"vehicleId": 99, "vehicleNumber": "61C99999", "approvalStatus": "PM REVIEWED"}]
            )
        if path == "/api/chatbot/inspections/expiring":
            return _envelope(
                [{"plateNumber": "61C88888", "daysRemaining": 5, "statusLabel": "Sắp hết hạn"}]
            )
        if path == "/api/chatbot/obd/daily":
            return _envelope([{"delivery": 9001, "netWeight": 1200.5, "loadingDate": q("date")}])
        return _not_found()

    def _vehicle_audio(self, path: str, q: Any) -> httpx.Response:
        from cuong_agent.cms.driver_identity import normalize_plate
        from cuong_agent.testing.inprocess_cms import FakeCmsBackend

        # Always expect checkReachable in query for this agent
        _ = q("checkReachable")
        plate = q("plate")
        vehicle_id: int | None = None
        if path.endswith("/audio") and path != "/api/chatbot/vehicles/audio":
            # /api/chatbot/vehicles/{id}/audio
            try:
                vehicle_id = int(path.rstrip("/").split("/")[-2])
            except ValueError:
                return _validation("vehicle id không hợp lệ")
        if vehicle_id is None and not (plate and str(plate).strip()):
            return _validation("Cần biển số hoặc mã chuyến xe")
        raw = FakeCmsBackend().get_vehicle_audio(
            plate=normalize_plate(plate) if plate else None,
            date=q("date"),
            vehicle_id=vehicle_id,
        )
        import json

        payload = json.loads(raw)
        if payload.get("success") is False:
            code = str(payload.get("code") or "NOT_FOUND")
            status = 400 if code == "VALIDATION_ERROR" else 404
            return _envelope(
                payload.get("data"),
                success=False,
                code=code,
                status=status,
                message=payload.get("message"),
            )
        return _envelope(payload)

    def _write(self, method: str, path: str) -> httpx.Response:
        if path.endswith("/register") and method == "POST":
            return _envelope({"id": 999, "alreadyExists": False, "flowStage": "registered"})
        if path.endswith("/status") and method == "POST":
            return _envelope({"ok": True})
        if path.endswith("/notes") and method == "PATCH":
            return _envelope({"ok": True})
        return _not_found()


def make_transport() -> tuple[httpx.MockTransport, FakeCmsHttp]:
    handler = FakeCmsHttp()
    return httpx.MockTransport(handler), handler
