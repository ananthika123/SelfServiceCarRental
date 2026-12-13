"""Receipt generation, deposit settlement, and download service."""

from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.core.pricing import DEFAULT_SECURITY_DEPOSIT_INR, PLATFORM_SERVICE_FEE_INR, format_inr
from app.core.security import AuthenticatedContext
from app.schemas.receipts import (
    ReceiptListResponse,
    ReceiptResponse,
    ReceiptReviewUpdate,
)
from app.services.booking_service import get_booking
from app.services.event_service import event_service
from app.services.inspection_service import compute_return_charges
from app.services.vehicle_service import get_vehicle_by_id

DEFAULT_SECURITY_DEPOSIT = DEFAULT_SECURITY_DEPOSIT_INR


def _normalize_receipt(
    row: dict, ctx: "AuthenticatedContext | None" = None
) -> ReceiptResponse:
    booking_id_str = str(row.get("booking_id"))
    linked_payment = None
    if ctx is not None:
        try:
            from app.services.payment_service import find_payment_for_booking

            linked_payment = find_payment_for_booking(ctx, booking_id_str)
        except Exception:
            linked_payment = None

    base_fee = float(row.get("base_rental_fee") or 0)
    extra_km_fee = float(row.get("extra_mileage_fee") or 0)
    refuel_fee = float(row.get("refuel_fee") or 0)
    damage_fee = float(row.get("damage_assessment_fee") or 0)
    service_fee = float(
        row.get("service_fee")
        if row.get("service_fee") is not None
        else PLATFORM_SERVICE_FEE_INR
    )
    computed_subtotal = round(
        base_fee + extra_km_fee + refuel_fee + damage_fee + service_fee, 2
    )
    subtotal_val = (
        float(row["subtotal_amount"])
        if row.get("subtotal_amount") is not None
        else computed_subtotal
    )
    payment_method = (
        linked_payment.payment_method
        if linked_payment is not None
        else (row.get("payment_method") or "Pay at Pickup")
    )
    payment_status = (
        linked_payment.payment_status
        if linked_payment is not None
        else (row.get("payment_status") or "Pending Settlement")
    )
    tx_ref = (
        linked_payment.transaction_reference
        if linked_payment is not None
        else row.get("transaction_reference")
    )

    return ReceiptResponse(
        id=str(row.get("id")),
        receipt_number=row.get("receipt_number") or str(row.get("id")),
        booking_id=booking_id_str,
        booking_code=row.get("booking_code"),
        user_id=str(row.get("user_id")),
        customer_name=row.get("customer_name"),
        customer_email=row.get("customer_email"),
        vehicle_name=row.get("vehicle_name"),
        vehicle_plate=row.get("vehicle_plate"),
        pickup_date=row.get("pickup_date"),
        return_date=row.get("return_date"),
        pickup_location=row.get("pickup_location"),
        return_location=row.get("return_location"),
        rental_days=int(row.get("rental_days") or 1),
        daily_rate=float(row.get("daily_rate") or 0),
        base_rental_fee=base_fee,
        distance_driven_km=int(row.get("distance_driven_km") or 0),
        included_km=int(row.get("included_km") or 200),
        extra_mileage_fee=extra_km_fee,
        fuel_difference_pct=int(row.get("fuel_difference_pct") or 0),
        refuel_fee=refuel_fee,
        damage_assessment_fee=damage_fee,
        service_fee=service_fee,
        subtotal_amount=round(subtotal_val, 2),
        tax_amount=float(row.get("tax_amount") or 0),
        security_deposit_amount=float(
            row.get("security_deposit_amount")
            if row.get("security_deposit_amount") is not None
            else DEFAULT_SECURITY_DEPOSIT
        ),
        security_deposit_status=row.get("security_deposit_status") or "Pending Release",
        total_amount=float(row.get("total_amount") or 0),
        payment_method=str(payment_method),
        payment_status=str(payment_status),
        transaction_reference=str(tx_ref) if tx_ref else None,
        review_status=row.get("review_status") or "Pending Review",
        issued_at=str(row.get("issued_at")) if row.get("issued_at") else None,
    )


