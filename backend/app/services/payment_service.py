"""Simple hackathon payment service: Pay at Pickup & Demo UPI (no real money transferred)."""

from __future__ import annotations

import logging
from threading import Lock
import uuid

from fastapi import HTTPException, status

from app.core.security import AuthenticatedContext
from app.core.timezone import now_ist
from app.schemas.payments import (
    PaymentAdminStatusUpdate,
    PaymentCreateRequest,
    PaymentListResponse,
    PaymentResponse,
)
from app.services.event_service import event_service

logger = logging.getLogger("fleetpass.payments")

_LOCK = Lock()
_PAYMENT_FALLBACK_BY_BOOKING: dict[str, dict] = {}
_PAYMENTS_TABLE_MISSING = False


def _is_missing_table_error(exc: Exception) -> bool:
    if isinstance(exc, KeyError):
        return True
    msg = str(exc).lower()
    return (
        "pgrst205" in msg
        or "42p01" in msg
        or ("payments" in msg and ("does not exist" in msg or "could not find" in msg))
    )


def _is_missing_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "pgrst204" in msg
        or "42703" in msg
        or ("column" in msg and ("does not exist" in msg or "could not find" in msg))
    )


def _compute_authoritative_payable(ctx: AuthenticatedContext, booking) -> float:
    """Compute rental payable strictly on backend; never trust frontend amount."""
    try:
        rcp_res = (
            ctx.supabase.table("receipts")
            .select("total_amount")
            .eq("booking_id", booking.id)
            .limit(1)
            .execute()
        )
        if rcp_res.data and rcp_res.data[0].get("total_amount") is not None:
            return round(float(rcp_res.data[0]["total_amount"]), 2)
    except Exception:
        pass

    subtotal = round(float(booking.subtotal_amount or (booking.days * booking.daily_rate)), 2)
    tax = round(float(booking.tax_amount or 0.0), 2)
    est = float(booking.estimated_total or 0.0)
    if est > 0:
        return round(est, 2)
    return round(subtotal + tax, 2)


def _normalize_payment(row: dict, *, persisted: bool = True) -> PaymentResponse:
    return PaymentResponse(
        id=str(row.get("id") or f"pay-{uuid.uuid4().hex[:8]}"),
        booking_id=str(row.get("booking_id")),
        booking_code=row.get("booking_code"),
        user_id=str(row.get("user_id") or ""),
        vehicle_id=str(row["vehicle_id"]) if row.get("vehicle_id") else None,
        vehicle_name=row.get("vehicle_name"),
        customer_name=row.get("customer_name"),
        customer_email=row.get("customer_email"),
        payment_method=row.get("payment_method") or "Pay at Pickup",
        payment_status=row.get("payment_status") or "Pending",
        payment_mode=row.get("payment_mode") or "simulated",
        amount=round(float(row.get("amount") or 0.0), 2),
        security_deposit_amount=round(float(row.get("security_deposit_amount") or 5000.0), 2),
        currency=row.get("currency") or "INR",
        transaction_reference=row.get("transaction_reference") or f"PAY-{str(row.get('booking_id') or '')[:8].upper()}",
        upi_id=row.get("upi_id"),
        notes=row.get("notes"),
        paid_at=str(row["paid_at"]) if row.get("paid_at") else None,
        created_at=str(row["created_at"]) if row.get("created_at") else None,
        updated_at=str(row["updated_at"]) if row.get("updated_at") else None,
        persisted_to_supabase=persisted,
        notice="Demo Payment – No Real Money Transferred",
    )


