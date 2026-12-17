"""In-process fleet tools cho test — không cần subprocess MCP."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from langchain_core.tools import StructuredTool

from cuong_agent.config import ToolAccessLevel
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
from cuong_agent.fleet.sqlite_repo import SqliteFleetRepository
from cuong_agent.mcp.registry import ToolRegistry


def build_fleet_registry(db_path: Path | None = None) -> tuple[ToolRegistry, SqliteFleetRepository]:
    if db_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)  # noqa: SIM115
        db_path = Path(tmp.name)
        tmp.close()
    repo = SqliteFleetRepository(db_path)

    def list_vehicles(status: str | None = None, limit: int = 50) -> str:
        import json

        return json.dumps(
            [v.model_dump(mode="json") for v in repo.list_vehicles(status, limit)],
            ensure_ascii=False,
        )

    def search_vehicles(query: str, limit: int = 50) -> str:
        import json

        return json.dumps(
            [v.model_dump(mode="json") for v in repo.search_vehicles(query, limit)],
            ensure_ascii=False,
        )

    def get_vehicle(vehicle_id: int) -> str:
        import json

        row = repo.get_vehicle(vehicle_id)
        if row is None:
            return json.dumps({"error": "not_found", "id": vehicle_id}, ensure_ascii=False)
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def create_vehicle(
        plate_number: str,
        vehicle_type: str,
        capacity_tons: float,
        status: str = "active",
        notes: str = "",
    ) -> str:
        import json

        v = repo.create_vehicle(
            VehicleCreate(
                plate_number=plate_number,
                vehicle_type=vehicle_type,
                capacity_tons=capacity_tons,
                status=status,  # type: ignore[arg-type]
                notes=notes,
            )
        )
        return json.dumps(v.model_dump(mode="json"), ensure_ascii=False)

    def update_vehicle(
        vehicle_id: int,
        plate_number: str | None = None,
        vehicle_type: str | None = None,
        capacity_tons: float | None = None,
        status: str | None = None,
        notes: str | None = None,
    ) -> str:
        import json

        row = repo.update_vehicle(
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
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def list_drivers(active: bool | None = None, limit: int = 50) -> str:
        import json

        return json.dumps(
            [d.model_dump(mode="json") for d in repo.list_drivers(active, limit)],
            ensure_ascii=False,
        )

    def search_drivers(query: str, limit: int = 50) -> str:
        import json

        return json.dumps(
            [d.model_dump(mode="json") for d in repo.search_drivers(query, limit)],
            ensure_ascii=False,
        )

    def get_driver(driver_id: int) -> str:
        import json

        row = repo.get_driver(driver_id)
        if row is None:
            return json.dumps({"error": "not_found", "id": driver_id}, ensure_ascii=False)
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def create_driver(
        full_name: str, phone: str = "", license_number: str = "", active: bool = True
    ) -> str:
        import json

        d = repo.create_driver(
            DriverCreate(
                full_name=full_name,
                phone=phone,
                license_number=license_number,
                active=active,
            )
        )
        return json.dumps(d.model_dump(mode="json"), ensure_ascii=False)

    def update_driver(
        driver_id: int,
        full_name: str | None = None,
        phone: str | None = None,
        license_number: str | None = None,
        active: bool | None = None,
    ) -> str:
        import json

        row = repo.update_driver(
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
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def list_trips(status: str | None = None, limit: int = 50) -> str:
        import json

        return json.dumps(
            [t.model_dump(mode="json") for t in repo.list_trips(status, limit)],
            ensure_ascii=False,
        )

    def search_trips(query: str, limit: int = 50) -> str:
        import json

        return json.dumps(
            [t.model_dump(mode="json") for t in repo.search_trips(query, limit)],
            ensure_ascii=False,
        )

    def get_trip(trip_id: int) -> str:
        import json

        row = repo.get_trip(trip_id)
        if row is None:
            return json.dumps({"error": "not_found", "id": trip_id}, ensure_ascii=False)
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def create_trip(
        vehicle_id: int,
        driver_id: int,
        destination: str,
        cargo: str = "cám lợn",
        status: str = "planned",
        notes: str = "",
    ) -> str:
        import json

        t = repo.create_trip(
            TripCreate(
                vehicle_id=vehicle_id,
                driver_id=driver_id,
                destination=destination,
                cargo=cargo,
                status=status,  # type: ignore[arg-type]
                notes=notes,
            )
        )
        return json.dumps(t.model_dump(mode="json"), ensure_ascii=False)

    def update_trip(
        trip_id: int,
        vehicle_id: int | None = None,
        driver_id: int | None = None,
        destination: str | None = None,
        cargo: str | None = None,
        status: str | None = None,
        notes: str | None = None,
    ) -> str:
        import json

        row = repo.update_trip(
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
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def list_maintenance(
        vehicle_id: int | None = None, status: str | None = None, limit: int = 50
    ) -> str:
        import json

        return json.dumps(
            [m.model_dump(mode="json") for m in repo.list_maintenance(vehicle_id, status, limit)],
            ensure_ascii=False,
        )

    def get_maintenance(record_id: int) -> str:
        import json

        row = repo.get_maintenance(record_id)
        if row is None:
            return json.dumps({"error": "not_found", "id": record_id}, ensure_ascii=False)
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def create_maintenance(
        vehicle_id: int,
        title: str,
        status: str = "scheduled",
        cost_vnd: float = 0,
        notes: str = "",
    ) -> str:
        import json

        m = repo.create_maintenance(
            MaintenanceCreate(
                vehicle_id=vehicle_id,
                title=title,
                status=status,  # type: ignore[arg-type]
                cost_vnd=cost_vnd,
                notes=notes,
            )
        )
        return json.dumps(m.model_dump(mode="json"), ensure_ascii=False)

    def update_maintenance(
        record_id: int,
        title: str | None = None,
        status: str | None = None,
        cost_vnd: float | None = None,
        notes: str | None = None,
    ) -> str:
        import json

        row = repo.update_maintenance(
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
        return json.dumps(row.model_dump(mode="json"), ensure_ascii=False)

    def _tool(fn: Any, description: str) -> StructuredTool:
        return StructuredTool.from_function(fn, name=fn.__name__, description=description)

    tools = [
        _tool(list_vehicles, "Liệt kê xe"),
        _tool(search_vehicles, "Tìm xe"),
        _tool(get_vehicle, "Chi tiết xe"),
        _tool(create_vehicle, "Tạo xe"),
        _tool(update_vehicle, "Cập nhật xe"),
        _tool(list_drivers, "Liệt kê tài xế"),
        _tool(search_drivers, "Tìm tài xế"),
        _tool(get_driver, "Chi tiết tài xế"),
        _tool(create_driver, "Tạo tài xế"),
        _tool(update_driver, "Cập nhật tài xế"),
        _tool(list_trips, "Liệt kê chuyến"),
        _tool(search_trips, "Tìm chuyến"),
        _tool(get_trip, "Chi tiết chuyến"),
        _tool(create_trip, "Tạo chuyến"),
        _tool(update_trip, "Cập nhật chuyến"),
        _tool(list_maintenance, "Liệt kê bảo dưỡng"),
        _tool(get_maintenance, "Chi tiết bảo dưỡng"),
        _tool(create_maintenance, "Tạo bảo dưỡng"),
        _tool(update_maintenance, "Cập nhật bảo dưỡng"),
    ]
    registry = ToolRegistry()
    access = {
        "list_vehicles": ToolAccessLevel.READ_ONLY,
        "search_vehicles": ToolAccessLevel.READ_ONLY,
        "get_vehicle": ToolAccessLevel.READ_ONLY,
        "list_drivers": ToolAccessLevel.READ_ONLY,
        "search_drivers": ToolAccessLevel.READ_ONLY,
        "get_driver": ToolAccessLevel.READ_ONLY,
        "list_trips": ToolAccessLevel.READ_ONLY,
        "search_trips": ToolAccessLevel.READ_ONLY,
        "get_trip": ToolAccessLevel.READ_ONLY,
        "list_maintenance": ToolAccessLevel.READ_ONLY,
        "get_maintenance": ToolAccessLevel.READ_ONLY,
        "create_vehicle": ToolAccessLevel.REQUIRES_APPROVAL,
        "update_vehicle": ToolAccessLevel.REQUIRES_APPROVAL,
        "create_driver": ToolAccessLevel.REQUIRES_APPROVAL,
        "update_driver": ToolAccessLevel.REQUIRES_APPROVAL,
        "create_trip": ToolAccessLevel.REQUIRES_APPROVAL,
        "update_trip": ToolAccessLevel.REQUIRES_APPROVAL,
        "create_maintenance": ToolAccessLevel.REQUIRES_APPROVAL,
        "update_maintenance": ToolAccessLevel.REQUIRES_APPROVAL,
    }
    registry.register(tools, access)
    return registry, repo
