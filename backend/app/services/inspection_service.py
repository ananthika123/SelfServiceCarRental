"""Pickup & Return Inspection service with baseline comparison and fee calculations."""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.core.pricing import (
    EXTRA_KM_RATE_INR,
    FUEL_TOLERANCE_PCT as _FUEL_TOLERANCE_PCT,
    INCLUDED_KM_PER_DAY as _INCLUDED_KM_PER_DAY,
    PLATFORM_SERVICE_FEE_INR,
    REFUEL_RATE_PER_PCT_INR,
)
from app.core.security import AuthenticatedContext
from app.schemas.inspections import (
    BaselineComparison,
    InspectionActionResponse,
    PhotoReference,
    PickupInspectionSubmit,
    ReturnChargeEstimate,
    ReturnInspectionSubmit,
)
from app.services.booking_service import get_booking
from app.services.cache_service import cache_service
from app.services.event_service import event_service
from app.services.mongo_service import mongo_service
from app.services.vehicle_service import VEHICLE_CACHE_PREFIX

logger = logging.getLogger("fleetpass.inspections")

INCLUDED_KM_PER_DAY = _INCLUDED_KM_PER_DAY
EXTRA_KM_RATE = EXTRA_KM_RATE_INR
FUEL_TOLERANCE_PCT = _FUEL_TOLERANCE_PCT
REFUEL_RATE_PER_PCT = REFUEL_RATE_PER_PCT_INR
PLATFORM_SERVICE_FEE = PLATFORM_SERVICE_FEE_INR


def compute_return_charges(
    *,
    days: int,
    daily_rate: float,
    pickup_odometer_km: int,
    return_odometer_km: int,
    pickup_fuel_level: int,
    return_fuel_level: int,
    authorized_damage_charge: float = 0.0,
) -> ReturnChargeEstimate:
    distance_driven_km = max(0, return_odometer_km - pickup_odometer_km)
    included_km = max(1, days) * INCLUDED_KM_PER_DAY
    extra_km = max(0, distance_driven_km - included_km)
    extra_mileage_fee = round(extra_km * EXTRA_KM_RATE, 2)

    fuel_diff = max(0, pickup_fuel_level - return_fuel_level)
    refuel_fee = (
        round(fuel_diff * REFUEL_RATE_PER_PCT, 2)
        if fuel_diff > FUEL_TOLERANCE_PCT
        else 0.0
    )

    base_rental_fee = round(max(1, days) * daily_rate, 2)
    # Damage fees are NEVER auto-charged without authorized admin review
    damage_assessment_fee = round(max(0.0, authorized_damage_charge), 2)
    total_amount = round(
        base_rental_fee
        + extra_mileage_fee
        + refuel_fee
        + damage_assessment_fee
        + PLATFORM_SERVICE_FEE,
        2,
    )

    return ReturnChargeEstimate(
        base_rental_fee=base_rental_fee,
        distance_driven_km=distance_driven_km,
        included_km=included_km,
        extra_km=extra_km,
        extra_mileage_fee=extra_mileage_fee,
        fuel_difference_pct=fuel_diff,
        refuel_fee=refuel_fee,
        damage_assessment_fee=damage_assessment_fee,
        service_fee=PLATFORM_SERVICE_FEE,
        total_amount=total_amount,
    )