def find_payment_for_booking(
    ctx: AuthenticatedContext | None, booking_id: str
) -> PaymentResponse | None:
    """Return existing payment record for a booking if present (safe in mock/offline/DB)."""
    if not booking_id:
        return None
    global _PAYMENTS_TABLE_MISSING
    if ctx is not None and not _PAYMENTS_TABLE_MISSING:
        try:
            res = (
                ctx.supabase.table("payments")
                .select("*")
                .eq("booking_id", booking_id)
                .limit(1)
                .execute()
            )
            if isinstance(res.data, list) and res.data and isinstance(res.data[0], dict):
                row = dict(res.data[0])
                with _LOCK:
                    cached = _PAYMENT_FALLBACK_BY_BOOKING.get(booking_id) or {}
                    merged = {**cached, **row}
                return _normalize_payment(merged, persisted=True)
        except Exception as exc:
            if _is_missing_table_error(exc):
                _PAYMENTS_TABLE_MISSING = True
            else:
                logger.debug("Payment lookup note for %s: %s", booking_id, type(exc).__name__)

    with _LOCK:
        cached = _PAYMENT_FALLBACK_BY_BOOKING.get(booking_id)
        if cached:
            return _normalize_payment(dict(cached), persisted=False)
    return None


def _sync_booking_and_receipt_payment_fields(
    ctx: AuthenticatedContext,
    booking_id: str,
    *,
    payment_method: str,
    payment_status: str,
    transaction_reference: str,
) -> None:
    """Safely reflect payment status/method onto booking & receipt rows if columns exist."""
    for table_name in ("bookings", "receipts"):
        col = "id" if table_name == "bookings" else "booking_id"
        try:
            ctx.supabase.table(table_name).update(
                {
                    "payment_method": payment_method,
                    "payment_status": payment_status,
                    "transaction_reference": transaction_reference,
                }
            ).eq(col, booking_id).execute()
        except Exception as exc:
            if not _is_missing_column_error(exc):
                logger.debug(
                    "Skipped %s payment mirror update: %s", table_name, type(exc).__name__
                )


def _upsert_payment_row(
    ctx: AuthenticatedContext,
    *,
    existing: PaymentResponse | None,
    record: dict,
) -> tuple[dict, bool]:
    global _PAYMENTS_TABLE_MISSING
    db_payload = {
        "booking_id": record["booking_id"],
        "user_id": record["user_id"],
        "payment_method": record["payment_method"],
        "payment_status": record["payment_status"],
        "amount": record["amount"],
        "security_deposit_amount": record["security_deposit_amount"],
        "currency": "INR",
        "payment_mode": "simulated",
        "transaction_reference": record["transaction_reference"],
        "upi_id": record.get("upi_id"),
        "notes": record.get("notes"),
        "paid_at": record.get("paid_at"),
        "updated_at": record["updated_at"],
    }
    if not _PAYMENTS_TABLE_MISSING:
        try:
            if existing and existing.persisted_to_supabase:
                res = (
                    ctx.supabase.table("payments")
                    .update(db_payload)
                    .eq("id", existing.id)
                    .execute()
                )
            else:
                res = (
                    ctx.supabase.table("payments")
                    .insert({**db_payload, "created_at": record["created_at"]})
                    .execute()
                )
            if res.data:
                saved = {**record, **res.data[0]}
                with _LOCK:
                    _PAYMENT_FALLBACK_BY_BOOKING[record["booking_id"]] = dict(saved)
                return saved, True
        except Exception as exc:
            if _is_missing_table_error(exc):
                _PAYMENTS_TABLE_MISSING = True
                logger.warning(
                    "payments table missing in Supabase; run backend/sql/007_inr_vehicle_pricing_and_payments.sql. Using local session store."
                )
            elif "42501" in str(exc) or "permission denied" in str(exc).lower():
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to record payment for this booking.",
                ) from exc
            elif "duplicate" in str(exc).lower() or "23505" in str(exc):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A payment record already exists for this booking.",
                ) from exc
            else:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Unable to save payment record: {exc}",
                ) from exc

    with _LOCK:
        _PAYMENT_FALLBACK_BY_BOOKING[record["booking_id"]] = dict(record)
    return record, False


