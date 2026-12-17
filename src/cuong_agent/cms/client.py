"""HTTP client cho CMS `/api/chatbot` - retry chỉ với GET idempotent."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from cuong_agent.cms.errors import CmsApiError, CmsAuthError, CmsForbiddenError
from cuong_agent.cms.models import (
    ListVehiclesParams,
    RegisterVehicleRequest,
    UpdateNotesRequest,
    UpdateStatusRequest,
)

_log = logging.getLogger("cuong_agent.cms")
_ssl_warning_emitted = False

KeyRole = Literal["driver", "read", "write"]


class CmsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    cms_api_base_url: str = "http://localhost:5000"
    cms_api_key: SecretStr | None = None
    cms_api_read_key: SecretStr | None = None
    cms_api_driver_key: SecretStr | None = None
    cms_api_header_name: str = "X-Api-Key"
    cms_api_timeout_seconds: float = 30.0
    cms_api_get_retries: int = 2
    cms_api_verify_ssl: bool = True
    cms_api_ca_bundle: Path | None = None
    # Chế độ mặc định khi client không chỉ định key role
    chat_mode: Literal["driver", "staff"] = "staff"

    def resolve_httpx_verify(self) -> bool | str:
        if self.cms_api_ca_bundle is not None:
            return str(self.cms_api_ca_bundle)
        return self.cms_api_verify_ssl

    def subprocess_env(self) -> dict[str, str]:
        env: dict[str, str] = {
            "CMS_API_BASE_URL": self.cms_api_base_url,
            "CMS_API_HEADER_NAME": self.cms_api_header_name,
            "CMS_API_TIMEOUT_SECONDS": str(self.cms_api_timeout_seconds),
            "CMS_API_GET_RETRIES": str(self.cms_api_get_retries),
            "CMS_API_VERIFY_SSL": "true" if self.cms_api_verify_ssl else "false",
            "CHAT_MODE": self.chat_mode,
        }
        if self.cms_api_key:
            env["CMS_API_KEY"] = self.cms_api_key.get_secret_value()
        if self.cms_api_read_key:
            env["CMS_API_READ_KEY"] = self.cms_api_read_key.get_secret_value()
        if self.cms_api_driver_key:
            env["CMS_API_DRIVER_KEY"] = self.cms_api_driver_key.get_secret_value()
        if self.cms_api_ca_bundle is not None:
            env["CMS_API_CA_BUNDLE"] = str(self.cms_api_ca_bundle)
        return env


def _warn_insecure_ssl_once(verify: bool | str) -> None:
    global _ssl_warning_emitted
    if verify is not False or _ssl_warning_emitted:
        return
    _ssl_warning_emitted = True
    _log.warning(
        "CMS_API_VERIFY_SSL=false - TLS verification DISABLED. "
        "Chỉ dùng cho localhost/dev (cert tự ký). Không tắt trên production."
    )


class CmsChatbotClient:
    """Client typed cho toàn bộ endpoint chatbot CMS."""

    def __init__(
        self,
        settings: CmsSettings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        key_role: KeyRole | None = None,
    ) -> None:
        self._settings = settings or CmsSettings()
        base = self._settings.cms_api_base_url.rstrip("/")
        self._base = f"{base}/api/chatbot"
        verify = self._settings.resolve_httpx_verify()
        _warn_insecure_ssl_once(verify)
        self._verify = verify
        if key_role is not None:
            self._default_role: KeyRole = key_role
        elif self._settings.chat_mode == "driver":
            self._default_role = "driver"
        else:
            self._default_role = "read"
        client_kwargs: dict[str, Any] = {
            "timeout": self._settings.cms_api_timeout_seconds,
            "verify": verify,
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        self._client = httpx.Client(**client_kwargs)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> CmsChatbotClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _key(self, role: KeyRole) -> str:
        write_key = (
            self._settings.cms_api_key.get_secret_value() if self._settings.cms_api_key else ""
        )
        read_key = (
            self._settings.cms_api_read_key.get_secret_value()
            if self._settings.cms_api_read_key
            else ""
        )
        driver_key = (
            self._settings.cms_api_driver_key.get_secret_value()
            if self._settings.cms_api_driver_key
            else ""
        )
        if role == "write":
            if not write_key:
                raise CmsAuthError("Chưa cấu hình CMS_API_KEY (cần key có quyền write).")
            return write_key
        if role == "driver":
            key = driver_key or read_key or write_key
            if not key:
                raise CmsAuthError("Chưa cấu hình CMS_API_DRIVER_KEY (hoặc READ/KEY fallback).")
            return key
        # read
        key = read_key or write_key
        if not key:
            raise CmsAuthError("Chưa cấu hình CMS_API_READ_KEY hoặc CMS_API_KEY.")
        return key

    def _headers(self, *, role: KeyRole | None = None) -> dict[str, str]:
        return {
            self._settings.cms_api_header_name: self._key(role or self._default_role),
            "Accept": "application/json",
        }

    def _parse(self, response: httpx.Response) -> Any:
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise CmsApiError(
                f"CMS trả về JSON không hợp lệ (HTTP {response.status_code}).",
                code="SERVER_ERROR",
                status_code=response.status_code,
            ) from exc

        if not isinstance(payload, dict):
            raise CmsApiError(
                "Envelope CMS không đúng định dạng.",
                status_code=response.status_code,
            )

        success = bool(payload.get("success"))
        code = str(payload.get("code") or "SERVER_ERROR")
        message = payload.get("message") or _default_vi_message(code, response.status_code)
        data = payload.get("data")

        if response.status_code == 401 or code in {"UNAUTHORIZED", "AUTH_NOT_CONFIGURED"}:
            raise CmsAuthError(str(message), code=code)
        if response.status_code == 403 or code == "FORBIDDEN":
            raise CmsForbiddenError(str(message), code=code)

        if not success or response.status_code >= 400:
            raise CmsApiError(
                str(message),
                code=code,
                status_code=response.status_code,
                data=data,
            )
        return data

    def _request(
        self,
        method: str,
        path: str,
        *,
        role: KeyRole | None = None,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base}{path}"
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}
        headers = self._headers(role=role)
        attempts = 1 + (self._settings.cms_api_get_retries if method.upper() == "GET" else 0)
        last_exc: Exception | None = None

        for attempt in range(attempts):
            try:
                response = self._client.request(
                    method,
                    url,
                    headers=headers,
                    params=clean_params or None,
                    json=json_body,
                )
                return self._parse(response)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                if method.upper() != "GET" or attempt + 1 >= attempts:
                    raise CmsApiError(
                        f"Không kết nối được CMS: {exc}",
                        code="SERVER_ERROR",
                        status_code=503,
                    ) from exc
            except CmsApiError:
                raise
        assert last_exc is not None
        raise CmsApiError(str(last_exc), code="SERVER_ERROR", status_code=503) from last_exc

    # ----- DRIVER / INFO -----
    @staticmethod
    def _driver_params(plate: str | None, phone_last4: str | None) -> dict[str, str]:
        params: dict[str, str] = {}
        if plate and plate.strip():
            params["plate"] = plate.strip()
        if phone_last4 and phone_last4.strip():
            params["phoneLast4"] = phone_last4.strip()
        return params

    def get_my_vehicle(self, plate: str | None = None, phone_last4: str | None = None) -> Any:
        return self._request(
            "GET",
            "/driver/my-vehicle",
            role="driver",
            params=self._driver_params(plate, phone_last4),
        )

    def get_queue_position(self, plate: str | None = None, phone_last4: str | None = None) -> Any:
        return self._request(
            "GET",
            "/driver/queue-position",
            role="driver",
            params=self._driver_params(plate, phone_last4),
        )

    def get_call_status(self, plate: str | None = None, phone_last4: str | None = None) -> Any:
        return self._request(
            "GET",
            "/driver/call-status",
            role="driver",
            params=self._driver_params(plate, phone_last4),
        )

    def get_driver_inspection(
        self, plate: str | None = None, phone_last4: str | None = None
    ) -> Any:
        return self._request(
            "GET",
            "/driver/inspection",
            role="driver",
            params=self._driver_params(plate, phone_last4),
        )

    def get_registration_rules(self) -> Any:
        return self._request("GET", "/info/registration-rules", role="driver")

    # ----- STAFF READ -----
    def list_vehicles(self, params: ListVehiclesParams | None = None) -> Any:
        p = params or ListVehiclesParams()
        return self._request("GET", "/vehicles", role="read", params=p.model_dump(mode="json"))

    def get_vehicle(self, vehicle_id: int) -> Any:
        return self._request("GET", f"/vehicles/{vehicle_id}", role="read")

    def get_vehicle_by_plate(self, plate: str, *, page: int = 1, page_size: int = 20) -> Any:
        encoded = quote(plate, safe="")
        return self._request(
            "GET",
            f"/vehicles/by-plate/{encoded}",
            role="read",
            params={"page": page, "pageSize": page_size},
        )

    def list_vehicles_by_stage(
        self,
        stage: str,
        *,
        plate: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Any:
        return self._request(
            "GET",
            f"/vehicles/stage/{quote(stage, safe='')}",
            role="read",
            params={"plate": plate, "page": page, "pageSize": page_size},
        )

    def get_trough_weights(self, vehicle_id: int) -> Any:
        return self._request("GET", f"/vehicles/{vehicle_id}/trough-weights", role="read")

    def get_vehicle_weights(self, vehicle_id: int) -> Any:
        """GET /vehicles/{id}/weights - *Kg fields. Raises CmsApiError if absent (404)."""
        return self._request("GET", f"/vehicles/{vehicle_id}/weights", role="read")

    def get_vehicle_audio(
        self,
        *,
        plate: str | None = None,
        date_value: str | None = None,
        vehicle_id: int | None = None,
        top: int | None = None,
        check_reachable: bool = True,
    ) -> Any:
        """
        GET /vehicles/audio?plate=&date=&top=&checkReachable=true
        hoặc GET /vehicles/{id}/audio?checkReachable=true.
        """
        params: dict[str, Any] = {"checkReachable": "true" if check_reachable else "false"}
        if vehicle_id is not None:
            return self._request(
                "GET",
                f"/vehicles/{int(vehicle_id)}/audio",
                role="read",
                params=params,
            )
        if plate:
            params["plate"] = plate
        if date_value:
            params["date"] = date_value
        if top is not None:
            params["top"] = int(top)
        return self._request("GET", "/vehicles/audio", role="read", params=params)

    def get_stats_summary(self, date_value: str | None = None) -> Any:
        return self._request(
            "GET",
            "/stats/summary",
            role="read",
            params={"date": date_value} if date_value else None,
        )

    def get_counts_by_stage(self) -> Any:
        return self._request("GET", "/stats/counts-by-stage", role="read")

    def list_lookup_types(self) -> Any:
        return self._request("GET", "/lookups", role="read")

    def get_lookup(self, lookup_type: str) -> Any:
        return self._request("GET", f"/lookups/{quote(lookup_type, safe='')}", role="read")

    def get_troughs_board(self) -> Any:
        return self._request("GET", "/troughs/board", role="read")

    def get_weighing_exceptions(self, date_value: str | None = None) -> Any:
        return self._request(
            "GET",
            "/weighing/exceptions",
            role="read",
            params={"date": date_value} if date_value else None,
        )

    def get_inspections_expiring(self, days: int = 7) -> Any:
        return self._request(
            "GET",
            "/inspections/expiring",
            role="read",
            params={"days": days},
        )

    def get_obd_daily(self, date_value: str | None = None) -> Any:
        return self._request(
            "GET",
            "/obd/daily",
            role="read",
            params={"date": date_value} if date_value else None,
        )

    # ----- WRITE -----
    def register_vehicle(self, body: RegisterVehicleRequest) -> Any:
        return self._request(
            "POST",
            "/vehicles/register",
            role="write",
            json_body=body.model_dump(mode="json", exclude_none=True),
        )

    def update_vehicle_status(self, vehicle_id: int, body: UpdateStatusRequest) -> Any:
        return self._request(
            "POST",
            f"/vehicles/{vehicle_id}/status",
            role="write",
            json_body=body.model_dump(mode="json", exclude_none=True),
        )

    def update_vehicle_notes(self, vehicle_id: int, body: UpdateNotesRequest) -> Any:
        payload = body.model_dump(mode="json", exclude_none=True)
        if not payload:
            raise CmsApiError(
                "Cần ít nhất một field ghi chú (protectNotes/csNotes/csInternalNotes/note).",
                code="VALIDATION_ERROR",
                status_code=400,
            )
        return self._request(
            "PATCH",
            f"/vehicles/{vehicle_id}/notes",
            role="write",
            json_body=payload,
        )


def _default_vi_message(code: str, status: int) -> str:
    from cuong_agent.cms.errors import default_vi_for_code

    return default_vi_for_code(code, status_code=status)