def submit_pickup_inspection(
    ctx: AuthenticatedContext, booking_id: str, payload: PickupInspectionSubmit
) -> InspectionActionResponse:
    """Persist pickup 4-side inspection + odometer/fuel baseline and confirm pickup."""
    booking = get_booking(ctx, booking_id)
    if booking.status == "Active" and booking.pickup_inspection:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pickup inspection has already been completed for this booking.",
        )
    if booking.status != "Reserved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Pickup inspection requires a confirmed reservation (current status: {booking.status}).",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    inspection_record = {
        "submitted_at": now_iso,
        "odometer_km": payload.odometer_km,
        "fuel_level": payload.fuel_level,
        "notes": payload.notes.strip(),
        "damage_reported": payload.damage_reported,
        "photos": {k: v.model_dump() for k, v in payload.photos.items()},
    }

    res_data = None
    used_rpc = False
    if hasattr(ctx.supabase, "rpc"):
        try:
            rpc_res = ctx.supabase.rpc(
                "submit_pickup_inspection",
                {"p_booking_id": booking.id, "p_inspection": inspection_record},
            ).execute()
            if rpc_res.data:
                res_data = rpc_res.data
                used_rpc = True
        except Exception as exc:
            msg = str(exc).lower()
            if "pgrst202" not in msg and "could not find the function" not in msg and "42883" not in msg:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Pickup inspection failed: {exc}",
                ) from exc

    if res_data is None:
        res = (
            ctx.supabase.table("bookings")
            .update({"status": "Active", "pickup_inspection": inspection_record})
            .eq("id", booking.id)
            .execute()
        )
        res_data = res.data

    row = res_data[0] if isinstance(res_data, list) and res_data else res_data
    if not isinstance(row, dict) or not row.get("id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not save pickup inspection.",
        )

    if not used_rpc:
        # Best-effort vehicle telemetry update (admin RLS may govern public.vehicles)
        try:
            ctx.supabase.table("vehicles").update(
                {
                    "status": "Active",
                    "odometer_km": payload.odometer_km,
                    "fuel_level": payload.fuel_level,
                }
            ).eq("id", booking.vehicle_id).execute()
        except Exception as exc:
            logger.info("Vehicle telemetry update skipped under RLS: %s", type(exc).__name__)

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    mongo_service.record_inspection_document(
        {
            "stage": "pickup",
            "booking_id": booking.id,
            "booking_code": booking.booking_code,
            "vehicle_id": booking.vehicle_id,
            "user_id": ctx.user.id,
            "inspection": inspection_record,
        }
    )
    event_service.publish(
        "inspection.pickup_submitted",
        {
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "odometer_km": payload.odometer_km,
            "fuel_level": payload.fuel_level,
        },
    )
    return InspectionActionResponse(
        booking_id=booking.id,
        booking_code=booking.booking_code,
        status="Active",
        submitted_at=now_iso,
    )