def ensure_initial_booking_payment(
    ctx: AuthenticatedContext,
    *,
    booking,
    payment_method: str = "Pay at Pickup",
    vehicle_name: str | None = None,
) -> PaymentResponse:
    """Create the default initial Pending payment record when a booking is created."""
    now_iso = now_ist().isoformat()
    tx_ref = f"PAP-{uuid.uuid4().hex[:8].upper()}"
    record = {
        "id": f"pay-{uuid.uuid4().hex[:10]}",
        "booking_id": booking.id,
        "booking_code": booking.booking_code,
        "user_id": booking.user_id,
        "vehicle_id": booking.vehicle_id,
        "vehicle_name": vehicle_name,
        "customer_name": booking.customer_name,
        "customer_email": booking.customer_email,
        "payment_method": payment_method,
        "payment_status": "Pending",
        "payment_mode": "simulated",
        "amount": round(float(booking.estimated_total or (booking.days * booking.daily_rate)), 2),
        "security_deposit_amount": round(float(booking.security_deposit_amount or 5000.0), 2),
        "currency": "INR",
        "transaction_reference": tx_ref,
        "upi_id": None,
        "notes": (
            "Pay at Pickup selected. Rental payable at vehicle handover."
            if payment_method == "Pay at Pickup"
            else "Demo UPI payment initiated (awaiting confirmation)."
        ),
        "paid_at": None,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    saved, persisted = _upsert_payment_row(ctx, existing=None, record=record)
    _sync_booking_and_receipt_payment_fields(
        ctx,
        booking.id,
        payment_method=payment_method,
        payment_status="Pending",
        transaction_reference=tx_ref,
    )
    return _normalize_payment(saved, persisted=persisted)


def sync_pending_payment_amount_after_edit(
    ctx: AuthenticatedContext,
    booking,
) -> PaymentResponse | None:
    """Update Pending/Failed payment amount after pre-unlock booking date/rate edit."""
    existing = find_payment_for_booking(ctx, booking.id)
    if not existing or existing.payment_status in {"Successful", "Refunded"}:
        return existing
    new_amount = _compute_authoritative_payable(ctx, booking)
    updated_record = {
        **existing.model_dump(),
        "amount": new_amount,
        "security_deposit_amount": round(float(booking.security_deposit_amount or 5000.0), 2),
        "updated_at": now_ist().isoformat(),
    }
    saved, persisted = _upsert_payment_row(ctx, existing=existing, record=updated_record)
    return _normalize_payment(saved, persisted=persisted)


def create_or_process_payment(
    ctx: AuthenticatedContext, payload: PaymentCreateRequest
) -> PaymentResponse:
    """Create Pay at Pickup Pending record or simulate Demo UPI success/failure."""
    from app.services.booking_service import get_booking
    from app.services.vehicle_service import get_vehicle_by_id

    booking = get_booking(ctx, payload.booking_id)
    if booking.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cancelled bookings cannot accept payments.",
        )

    existing = find_payment_for_booking(ctx, booking.id)
    if existing:
        if existing.payment_status == "Successful":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment for this booking is already Successful. Duplicate payment blocked.",
            )
        if existing.payment_status == "Refunded":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This booking's payment was Refunded and cannot be charged again.",
            )
        if (
            existing.payment_status == "Pending"
            and existing.payment_method == "Pay at Pickup"
            and payload.payment_method == "Pay at Pickup"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Pay at Pickup is already registered and Pending for this booking.",
            )

    amount = _compute_authoritative_payable(ctx, booking)
    now_iso = now_ist().isoformat()

    vehicle_name = None
    try:
        vehicle_name = get_vehicle_by_id(booking.vehicle_id).name
    except Exception:
        pass

    upi_clean: str | None = None
    if payload.payment_method == "Pay at Pickup":
        next_status = "Pending"
        tx_ref = f"PAP-{uuid.uuid4().hex[:8].upper()}"
        paid_at = None
        notes = "Pay at Pickup selected. Rental payable at pickup desk prior to trip end."
    else:
        raw_upi = (payload.upi_id or "").strip()
        if raw_upi and "@" not in raw_upi:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Enter a valid Demo UPI ID (for example: driver@okicici).",
            )
        upi_clean = raw_upi or "demo@fleetpass.upi"
        if payload.simulate_outcome == "failed":
            next_status = "Failed"
            tx_ref = f"UPI-FAIL-{uuid.uuid4().hex[:8].upper()}"
            paid_at = None
            notes = "Demo Payment – Simulated UPI failure (No Real Money Transferred)."
        else:
            next_status = "Successful"
            tx_ref = f"UPI-DEMO-{uuid.uuid4().hex[:8].upper()}"
            paid_at = now_iso
            notes = "Demo Payment – Simulated UPI success (No Real Money Transferred)."

    record = {
        "id": existing.id if existing else f"pay-{uuid.uuid4().hex[:10]}",
        "booking_id": booking.id,
        "booking_code": booking.booking_code,
        "user_id": booking.user_id,
        "vehicle_id": booking.vehicle_id,
        "vehicle_name": vehicle_name,
        "customer_name": booking.customer_name,
        "customer_email": booking.customer_email,
        "payment_method": payload.payment_method,
        "payment_status": next_status,
        "payment_mode": "simulated",
        "amount": amount,
        "security_deposit_amount": round(float(booking.security_deposit_amount or 5000.0), 2),
        "currency": "INR",
        "transaction_reference": tx_ref,
        "upi_id": upi_clean,
        "notes": notes,
        "paid_at": paid_at,
        "created_at": existing.created_at if existing and existing.created_at else now_iso,
        "updated_at": now_iso,
    }
    saved, persisted = _upsert_payment_row(ctx, existing=existing, record=record)
    _sync_booking_and_receipt_payment_fields(
        ctx,
        booking.id,
        payment_method=payload.payment_method,
        payment_status=next_status,
        transaction_reference=tx_ref,
    )

    event_service.publish(
        f"payment.{next_status.lower()}",
        {
            "payment_id": saved["id"],
            "booking_id": booking.id,
            "payment_method": payload.payment_method,
            "payment_status": next_status,
            "amount": amount,
            "currency": "INR",
            "transaction_reference": tx_ref,
            "mode": "simulated",
        },
    )
    return _normalize_payment(saved, persisted=persisted)