def generate_receipt_for_booking(
    ctx: AuthenticatedContext, booking_id: str
) -> ReceiptResponse:
    """Generate and persist an itemized receipt for a completed return inspection."""
    booking = get_booking(ctx, booking_id)

    existing = (
        ctx.supabase.table("receipts")
        .select("*")
        .eq("booking_id", booking.id)
        .limit(1)
        .execute()
    )
    if existing.data:
        return _normalize_receipt(existing.data[0], ctx)

    if booking.status != "Completed" or not booking.return_inspection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Receipt can only be generated after return inspection is completed.",
        )

    vehicle_name = None
    vehicle_plate = None
    try:
        vehicle = get_vehicle_by_id(booking.vehicle_id)
        vehicle_name = vehicle.name
        vehicle_plate = vehicle.plate
    except Exception:
        pass

    pickup = booking.pickup_inspection or {}
    ret = booking.return_inspection or {}
    pickup_odo = int(pickup.get("odometer_km") or 0)
    pickup_fuel = int(
        pickup.get("fuel_level") if pickup.get("fuel_level") is not None else 100
    )
    ret_odo = int(ret.get("odometer_km") or pickup_odo)
    ret_fuel = int(
        ret.get("fuel_level") if ret.get("fuel_level") is not None else pickup_fuel
    )
    damage_reported = bool(ret.get("damage_reported"))

    # Damage charges remain 0.00 until explicitly assessed by authorized admin review
    charges = compute_return_charges(
        days=booking.days,
        daily_rate=booking.daily_rate,
        pickup_odometer_km=pickup_odo,
        return_odometer_km=ret_odo,
        pickup_fuel_level=pickup_fuel,
        return_fuel_level=ret_fuel,
        authorized_damage_charge=0.0,
    )

    # Security rule: never mark deposit Released, payment Paid, or review Approved
    # merely upon receipt generation. Wait for authorized review/payment settlement.
    deposit_status = "Hold Pending Review" if damage_reported else "Pending Release"
    review_status = "Flagged" if damage_reported else "Pending Review"
    suffix = booking.booking_code.replace("BK-", "")
    receipt_number = f"RCP-{suffix}"

    tax_amount = round(booking.tax_amount or 0.0, 2)
    grand_total = round(charges.total_amount + tax_amount, 2)
    linked_payment = None
    try:
        from app.services.payment_service import find_payment_for_booking

        linked_payment = find_payment_for_booking(ctx, booking.id)
    except Exception:
        linked_payment = None

    effective_payment_status = (
        linked_payment.payment_status if linked_payment is not None else "Pending Settlement"
    )
    insert_payload = {
        "receipt_number": receipt_number,
        "booking_id": booking.id,
        "booking_code": booking.booking_code,
        "user_id": booking.user_id,
        "customer_name": booking.customer_name,
        "customer_email": booking.customer_email,
        "vehicle_name": vehicle_name,
        "vehicle_plate": vehicle_plate,
        "pickup_date": booking.pickup_date,
        "return_date": booking.return_date,
        "pickup_location": booking.pickup_location,
        "return_location": booking.return_location,
        "rental_days": booking.days,
        "daily_rate": booking.daily_rate,
        "base_rental_fee": charges.base_rental_fee,
        "distance_driven_km": charges.distance_driven_km,
        "included_km": charges.included_km,
        "extra_mileage_fee": charges.extra_mileage_fee,
        "fuel_difference_pct": charges.fuel_difference_pct,
        "refuel_fee": charges.refuel_fee,
        "damage_assessment_fee": charges.damage_assessment_fee,
        "service_fee": charges.service_fee,
        "security_deposit_amount": booking.security_deposit_amount,
        "security_deposit_status": deposit_status,
        "total_amount": grand_total,
        "payment_status": effective_payment_status,
        "review_status": review_status,
        "issued_at": datetime.now(timezone.utc).isoformat(),
    }
    optional_payload = {
        "subtotal_amount": round(charges.total_amount, 2),
        "tax_amount": tax_amount,
        "payment_method": (
            linked_payment.payment_method
            if linked_payment is not None
            else booking.payment_method
        ),
        "transaction_reference": (
            linked_payment.transaction_reference
            if linked_payment is not None
            else booking.transaction_reference
        ),
    }

    # Prefer trusted PostgreSQL RPC `generate_booking_receipt` if available
    try:
        rpc_res = ctx.supabase.rpc(
            "generate_booking_receipt", {"p_booking_id": booking.id}
        ).execute()
        if rpc_res.data:
            row = rpc_res.data[0] if isinstance(rpc_res.data, list) else rpc_res.data
            if isinstance(row, dict) and row.get("id"):
                receipt = _normalize_receipt(row, ctx)
                event_service.publish(
                    "receipt.generated",
                    {
                        "receipt_id": receipt.id,
                        "booking_id": receipt.booking_id,
                        "total_amount": receipt.total_amount,
                        "security_deposit_status": receipt.security_deposit_status,
                    },
                )
                return receipt
    except Exception:
        pass

    try:
        res = ctx.supabase.table("receipts").insert({**insert_payload, **optional_payload}).execute()
    except Exception as exc:
        msg = str(exc).lower()
        if "pgrst204" in msg or "42703" in msg or "column" in msg:
            res = ctx.supabase.table("receipts").insert(insert_payload).execute()
        else:
            raise
    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Receipt persistence rejected by RLS policy.",
        )
    receipt = _normalize_receipt(res.data[0], ctx)
    event_service.publish(
        "receipt.generated",
        {
            "receipt_id": receipt.id,
            "booking_id": receipt.booking_id,
            "total_amount": receipt.total_amount,
            "security_deposit_status": receipt.security_deposit_status,
        },
    )
    return receipt


def get_receipt_for_booking(
    ctx: AuthenticatedContext, booking_id: str
) -> ReceiptResponse:
    """Retrieve receipt for a booking owned by the caller (or admin)."""
    booking = get_booking(ctx, booking_id)
    try:
        res = (
            ctx.supabase.table("receipts")
            .select("*")
            .eq("booking_id", booking.id)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Unable to load receipt from database: {exc}",
        ) from exc
    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Receipt not found for this booking.",
        )
    return _normalize_receipt(res.data[0], ctx)


