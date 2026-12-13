"""Digital Car Unlock & Simulated Smart-Lock endpoints."""

from fastapi import APIRouter, Body, Depends, Query

from app.core.security import AuthenticatedContext, require_customer, require_fleet_manager
from app.schemas.digital_key import (
    DigitalKeyOverrideRequest,
    DigitalKeyTokenResponse,
    DigitalUnlockExecuteRequest,
    DigitalUnlockResultResponse,
    VehicleLockStatusResponse,
    VehicleUnlockRequest,
    VehicleUnlockResponse,
)
from app.services.digital_key_service import (
    execute_digital_unlock,
    get_unlock_command_history,
    get_vehicle_lock_status,
    list_all_unlock_events,
    manual_override_unlock,
    request_digital_key,
    unlock_vehicle_by_id,
)

router = APIRouter(prefix="/digital-keys", tags=["Digital Key"])
vehicle_unlock_router = APIRouter(prefix="/api/vehicles", tags=["Mobile Car Unlock"])


@vehicle_unlock_router.post("/{vehicle_id}/unlock", response_model=VehicleUnlockResponse)
def post_unlock_vehicle(
    vehicle_id: str,
    payload: VehicleUnlockRequest | None = Body(default=None),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> VehicleUnlockResponse:
    """Authenticate customer, verify active booking & pickup window, and run simulated smart-lock unlock."""
    return unlock_vehicle_by_id(ctx, vehicle_id, payload)


@vehicle_unlock_router.get("/{vehicle_id}/lock-status", response_model=VehicleLockStatusResponse)
def get_vehicle_lock_status_route(
    vehicle_id: str,
    booking_id: str | None = Query(default=None),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> VehicleLockStatusResponse:
    """Return current vehicle lock status, unlock eligibility, and unlock history."""
    return get_vehicle_lock_status(ctx, vehicle_id, booking_id=booking_id)


@router.post("/{booking_id}/request", response_model=DigitalKeyTokenResponse)
def post_request_key(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> DigitalKeyTokenResponse:
    """Issue a short-lived, single-use digital unlock token for the caller's booking."""
    return request_digital_key(ctx, booking_id)


@router.post("/{booking_id}/unlock", response_model=DigitalUnlockResultResponse)
def post_execute_unlock(
    booking_id: str,
    payload: DigitalUnlockExecuteRequest,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> DigitalUnlockResultResponse:
    """Validate token and execute simulated vehicle unlock."""
    return execute_digital_unlock(ctx, booking_id, payload)


@router.post("/{booking_id}/override")
def post_manual_override(
    booking_id: str,
    payload: DigitalKeyOverrideRequest,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> dict:
    """Fleet Manager / Admin: record manual unlock override if smart-lock fails."""
    return manual_override_unlock(ctx, booking_id, payload)


@router.get("/audit/logs")
def get_all_unlock_audit_logs(
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> dict:
    """Admin / Fleet Manager: retrieve all recorded vehicle unlock attempts and outcomes."""
    return {
        "adapter_mode": "simulated_smart_lock",
        "items": list_all_unlock_events(ctx),
    }


@router.get("/{booking_id}/status")
def get_key_status(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> dict:
    """Return unlock command log and manual override history for a booking."""
    logs = get_unlock_command_history(ctx, booking_id)
    return {"booking_id": booking_id, "adapter_mode": "simulated_smart_lock", "commands": logs}
