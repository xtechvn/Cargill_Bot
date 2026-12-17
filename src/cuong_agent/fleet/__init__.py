"""SQLite sample fleet — offline/demo fallback khi DATA_SOURCE=sqlite."""

from cuong_agent.fleet.factory import build_fleet_repository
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
from cuong_agent.fleet.repository import FleetRepository

__all__ = [
    "Driver",
    "DriverCreate",
    "DriverUpdate",
    "FleetRepository",
    "MaintenanceCreate",
    "MaintenanceRecord",
    "MaintenanceUpdate",
    "Trip",
    "TripCreate",
    "TripUpdate",
    "Vehicle",
    "VehicleCreate",
    "VehicleUpdate",
    "build_fleet_repository",
]
