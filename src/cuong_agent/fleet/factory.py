"""Factory SQLite fleet — chỉ dùng cho offline/demo fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

from cuong_agent.fleet.repository import FleetRepository
from cuong_agent.fleet.sqlite_repo import SqliteFleetRepository


class FleetSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    fleet_backend: Literal["sqlite"] = "sqlite"
    fleet_sqlite_path: Path = Path("data/fleet.sqlite")


def build_fleet_repository(settings: FleetSettings | None = None) -> FleetRepository:
    cfg = settings or FleetSettings()
    return SqliteFleetRepository(cfg.fleet_sqlite_path)