def list_receipts(ctx: AuthenticatedContext) -> ReceiptListResponse:
    """List receipts scoped to the caller (or all receipts for admin)."""
    query = ctx.supabase.table("receipts").select("*")
    if ctx.user.role != "admin":
        query = query.eq("user_id", ctx.user.id)
    try:
        res = query.order("issued_at", desc=True).execute()
    except Exception as exc:
        err_text = str(exc)
        if "42501" in err_text or "permission denied" in err_text.lower():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Database permission denied for table 'receipts' (42501). "
                    "Run backend/sql/001_initial_schema_alignment.sql in Supabase SQL Editor."
                ),
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Unable to fetch receipts: {exc}",
        ) from exc
    items = [_normalize_receipt(row, ctx) for row in (res.data or [])]
    return ReceiptListResponse(items=items, total=len(items))


def update_receipt_review(
    ctx: AuthenticatedContext, receipt_id: str, payload: ReceiptReviewUpdate
) -> ReceiptResponse:
    """Admin-only update of receipt review, authorized damage charge, and deposit status."""
    existing_res = (
        ctx.supabase.table("receipts")
        .select("*")
        .eq("id", receipt_id)
        .limit(1)
        .execute()
    )
    if not existing_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Receipt not found.",
        )
    current = _normalize_receipt(existing_res.data[0])

    damage_fee = (
        round(payload.damage_charge, 2)
        if payload.damage_charge is not None
        else current.damage_assessment_fee
    )
    new_total = round(
        current.base_rental_fee
        + current.extra_mileage_fee
        + current.refuel_fee
        + damage_fee
        + current.service_fee,
        2,
    )

    deposit_status = payload.security_deposit_status
    if deposit_status is None:
        if damage_fee > 0:
            deposit_status = "Partially Retained"
        elif payload.review_status in {"Approved", "Resolved"}:
            deposit_status = "Released"
        else:
            deposit_status = "Hold Pending Review"

    res_data = None
    if hasattr(ctx.supabase, "rpc"):
        try:
            rpc_res = ctx.supabase.rpc(
                "review_booking_receipt",
                {
                    "p_receipt_id": receipt_id,
                    "p_review_status": payload.review_status,
                    "p_security_deposit_status": deposit_status,
                    "p_damage_charge": damage_fee,
                },
            ).execute()
            if rpc_res.data:
                res_data = rpc_res.data
        except Exception as exc:
            msg = str(exc).lower()
            if "pgrst202" not in msg and "could not find the function" not in msg and "42883" not in msg:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Receipt review update failed: {exc}",
                ) from exc

    if res_data is None:
        res = (
            ctx.supabase.table("receipts")
            .update(
                {
                    "review_status": payload.review_status,
                    "security_deposit_status": deposit_status,
                    "damage_assessment_fee": damage_fee,
                    "total_amount": new_total,
                }
            )
            .eq("id", receipt_id)
            .execute()
        )
        res_data = res.data

    row = res_data[0] if isinstance(res_data, list) and res_data else res_data
    if not isinstance(row, dict) or not row.get("id"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Receipt not found or review update denied.",
        )
    receipt = _normalize_receipt(row)
    event_service.publish(
        "receipt.reviewed",
        {
            "receipt_id": receipt.id,
            "booking_id": receipt.booking_id,
            "review_status": receipt.review_status,
            "damage_assessment_fee": receipt.damage_assessment_fee,
            "security_deposit_status": receipt.security_deposit_status,
        },
    )
    return receipt


def initiate_deposit_release(
    ctx: AuthenticatedContext, receipt_id: str
) -> dict:
    """Customer/Admin initiates simulated deposit release workflow (never claims real bank refund)."""
    res = (
        ctx.supabase.table("receipts")
        .select("*")
        .eq("id", receipt_id)
        .limit(1)
        .execute()
    )
    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Receipt not found.",
        )
    receipt = _normalize_receipt(res.data[0])
    if ctx.user.role not in {"admin", "fleet_manager"} and receipt.user_id != ctx.user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to initiate deposit release for this receipt.",
        )

    event_service.publish(
        "DepositReleaseRequested",
        {
            "receipt_id": receipt.id,
            "booking_id": receipt.booking_id,
            "user_id": receipt.user_id,
            "amount": receipt.security_deposit_amount,
            "current_status": receipt.security_deposit_status,
            "payment_mode": "simulated",
            "summary": f"Deposit release request submitted for {receipt.receipt_number} ({format_inr(receipt.security_deposit_amount)}).",
        },
    )
    return {
        "receipt_id": receipt.id,
        "booking_id": receipt.booking_id,
        "security_deposit_amount": receipt.security_deposit_amount,
        "security_deposit_status": receipt.security_deposit_status,
        "workflow_state": "Deposit release initiated (Pending admin / fleet review)",
        "payment_mode": "simulated",
        "notice": "Simulated payment processor for hackathon demo — no live bank refund executed.",
    }
