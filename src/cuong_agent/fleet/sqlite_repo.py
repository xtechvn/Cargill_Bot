"""SQLite FleetRepository — sample tự chứa, không cần CMS ngoài."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse_dt(value: str | None) -> datetime | None:
    if value is None or value == "":
        return None
    return datetime.fromisoformat(value)


class SqliteFleetRepository:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_if_empty()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plate_number TEXT NOT NULL UNIQUE,
                vehicle_type TEXT NOT NULL,
                capacity_tons REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS drivers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                phone TEXT NOT NULL DEFAULT '',
                license_number TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_id INTEGER NOT NULL,
                driver_id INTEGER NOT NULL,
                destination TEXT NOT NULL,
                cargo TEXT NOT NULL DEFAULT 'cám lợn',
                status TEXT NOT NULL DEFAULT 'planned',
                scheduled_at TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
                FOREIGN KEY(driver_id) REFERENCES drivers(id)
            );
            CREATE TABLE IF NOT EXISTS maintenance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled',
                cost_vnd REAL NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                scheduled_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
            );
            """
        )
        self._conn.commit()

    def _seed_if_empty(self) -> None:
        count = self._conn.execute("SELECT COUNT(*) AS c FROM vehicles").fetchone()["c"]
        if count:
            return
        now = _now()
        self._conn.executemany(
            """
            INSERT INTO vehicles
            (plate_number, vehicle_type, capacity_tons, status, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("51C-12345", "xe tải", 15.0, "active", "Chở cám xuất kho", now, now),
                (
                    "51C-67890",
                    "xe container",
                    20.0,
                    "maintenance",
                    "Đang bảo dưỡng định kỳ",
                    now,
                    now,
                ),
                ("60C-11111", "xe tải", 10.0, "active", "Tuyến Đồng Nai", now, now),
            ],
        )
        self._conn.executemany(
            """
            INSERT INTO drivers
            (full_name, phone, license_number, active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                ("Nguyễn Văn An", "0901000001", "B2-123456", 1, now, now),
                ("Trần Minh Bảo", "0901000002", "C-654321", 1, now, now),
                ("Lê Thị Cuc", "0901000003", "B2-999000", 0, now, now),
            ],
        )
        self._conn.executemany(
            """
            INSERT INTO trips
            (vehicle_id, driver_id, destination, cargo, status, scheduled_at, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (1, 1, "Đại lý Bình Dương", "cám lợn", "planned", now, "", now, now),
                (
                    3,
                    2,
                    "Trại heo Long An",
                    "cám lợn",
                    "in_progress",
                    now,
                    "Giao buổi sáng",
                    now,
                    now,
                ),
                (1, 2, "Kho nội bộ", "cám lợn", "done", now, "", now, now),
            ],
        )
        self._conn.executemany(
            """
            INSERT INTO maintenance
            (vehicle_id, title, status, cost_vnd, notes, scheduled_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (2, "Thay nhớt + lọc gió", "in_progress", 2500000, "", now, now, now),
                (1, "Kiểm tra phanh", "scheduled", 0, "Định kỳ 10.000 km", now, now, now),
            ],
        )
        self._conn.commit()

    # --- helpers ---
    def _vehicle(self, row: sqlite3.Row) -> Vehicle:
        return Vehicle(
            id=row["id"],
            plate_number=row["plate_number"],
            vehicle_type=row["vehicle_type"],
            capacity_tons=float(row["capacity_tons"]),
            status=row["status"],
            notes=row["notes"],
            created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
            updated_at=_parse_dt(row["updated_at"]) or datetime.now(UTC),
        )

    def _driver(self, row: sqlite3.Row) -> Driver:
        return Driver(
            id=row["id"],
            full_name=row["full_name"],
            phone=row["phone"],
            license_number=row["license_number"],
            active=bool(row["active"]),
            created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
            updated_at=_parse_dt(row["updated_at"]) or datetime.now(UTC),
        )

    def _trip(self, row: sqlite3.Row) -> Trip:
        return Trip(
            id=row["id"],
            vehicle_id=row["vehicle_id"],
            driver_id=row["driver_id"],
            destination=row["destination"],
            cargo=row["cargo"],
            status=row["status"],
            scheduled_at=_parse_dt(row["scheduled_at"]),
            notes=row["notes"],
            created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
            updated_at=_parse_dt(row["updated_at"]) or datetime.now(UTC),
        )

    def _maint(self, row: sqlite3.Row) -> MaintenanceRecord:
        return MaintenanceRecord(
            id=row["id"],
            vehicle_id=row["vehicle_id"],
            title=row["title"],
            status=row["status"],
            cost_vnd=float(row["cost_vnd"]),
            notes=row["notes"],
            scheduled_at=_parse_dt(row["scheduled_at"]),
            created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
            updated_at=_parse_dt(row["updated_at"]) or datetime.now(UTC),
        )

    # --- Vehicles ---
    def list_vehicles(self, status: str | None = None, limit: int = 50) -> list[Vehicle]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM vehicles WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM vehicles ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._vehicle(r) for r in rows]

    def search_vehicles(self, query: str, limit: int = 50) -> list[Vehicle]:
        q = f"%{query}%"
        rows = self._conn.execute(
            """
            SELECT * FROM vehicles
            WHERE plate_number LIKE ? OR vehicle_type LIKE ? OR notes LIKE ?
            ORDER BY id DESC LIMIT ?
            """,
            (q, q, q, limit),
        ).fetchall()
        return [self._vehicle(r) for r in rows]

    def get_vehicle(self, vehicle_id: int) -> Vehicle | None:
        row = self._conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        return self._vehicle(row) if row else None

    def create_vehicle(self, data: VehicleCreate) -> Vehicle:
        now = _now()
        cur = self._conn.execute(
            """
            INSERT INTO vehicles
            (plate_number, vehicle_type, capacity_tons, status, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.plate_number,
                data.vehicle_type,
                data.capacity_tons,
                data.status,
                data.notes,
                now,
                now,
            ),
        )
        self._conn.commit()
        new_id = cur.lastrowid
        assert new_id is not None
        vehicle = self.get_vehicle(int(new_id))
        assert vehicle is not None
        return vehicle

    def update_vehicle(self, vehicle_id: int, data: VehicleUpdate) -> Vehicle | None:
        current = self.get_vehicle(vehicle_id)
        if current is None:
            return None
        payload = current.model_copy(update=data.model_dump(exclude_unset=True))
        self._conn.execute(
            """
            UPDATE vehicles SET plate_number=?, vehicle_type=?, capacity_tons=?,
            status=?, notes=?, updated_at=? WHERE id=?
            """,
            (
                payload.plate_number,
                payload.vehicle_type,
                payload.capacity_tons,
                payload.status,
                payload.notes,
                _now(),
                vehicle_id,
            ),
        )
        self._conn.commit()
        return self.get_vehicle(vehicle_id)

    # --- Drivers ---
    def list_drivers(self, active: bool | None = None, limit: int = 50) -> list[Driver]:
        if active is None:
            rows = self._conn.execute(
                "SELECT * FROM drivers ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM drivers WHERE active = ? ORDER BY id DESC LIMIT ?",
                (1 if active else 0, limit),
            ).fetchall()
        return [self._driver(r) for r in rows]

    def search_drivers(self, query: str, limit: int = 50) -> list[Driver]:
        q = f"%{query}%"
        rows = self._conn.execute(
            """
            SELECT * FROM drivers
            WHERE full_name LIKE ? OR phone LIKE ? OR license_number LIKE ?
            ORDER BY id DESC LIMIT ?
            """,
            (q, q, q, limit),
        ).fetchall()
        return [self._driver(r) for r in rows]

    def get_driver(self, driver_id: int) -> Driver | None:
        row = self._conn.execute("SELECT * FROM drivers WHERE id = ?", (driver_id,)).fetchone()
        return self._driver(row) if row else None

    def create_driver(self, data: DriverCreate) -> Driver:
        now = _now()
        cur = self._conn.execute(
            """
            INSERT INTO drivers
            (full_name, phone, license_number, active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (data.full_name, data.phone, data.license_number, 1 if data.active else 0, now, now),
        )
        self._conn.commit()
        new_id = cur.lastrowid
        assert new_id is not None
        driver = self.get_driver(int(new_id))
        assert driver is not None
        return driver

    def update_driver(self, driver_id: int, data: DriverUpdate) -> Driver | None:
        current = self.get_driver(driver_id)
        if current is None:
            return None
        payload = current.model_copy(update=data.model_dump(exclude_unset=True))
        self._conn.execute(
            """
            UPDATE drivers SET full_name=?, phone=?, license_number=?, active=?, updated_at=?
            WHERE id=?
            """,
            (
                payload.full_name,
                payload.phone,
                payload.license_number,
                1 if payload.active else 0,
                _now(),
                driver_id,
            ),
        )
        self._conn.commit()
        return self.get_driver(driver_id)

    # --- Trips ---
    def list_trips(self, status: str | None = None, limit: int = 50) -> list[Trip]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM trips WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM trips ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._trip(r) for r in rows]

    def search_trips(self, query: str, limit: int = 50) -> list[Trip]:
        q = f"%{query}%"
        rows = self._conn.execute(
            """
            SELECT * FROM trips
            WHERE destination LIKE ? OR cargo LIKE ? OR notes LIKE ?
            ORDER BY id DESC LIMIT ?
            """,
            (q, q, q, limit),
        ).fetchall()
        return [self._trip(r) for r in rows]

    def get_trip(self, trip_id: int) -> Trip | None:
        row = self._conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        return self._trip(row) if row else None

    def create_trip(self, data: TripCreate) -> Trip:
        now = _now()
        cur = self._conn.execute(
            """
            INSERT INTO trips
            (vehicle_id, driver_id, destination, cargo, status, scheduled_at, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.vehicle_id,
                data.driver_id,
                data.destination,
                data.cargo,
                data.status,
                data.scheduled_at.isoformat() if data.scheduled_at else None,
                data.notes,
                now,
                now,
            ),
        )
        self._conn.commit()
        new_id = cur.lastrowid
        assert new_id is not None
        trip = self.get_trip(int(new_id))
        assert trip is not None
        return trip

    def update_trip(self, trip_id: int, data: TripUpdate) -> Trip | None:
        current = self.get_trip(trip_id)
        if current is None:
            return None
        updates: dict[str, Any] = data.model_dump(exclude_unset=True)
        payload = current.model_copy(update=updates)
        self._conn.execute(
            """
            UPDATE trips SET vehicle_id=?, driver_id=?, destination=?, cargo=?,
            status=?, scheduled_at=?, notes=?, updated_at=? WHERE id=?
            """,
            (
                payload.vehicle_id,
                payload.driver_id,
                payload.destination,
                payload.cargo,
                payload.status,
                payload.scheduled_at.isoformat() if payload.scheduled_at else None,
                payload.notes,
                _now(),
                trip_id,
            ),
        )
        self._conn.commit()
        return self.get_trip(trip_id)

    # --- Maintenance ---
    def list_maintenance(
        self,
        vehicle_id: int | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[MaintenanceRecord]:
        sql = "SELECT * FROM maintenance WHERE 1=1"
        params: list[Any] = []
        if vehicle_id is not None:
            sql += " AND vehicle_id = ?"
            params.append(vehicle_id)
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._maint(r) for r in rows]

    def get_maintenance(self, record_id: int) -> MaintenanceRecord | None:
        row = self._conn.execute("SELECT * FROM maintenance WHERE id = ?", (record_id,)).fetchone()
        return self._maint(row) if row else None

    def create_maintenance(self, data: MaintenanceCreate) -> MaintenanceRecord:
        now = _now()
        cur = self._conn.execute(
            """
            INSERT INTO maintenance
            (vehicle_id, title, status, cost_vnd, notes, scheduled_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.vehicle_id,
                data.title,
                data.status,
                data.cost_vnd,
                data.notes,
                data.scheduled_at.isoformat() if data.scheduled_at else None,
                now,
                now,
            ),
        )
        self._conn.commit()
        new_id = cur.lastrowid
        assert new_id is not None
        record = self.get_maintenance(int(new_id))
        assert record is not None
        return record

    def update_maintenance(
        self, record_id: int, data: MaintenanceUpdate
    ) -> MaintenanceRecord | None:
        current = self.get_maintenance(record_id)
        if current is None:
            return None
        payload = current.model_copy(update=data.model_dump(exclude_unset=True))
        self._conn.execute(
            """
            UPDATE maintenance SET title=?, status=?, cost_vnd=?, notes=?,
            scheduled_at=?, updated_at=? WHERE id=?
            """,
            (
                payload.title,
                payload.status,
                payload.cost_vnd,
                payload.notes,
                payload.scheduled_at.isoformat() if payload.scheduled_at else None,
                _now(),
                record_id,
            ),
        )
        self._conn.commit()
        return self.get_maintenance(record_id)