def get_booking_payment(ctx: AuthenticatedContext, booking_id: str) -> PaymentResponse:
    """Return authoritative booking payment status, method, and breakdown."""
    from app.services.booking_service import get_booking
    from app.services.vehicle_service import get_vehicle_by_id

    booking = get_booking(ctx, booking_id)
    existing = find_payment_for_booking(ctx, booking.id)
    if existing:
        if not existing.booking_code:
            existing.booking_code = booking.booking_code
        return existing

    amount = _compute_authoritative_payable(ctx, booking)
    vehicle_name = None
    try:
        vehicle_name = get_vehicle_by_id(booking.vehicle_id).name
    except Exception:
        pass
    return PaymentResponse(
        id=f"pay-pending-{booking.id[:8]}",
        booking_id=booking.id,
        booking_code=booking.booking_code,
        user_id=booking.user_id,
        vehicle_id=booking.vehicle_id,
        vehicle_name=vehicle_name,
        customer_name=booking.customer_name,
        customer_email=booking.customer_email,
        payment_method=booking.payment_method or "Pay at Pickup",
        payment_status=booking.payment_status or "Pending",
        payment_mode="simulated",
        amount=amount,
        security_deposit_amount=round(float(booking.security_deposit_amount or 5000.0), 2),
        currency="INR",
        transaction_reference=booking.transaction_reference or f"PAP-{booking.id[:8].upper()}",
        notes="Pay at Pickup awaiting counter collection or Demo UPI checkout.",
        persisted_to_supabase=False,
        notice="Demo Payment – No Real Money Transferred",
    )


