"""Parking bay catalog and Fleet Manager readiness workflow."""

from datetime import datetime, timezone
from threading import Lock
import uuid

from fastapi import HTTPException, status

from app.core.security import AuthenticatedContext
from app.schemas.parking import ParkingBayCreate, ParkingBayResponse, VehicleReadinessRequest
from app.services.cache_service import cache_service
from app.services.event_service import event_service
from app.services.vehicle_service import VEHICLE_CACHE_PREFIX, list_vehicles

_BAY_LOCK = Lock()
_DEFAULT_BAYS: list[dict] = [
    {"id": "bay-t1-14", "hub": "Terminal A · Bay 14", "bay_code": "A-14", "level": "Terminal A Ground", "ev_charger": False, "status": "Occupied"},
    {"id": "bay-t2-04", "hub": "Terminal B · EV Zone 04", "bay_code": "EV-04", "level": "Terminal B Level 1", "ev_charger": True, "status": "Occupied"},
    {"id": "bay-dt-02", "hub": "Downtown Hub · Level 2", "bay_code": "D-02", "level": "Level 2", "ev_charger": True, "status": "Occupied"},
    {"id": "bay-cc-03", "hub": "City Center · Bay 03", "bay_code": "C-03", "level": "Main Deck", "ev_charger": False, "status": "Available"},
    {"id": "bay-vip-01", "hub": "VIP Lounge · Bay 01", "bay_code": "V-01", "level": "VIP Express", "ev_charger": True, "status": "Available"},
]


def list_parking_bays(hub: str | None = None) -> list[ParkingBayResponse]:
    """List parking bays enriched with live vehicle assignments where hub strings align."""
    fleet = list_vehicles(available_only=False).items
    by_hub = {v.hub: v for v in fleet}
    with _BAY_LOCK:
        bays = [dict(b) for b in _DEFAULT_BAYS]

    out: list[ParkingBayResponse] = []
    for bay in bays:
        if hub and hub.strip().lower() not in bay["hub"].lower():
            continue
        matched = by_hub.get(bay["hub"])
        out.append(
            ParkingBayResponse(
                id=bay["id"],
                hub=bay["hub"],
                bay_code=bay["bay_code"],
                level=bay["level"],
                ev_charger=bay["ev_charger"],
                status="Occupied" if matched else bay["status"],
                assigned_vehicle_id=matched.id if matched else None,
                vehicle_name=matched.name if matched else None,
            )
        )
    return out


def create_parking_bay(
    ctx: AuthenticatedContext, payload: ParkingBayCreate
) -> ParkingBayResponse:
    bay = {
        "id": f"bay-{uuid.uuid4().hex[:8]}",
        "hub": payload.hub.strip(),
        "bay_code": payload.bay_code.strip().upper(),
        "level": payload.level.strip(),
        "ev_charger": payload.ev_charger,
        "status": "Available",
    }
    try:
        ctx.supabase.table("parking_bays").insert(
            {
                "hub": bay["hub"],
                "bay_code": bay["bay_code"],
                "level": bay["level"],
                "ev_charger": bay["ev_charger"],
                "status": "Available",
            }
        ).execute()
    except Exception:
        pass

    with _BAY_LOCK:
        _DEFAULT_BAYS.append(bay)
    return ParkingBayResponse(**bay)


def update_vehicle_readiness(
    ctx: AuthenticatedContext, vehicle_id: str, payload: VehicleReadinessRequest
) -> dict:
    """Fleet Manager / Admin readiness gate: damaged or flagged vehicles remain unavailable until cleared."""
    next_status = "Available" if payload.decision == "approve_ready" else "Maintenance"
    next_avail = payload.decision == "approve_ready"

    res = (
        ctx.supabase.table("vehicles")
        .update({"status": next_status, "is_available": next_avail})
        .eq("id", vehicle_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found or readiness update denied.",
        )

    try:
        ctx.supabase.table("maintenance_records").insert(
            {
                "vehicle_id": vehicle_id,
                "reported_by": ctx.user.id,
                "reason": payload.reason,
                "status": "Resolved" if next_avail else "Open",
                "approved_by": ctx.user.id if next_avail else None,
                "resolved_at": datetime.now(timezone.utc).isoformat() if next_avail else None,
            }
        ).execute()
    except Exception:
        pass

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    event_service.publish(
        "VehicleAvailabilityChanged",
        {
            "vehicle_id": vehicle_id,
            "new_status": next_status,
            "approved_by": ctx.user.id,
            "reason": payload.reason,
        },
    )
    return {
        "vehicle_id": vehicle_id,
        "status": next_status,
        "is_available": next_avail,
        "decision": payload.decision,
        "reason": payload.reason,
        "approved_by": ctx.user.full_name,
    }
