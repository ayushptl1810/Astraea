"""Pydantic request and response contracts for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PipelineRunRequest(BaseModel):
    """Controls which pipeline stages a background job executes."""

    model_config = ConfigDict(extra="forbid")

    run_stage1: bool | None = None
    run_stage2: bool = True
    run_stage3: bool = True
    run_usps: bool = True
    forecast_mode: Literal["auto", "forecast", "reanalysis-backtest"] = "auto"
    device: Literal["cpu", "cuda"] = "cpu"
    constant_current: tuple[float, float] | None = None
    constant_wind: tuple[float, float] | None = None
    is_synthetic: bool = False


class IncidentResponse(BaseModel):
    incident_id: str
    status: str
    stages: dict[str, str]
    artifacts: list[str]
    created_at: datetime
    updated_at: datetime
    error: str | None = None


class TacticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wind_speed_ms: float = Field(ge=0)
    wave_height_m: float = Field(ge=0)
    current_speed_ms: float = Field(ge=0)
    oil_viscosity_cst: float | None = Field(default=None, ge=0)


class PriorityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    geometry: dict[str, Any] | None = None
    bbox: tuple[float, float, float, float] | None = None

    @field_validator("bbox")
    @classmethod
    def validate_bbox(cls, value):
        if value is None:
            return value
        min_lon, min_lat, max_lon, max_lat = value
        if not min_lon < max_lon or not min_lat < max_lat:
            raise ValueError("bbox must be (min_lon, min_lat, max_lon, max_lat) with increasing bounds")
        return value
