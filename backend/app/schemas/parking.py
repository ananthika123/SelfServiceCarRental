"""Schemas for Parking Bays and Fleet Readiness approval."""

from typing import Literal

from pydantic import BaseModel, Field


class ParkingBayCreate(BaseModel):
    hub: str = Field(..., min_length=2, max_length=120)
    bay_code: str = Field(..., min_length=2, max_length=32)
    level: str = Field(default="Level 1", max_length=40)
    ev_charger: bool = False


class ParkingBayResponse(BaseModel):
    id: str
    hub: str
    bay_code: str
    level: str
    ev_charger: bool = False
    status: str = "Available"
    assigned_vehicle_id: str | None = None
    vehicle_name: str | None = None


class VehicleReadinessRequest(BaseModel):
    decision: Literal["approve_ready", "mark_maintenance"]
    reason: str = Field(default="Fleet Manager inspection sign-off", max_length=300)
