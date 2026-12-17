"""
MCP server mẫu: quản lý xe (fleet) qua FleetRepository.

Mặc định SQLite. Backend MSSQL gắn sau khi có CMS — không đổi tool surface.
Chạy: cuong-fleet-mcp  hoặc  python -m sample_mcp.fleet_server
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from cuong_agent.fleet.factory import FleetSettings, build_fleet_repository
from cuong_agent.fleet.models import (
    DriverCreate,
    DriverUpdate,
    MaintenanceCreate,
    MaintenanceUpdate,
    TripCreate,
    TripUpdate,
    VehicleCreate,
    VehicleUpdate,
)
from cuong_agent.fleet.repository import FleetRepository

mcp = FastMCP("nha-may-cam-fleet")
_repo: FleetRepository | None = None


def get_repo() -> FleetRepository:
    global _repo
    if _repo is None:
        _repo = build_fleet_repository(FleetSettings())
    return _repo


def _dump(model: Any) -> str:
    if hasattr(model, "model_dump"):
        return json.dumps(model.model_dump(mode="json"), ensure_ascii=False)
    if isinstance(model, list):
        return json.dumps(
            [m.model_dump(mode="json") if hasattr(m, "model_dump") else m for m in model],
            ensure_ascii=False,
        )
    return json.dumps(model, ensure_ascii=False)


# ----- Vehicles (read) -----
@mcp.tool()
def list_vehicles(status: str | None = None, limit: int = 50) -> str:
    """Liệt kê xe; lọc status: active | maintenance | retired."""
    return _dump(get_repo().list_vehicles(status=status, limit=limit))


@mcp.tool()
def search_vehicles(query: str, limit: int = 50) -> str:
    """Tìm xe theo biển số / loại / ghi chú."""
    return _dump(get_repo().search_vehicles(query=query, limit=limit))


@mcp.tool()
def get_vehicle(vehicle_id: int) -> str:
    """Lấy chi tiết một xe theo id."""
    row = get_repo().get_vehicle(vehicle_id)
    if row is None:
        return json.dumps({"error": "not_found", "id": vehicle_id}, ensure_ascii=False)
    return _dump(row)


@mcp.tool()
def create_vehicle(
    plate_number: str,
    vehicle_type: str,
    capacity_tons: float,
    status: str = "active",
    notes: str = "",
) -> str:
    """Tạo xe mới (ghi — cần duyệt)."""
    vehicle = get_repo().create_vehicle(
        VehicleCreate(
            plate_number=plate_number,
            vehicle_type=vehicle_type,
            capacity_tons=capacity_tons,
            status=status,  # type: ignore[arg-type]
            notes=notes,
        )
    )
    return _dump(vehicle)


@mcp.tool()
def update_vehicle(
    vehicle_id: int,
    plate_number: str | None = None,
    vehicle_type: str | None = None,
    capacity_tons: float | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> str:
    """Cập nhật xe (ghi — cần duyệt)."""
    row = get_repo().update_vehicle(
        vehicle_id,
        VehicleUpdate(
            plate_number=plate_number,
            vehicle_type=vehicle_type,
            capacity_tons=capacity_tons,
            status=status,  # type: ignore[arg-type]
            notes=notes,
        ),
    )
    if row is None:
        return json.dumps({"error": "not_found", "id": vehicle_id}, ensure_ascii=False)
    return _dump(row)


# ----- Drivers -----
@mcp.tool()
def list_drivers(active: bool | None = None, limit: int = 50) -> str:
    """Liệt kê tài xế; active=true/false để lọc."""
    return _dump(get_repo().list_drivers(active=active, limit=limit))


@mcp.tool()
def search_drivers(query: str, limit: int = 50) -> str:
    """Tìm tài xế theo tên / SĐT / số bằng."""
    return _dump(get_repo().search_drivers(query=query, limit=limit))


@mcp.tool()
def get_driver(driver_id: int) -> str:
    """Chi tiết tài xế."""
    row = get_repo().get_driver(driver_id)
    if row is None:
        return json.dumps({"error": "not_found", "id": driver_id}, ensure_ascii=False)
    return _dump(row)


@mcp.tool()
def create_driver(
    full_name: str,
    phone: str = "",
    license_number: str = "",
    active: bool = True,
) -> str:
    """Tạo tài xế (ghi — cần duyệt)."""
    return _dump(
        get_repo().create_driver(
            DriverCreate(
                full_name=full_name,
                phone=phone,
                license_number=license_number,
                active=active,
            )
        )
    )


@mcp.tool()
def update_driver(
    driver_id: int,
    full_name: str | None = None,
    phone: str | None = None,
    license_number: str | None = None,
    active: bool | None = None,
) -> str:
    """Cập nhật tài xế (ghi — cần duyệt)."""
    row = get_repo().update_driver(
        driver_id,
        DriverUpdate(
            full_name=full_name,
            phone=phone,
            license_number=license_number,
            active=active,
        ),
    )
    if row is None:
        return json.dumps({"error": "not_found", "id": driver_id}, ensure_ascii=False)
    return _dump(row)


# ----- Trips / deliveries -----
@mcp.tool()
def list_trips(status: str | None = None, limit: int = 50) -> str:
    """Liệt kê chuyến giao (cám); status: planned|in_progress|done|cancelled."""
    return _dump(get_repo().list_trips(status=status, limit=limit))


@mcp.tool()
def search_trips(query: str, limit: int = 50) -> str:
    """Tìm chuyến theo điểm đến / hàng / ghi chú."""
    return _dump(get_repo().search_trips(query=query, limit=limit))


@mcp.tool()
def get_trip(trip_id: int) -> str:
    """Chi tiết chuyến giao."""
    row = get_repo().get_trip(trip_id)
    if row is None:
        return json.dumps({"error": "not_found", "id": trip_id}, ensure_ascii=False)
    return _dump(row)


@mcp.tool()
def create_trip(
    vehicle_id: int,
    driver_id: int,
    destination: str,
    cargo: str = "cám lợn",
    status: str = "planned",
    notes: str = "",
) -> str:
    """Tạo chuyến giao hàng (ghi — cần duyệt)."""
    return _dump(
        get_repo().create_trip(
            TripCreate(
                vehicle_id=vehicle_id,
                driver_id=driver_id,
                destination=destination,
                cargo=cargo,
                status=status,  # type: ignore[arg-type]
                notes=notes,
            )
        )
    )


@mcp.tool()
def update_trip(
    trip_id: int,
    vehicle_id: int | None = None,
    driver_id: int | None = None,
    destination: str | None = None,
    cargo: str | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> str:
    """Cập nhật chuyến (ghi — cần duyệt)."""
    row = get_repo().update_trip(
        trip_id,
        TripUpdate(
            vehicle_id=vehicle_id,
            driver_id=driver_id,
            destination=destination,
            cargo=cargo,
            status=status,  # type: ignore[arg-type]
            notes=notes,
        ),
    )
    if row is None:
        return json.dumps({"error": "not_found", "id": trip_id}, ensure_ascii=False)
    return _dump(row)


# ----- Maintenance -----
@mcp.tool()
def list_maintenance(
    vehicle_id: int | None = None,
    status: str | None = None,
    limit: int = 50,
) -> str:
    """Liệt kê phiếu bảo dưỡng."""
    return _dump(get_repo().list_maintenance(vehicle_id=vehicle_id, status=status, limit=limit))


@mcp.tool()
def get_maintenance(record_id: int) -> str:
    """Chi tiết phiếu bảo dưỡng."""
    row = get_repo().get_maintenance(record_id)
    if row is None:
        return json.dumps({"error": "not_found", "id": record_id}, ensure_ascii=False)
    return _dump(row)


@mcp.tool()
def create_maintenance(
    vehicle_id: int,
    title: str,
    status: str = "scheduled",
    cost_vnd: float = 0,
    notes: str = "",
) -> str:
    """Tạo phiếu bảo dưỡng (ghi — cần duyệt)."""
    return _dump(
        get_repo().create_maintenance(
            MaintenanceCreate(
                vehicle_id=vehicle_id,
                title=title,
                status=status,  # type: ignore[arg-type]
                cost_vnd=cost_vnd,
                notes=notes,
            )
        )
    )


@mcp.tool()
def update_maintenance(
    record_id: int,
    title: str | None = None,
    status: str | None = None,
    cost_vnd: float | None = None,
    notes: str | None = None,
) -> str:
    """Cập nhật phiếu bảo dưỡng (ghi — cần duyệt)."""
    row = get_repo().update_maintenance(
        record_id,
        MaintenanceUpdate(
            title=title,
            status=status,  # type: ignore[arg-type]
            cost_vnd=cost_vnd,
            notes=notes,
        ),
    )
    if row is None:
        return json.dumps({"error": "not_found", "id": record_id}, ensure_ascii=False)
    return _dump(row)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