def list_payments(ctx: AuthenticatedContext) -> PaymentListResponse:
    """List payments scoped to customer (or all fleet payments for Admin)."""
    from app.services.booking_service import list_bookings

    bookings_map = {b.id: b for b in list_bookings(ctx).items}
    results_by_booking: dict[str, PaymentResponse] = {}

    global _PAYMENTS_TABLE_MISSING
    if not _PAYMENTS_TABLE_MISSING:
        try:
            query = ctx.supabase.table("payments").select("*")
            if ctx.user.role not in {"admin", "fleet_manager"}:
                query = query.eq("user_id", ctx.user.id)
            res = query.order("updated_at", desc=True).limit(100).execute()
            for row in res.data or []:
                b_id = str(row.get("booking_id") or "")
                bk = bookings_map.get(b_id)
                enriched = dict(row)
                if bk:
                    enriched.setdefault("booking_code", bk.booking_code)
                    enriched.setdefault("customer_name", bk.customer_name)
                    enriched.setdefault("customer_email", bk.customer_email)
                    enriched.setdefault("vehicle_id", bk.vehicle_id)
                results_by_booking[b_id] = _normalize_payment(enriched, persisted=True)
        except Exception as exc:
            if _is_missing_table_error(exc):
                _PAYMENTS_TABLE_MISSING = True
            else:
                logger.debug("List payments query fallback: %s", type(exc).__name__)

    with _LOCK:
        for b_id, row in _PAYMENT_FALLBACK_BY_BOOKING.items():
            if b_id in results_by_booking:
                continue
            if ctx.user.role in {"admin", "fleet_manager"} or row.get("user_id") == ctx.user.id:
                results_by_booking[b_id] = _normalize_payment(dict(row), persisted=False)

    items = list(results_by_booking.values())
    return PaymentListResponse(items=items, total=len(items))


def admin_update_payment_status(
    ctx: AuthenticatedContext, payment_id: str, payload: PaymentAdminStatusUpdate
) -> PaymentResponse:
    """Admin-only: mark a Pay at Pickup / booking payment Pending, Successful, Failed, or Refunded."""
    existing: PaymentResponse | None = None
    global _PAYMENTS_TABLE_MISSING

    if not _PAYMENTS_TABLE_MISSING:
        try:
            res = (
                ctx.supabase.table("payments")
                .select("*")
                .eq("id", payment_id)
                .limit(1)
                .execute()
            )
            if not res.data:
                res = (
                    ctx.supabase.table("payments")
                    .select("*")
                    .eq("booking_id", payment_id)
                    .limit(1)
                    .execute()
                )
            if res.data:
                existing = _normalize_payment(dict(res.data[0]), persisted=True)
        except Exception as exc:
            if _is_missing_table_error(exc):
                _PAYMENTS_TABLE_MISSING = True
            else:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Database error looking up payment: {exc}",
                ) from exc

    if existing is None:
        with _LOCK:
            for item in _PAYMENT_FALLBACK_BY_BOOKING.values():
                if item.get("id") == payment_id or item.get("booking_id") == payment_id:
                    existing = _normalize_payment(dict(item), persisted=False)
                    break

    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment record not found.",
        )

    now_iso = now_ist().isoformat()
    paid_at = (
        existing.paid_at or now_iso
        if payload.payment_status == "Successful"
        else (None if payload.payment_status == "Pending" else existing.paid_at)
    )
    note_text = (
        payload.notes.strip()
        if payload.notes and payload.notes.strip()
        else f"Payment status updated to {payload.payment_status} by {ctx.user.full_name} (Demo)."
    )

    updated_record = {
        **existing.model_dump(),
        "payment_status": payload.payment_status,
        "paid_at": paid_at,
        "notes": note_text,
        "updated_at": now_iso,
    }
    saved, persisted = _upsert_payment_row(ctx, existing=existing, record=updated_record)
    _sync_booking_and_receipt_payment_fields(
        ctx,
        existing.booking_id,
        payment_method=existing.payment_method,
        payment_status=payload.payment_status,
        transaction_reference=existing.transaction_reference,
    )
    event_service.publish(
        "payment.admin_updated",
        {
            "payment_id": saved["id"],
            "booking_id": existing.booking_id,
            "payment_status": payload.payment_status,
            "admin_id": ctx.user.id,
        },
    )
    return _normalize_payment(saved, persisted=persisted)
