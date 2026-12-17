"""Mô hình domain quản lý xe / tài xế / chuyến / bảo dưỡng."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

VehicleStatus = Literal["active", "maintenance", "retired"]
TripStatus = Literal["planned", "in_progress", "done", "cancelled"]
MaintenanceStatus = Literal["scheduled", "in_progress", "done", "cancelled"]


class Vehicle(BaseModel):
    id: int
    plate_number: str
    vehicle_type: str
    capacity_tons: float
    status: VehicleStatus = "active"
    notes: str = ""
    created_at: datetime
    updated_at: datetime


class VehicleCreate(BaseModel):
    plate_number: str = Field(min_length=1)
    vehicle_type: str = Field(min_length=1)
    capacity_tons: float = Field(gt=0)
    status: VehicleStatus = "active"
    notes: str = ""


class VehicleUpdate(BaseModel):
    plate_number: str | None = None
    vehicle_type: str | None = None
    capacity_tons: float | None = Field(default=None, gt=0)
    status: VehicleStatus | None = None
    notes: str | None = None


class Driver(BaseModel):
    id: int
    full_name: str
    phone: str = ""
    license_number: str = ""
    active: bool = True
    created_at: datetime
    updated_at: datetime


class DriverCreate(BaseModel):
    full_name: str = Field(min_length=1)
    phone: str = ""
    license_number: str = ""
    active: bool = True


class DriverUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    license_number: str | None = None
    active: bool | None = None


class Trip(BaseModel):
    id: int
    vehicle_id: int
    driver_id: int
    destination: str
    cargo: str = "cám lợn"
    status: TripStatus = "planned"
    scheduled_at: datetime | None = None
    notes: str = ""
    created_at: datetime
    updated_at: datetime


class TripCreate(BaseModel):
    vehicle_id: int
    driver_id: int
    destination: str = Field(min_length=1)
    cargo: str = "cám lợn"
    status: TripStatus = "planned"
    scheduled_at: datetime | None = None
    notes: str = ""


class TripUpdate(BaseModel):
    vehicle_id: int | None = None
    driver_id: int | None = None
    destination: str | None = None
    cargo: str | None = None
    status: TripStatus | None = None
    scheduled_at: datetime | None = None
    notes: str | None = None


class MaintenanceRecord(BaseModel):
    id: int
    vehicle_id: int
    title: str
    status: MaintenanceStatus = "scheduled"
    cost_vnd: float = 0
    notes: str = ""
    scheduled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MaintenanceCreate(BaseModel):
    vehicle_id: int
    title: str = Field(min_length=1)
    status: MaintenanceStatus = "scheduled"
    cost_vnd: float = 0
    notes: str = ""
    scheduled_at: datetime | None = None


class MaintenanceUpdate(BaseModel):
    title: str | None = None
    status: MaintenanceStatus | None = None
    cost_vnd: float | None = None
    notes: str | None = None
    scheduled_at: datetime | None = None
