"""Parking bays and Fleet Manager readiness routes."""

from fastapi import APIRouter, Depends, Query

from app.core.security import AuthenticatedContext, require_fleet_manager
from app.schemas.parking import ParkingBayCreate, ParkingBayResponse, VehicleReadinessRequest
from app.services.parking_service import (
    create_parking_bay,
    list_parking_bays,
    update_vehicle_readiness,
)

router = APIRouter(tags=["Parking & Fleet Readiness"])


@router.get("/parking/bays", response_model=list[ParkingBayResponse])
def get_parking_bays(
    hub: str | None = Query(default=None),
) -> list[ParkingBayResponse]:
    """List airport/downtown parking bays and currently parked fleet vehicles."""
    return list_parking_bays(hub=hub)


@router.post("/parking/bays", response_model=ParkingBayResponse, status_code=201)
def post_parking_bay(
    payload: ParkingBayCreate,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> ParkingBayResponse:
    """Admin/Fleet Manager: register a parking bay."""
    return create_parking_bay(ctx, payload)


@router.post("/vehicles/{vehicle_id}/readiness")
def post_vehicle_readiness(
    vehicle_id: str,
    payload: VehicleReadinessRequest,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> dict:
    """Fleet Manager / Admin: approve vehicle readiness or hold vehicle in Maintenance."""
    return update_vehicle_readiness(ctx, vehicle_id, payload)
