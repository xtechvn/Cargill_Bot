"""
Giao diện repository — tách MCP/tools khỏi backend lưu trữ.

SQLite dùng cho sample; SQL Server (CMS quản lý xe nhà máy cám) gắn sau
qua `SqlServerFleetRepository` khi có schema/API thật.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cuong_agent.fleet.models import (
    Driver,
    DriverCreate,
    DriverUpdate,
    MaintenanceCreate,
    MaintenanceRecord,
    MaintenanceUpdate,
    Trip,
    TripCreate,
    TripUpdate,
    Vehicle,
    VehicleCreate,
    VehicleUpdate,
)


@runtime_checkable
class FleetRepository(Protocol):
    """Hợp đồng truy cập dữ liệu fleet — implementation không lộ ra MCP layer."""

    # --- Vehicles ---
    def list_vehicles(self, status: str | None = None, limit: int = 50) -> list[Vehicle]: ...

    def search_vehicles(self, query: str, limit: int = 50) -> list[Vehicle]: ...

    def get_vehicle(self, vehicle_id: int) -> Vehicle | None: ...

    def create_vehicle(self, data: VehicleCreate) -> Vehicle: ...

    def update_vehicle(self, vehicle_id: int, data: VehicleUpdate) -> Vehicle | None: ...

    # --- Drivers ---
    def list_drivers(self, active: bool | None = None, limit: int = 50) -> list[Driver]: ...

    def search_drivers(self, query: str, limit: int = 50) -> list[Driver]: ...

    def get_driver(self, driver_id: int) -> Driver | None: ...

    def create_driver(self, data: DriverCreate) -> Driver: ...

    def update_driver(self, driver_id: int, data: DriverUpdate) -> Driver | None: ...

    # --- Trips / deliveries ---
    def list_trips(self, status: str | None = None, limit: int = 50) -> list[Trip]: ...

    def search_trips(self, query: str, limit: int = 50) -> list[Trip]: ...

    def get_trip(self, trip_id: int) -> Trip | None: ...

    def create_trip(self, data: TripCreate) -> Trip: ...

    def update_trip(self, trip_id: int, data: TripUpdate) -> Trip | None: ...

    # --- Maintenance ---
    def list_maintenance(
        self, vehicle_id: int | None = None, status: str | None = None, limit: int = 50
    ) -> list[MaintenanceRecord]: ...

    def get_maintenance(self, record_id: int) -> MaintenanceRecord | None: ...

    def create_maintenance(self, data: MaintenanceCreate) -> MaintenanceRecord: ...

    def update_maintenance(
        self, record_id: int, data: MaintenanceUpdate
    ) -> MaintenanceRecord | None: ...

    def close(self) -> None: ...
