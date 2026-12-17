"""Unit tests SQLite fleet repository."""

from __future__ import annotations

from pathlib import Path

from cuong_agent.fleet.models import VehicleCreate, VehicleUpdate
from cuong_agent.fleet.sqlite_repo import SqliteFleetRepository


def test_seed_and_list(tmp_path: Path) -> None:
    repo = SqliteFleetRepository(tmp_path / "fleet.sqlite")
    vehicles = repo.list_vehicles()
    assert len(vehicles) >= 3
    drivers = repo.list_drivers(active=True)
    assert len(drivers) >= 2
    trips = repo.list_trips()
    assert len(trips) >= 1
    repo.close()


def test_create_and_update_vehicle(tmp_path: Path) -> None:
    repo = SqliteFleetRepository(tmp_path / "fleet.sqlite")
    created = repo.create_vehicle(
        VehicleCreate(plate_number="99C-00001", vehicle_type="xe tải", capacity_tons=5)
    )
    assert created.id > 0
    updated = repo.update_vehicle(created.id, VehicleUpdate(status="maintenance"))
    assert updated is not None
    assert updated.status == "maintenance"
    found = repo.search_vehicles("99C-00001")
    assert len(found) == 1
    repo.close()