def submit_return_inspection(
    ctx: AuthenticatedContext, booking_id: str, payload: ReturnInspectionSubmit
) -> InspectionActionResponse:
    """Persist return inspection, compare with pickup baseline, and compute charges."""
    booking = get_booking(ctx, booking_id)
    if booking.status == "Completed":
        if booking.return_inspection:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Return inspection has already been completed for this booking. You can view your digital receipt.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Booking was already marked Completed before return inspection. Please contact support or an administrator.",
        )
    if booking.status == "Reserved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pickup inspection must be completed before starting return inspection.",
        )
    if booking.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cancelled bookings cannot undergo return inspection.",
        )
    if booking.status != "Active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Return inspection is only permitted for active rentals (current: {booking.status}).",
        )

    pickup = booking.pickup_inspection or {}
    pickup_odo = int(pickup.get("odometer_km") or 0)
    pickup_fuel = int(pickup.get("fuel_level") if pickup.get("fuel_level") is not None else 100)

    if payload.odometer_km < pickup_odo:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Return odometer ({payload.odometer_km} km) cannot be below pickup baseline ({pickup_odo} km).",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    return_record = {
        "submitted_at": now_iso,
        "odometer_km": payload.odometer_km,
        "fuel_level": payload.fuel_level,
        "notes": payload.notes.strip(),
        "damage_reported": payload.damage_reported,
        "damage_severity": payload.damage_severity,
        "photos": {k: v.model_dump() for k, v in payload.photos.items()},
    }

    res_data = None
    used_rpc = False
    if hasattr(ctx.supabase, "rpc"):
        try:
            rpc_res = ctx.supabase.rpc(
                "submit_return_inspection",
                {"p_booking_id": booking.id, "p_inspection": return_record},
            ).execute()
            if rpc_res.data:
                res_data = rpc_res.data
                used_rpc = True
        except Exception as exc:
            msg = str(exc).lower()
            if "pgrst202" not in msg and "could not find the function" not in msg and "42883" not in msg:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Return inspection failed: {exc}",
                ) from exc

    if res_data is None:
        res = (
            ctx.supabase.table("bookings")
            .update({"status": "Completed", "return_inspection": return_record})
            .eq("id", booking.id)
            .execute()
        )
        res_data = res.data

    row = res_data[0] if isinstance(res_data, list) and res_data else res_data
    if not isinstance(row, dict) or not row.get("id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not save return inspection.",
        )

    if not used_rpc:
        try:
            ctx.supabase.table("vehicles").update(
                {
                    "status": "Maintenance" if payload.damage_reported else "Available",
                    "odometer_km": payload.odometer_km,
                    "fuel_level": payload.fuel_level,
                }
            ).eq("id", booking.vehicle_id).execute()
        except Exception as exc:
            logger.info("Vehicle return telemetry update skipped under RLS: %s", type(exc).__name__)

    charges = compute_return_charges(
        days=booking.days,
        daily_rate=booking.daily_rate,
        pickup_odometer_km=pickup_odo,
        return_odometer_km=payload.odometer_km,
        pickup_fuel_level=pickup_fuel,
        return_fuel_level=payload.fuel_level,
        authorized_damage_charge=0.0,
    )

    pickup_photos_raw = pickup.get("photos") or {}
    pickup_photos = {
        side: PhotoReference(**ref)
        for side, ref in pickup_photos_raw.items()
        if isinstance(ref, dict)
    }

    comparison = BaselineComparison(
        pickup_odometer_km=pickup_odo,
        return_odometer_km=payload.odometer_km,
        distance_driven_km=charges.distance_driven_km,
        pickup_fuel_level=pickup_fuel,
        return_fuel_level=payload.fuel_level,
        fuel_difference_pct=charges.fuel_difference_pct,
        new_damage_reported=payload.damage_reported,
        damage_severity=payload.damage_severity,
        ai_comparison_configured=False,
        comparison_status=(
            "Pending Manual Review (Damage Reported)"
            if payload.damage_reported
            else "Pending Manual Review"
        ),
        pickup_photos=pickup_photos,
        return_photos=payload.photos,
    )

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    mongo_service.record_inspection_document(
        {
            "stage": "return",
            "booking_id": booking.id,
            "booking_code": booking.booking_code,
            "vehicle_id": booking.vehicle_id,
            "user_id": ctx.user.id,
            "inspection": return_record,
            "charges": charges.model_dump(),
        }
    )
    event_service.publish(
        "inspection.return_submitted",
        {
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "user_id": booking.user_id,
            "damage_reported": payload.damage_reported,
            "total_amount": charges.total_amount,
        },
    )
    if payload.damage_reported:
        event_service.publish(
            "damage.detected",
            {
                "booking_id": booking.id,
                "vehicle_id": booking.vehicle_id,
                "user_id": booking.user_id,
                "source": "customer_return_inspection",
                "damage_severity": payload.damage_severity,
                "summary": payload.notes.strip() or f"Customer reported {payload.damage_severity} damage at return.",
            },
        )
    event_service.publish(
        "vehicle.returned",
        {
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "user_id": booking.user_id,
            "odometer_km": payload.odometer_km,
            "fuel_level": payload.fuel_level,
        },
    )
    try:
        from app.services.ai_inspection_service import run_ai_inspection_orchestrator

        ai_report = run_ai_inspection_orchestrator(ctx, booking.id)
        if any(s.opencv_executed for s in ai_report.sides):
            comparison.ai_comparison_configured = True
            comparison.ai_mismatch_detected = ai_report.mismatch_detected
            comparison.ai_risk_level = ai_report.overall_risk
            comparison.ai_summary = ai_report.summary
            comparison.comparison_status = (
                f"Photo Mismatch Flagged ({', '.join(ai_report.mismatch_sides)}) · Pending Manual Review"
                if ai_report.mismatch_detected
                else f"Visual Difference Assessment ({ai_report.overall_risk.upper()}) · Pending Manual Review"
            )
    except Exception as exc:
        logger.info("AI comparison orchestrator deferred: %s", type(exc).__name__)

    return InspectionActionResponse(
        booking_id=booking.id,
        booking_code=booking.booking_code,
        status="Completed",
        submitted_at=now_iso,
        comparison=comparison,
        charges=charges,
    )
