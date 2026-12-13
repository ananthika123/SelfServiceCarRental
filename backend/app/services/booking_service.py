"""Booking service backed by Supabase PostgreSQL with concurrency-safe overlap guards."""

import logging
import math
import secrets
from datetime import date, datetime, time
from threading import Lock

from fastapi import HTTPException, status

from app.core.pricing import (
    DEFAULT_SECURITY_DEPOSIT_INR,
    compute_booking_quote,
)
from app.core.security import AuthenticatedContext
from app.core.timezone import combine_ist, to_ist
from app.schemas.bookings import (
    BookingCreate,
    BookingListResponse,
    BookingResponse,
    BookingStatusUpdate,
    BookingUpdate,
)
from app.services.cache_service import cache_service
from app.services.event_service import event_service
from app.services.storage_service import has_pickup_photos_started
from app.services.vehicle_service import VEHICLE_CACHE_PREFIX

logger = logging.getLogger("fleetpass.bookings")

DEFAULT_SECURITY_DEPOSIT = DEFAULT_SECURITY_DEPOSIT_INR

_LOCKS_GUARD = Lock()
_VEHICLE_LOCKS: dict[str, Lock] = {}
_BOOKING_AUDIT_EXTRAS: dict[str, dict[str, object]] = {}


def _is_missing_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "pgrst204" in msg
        or "42703" in msg
        or ("column" in msg and ("does not exist" in msg or "could not find" in msg))
    )


def _get_vehicle_lock(vehicle_id: str) -> Lock:
    with _LOCKS_GUARD:
        lock = _VEHICLE_LOCKS.get(vehicle_id)
        if lock is None:
            lock = Lock()
            _VEHICLE_LOCKS[vehicle_id] = lock
        return lock


def _parse_dt(
    date_val: object, time_val: object, ts_val: object
) -> tuple[str, str, datetime | None]:
    """Resolve IST date/time from either (pickup_date, pickup_time) or TIMESTAMPTZ."""
    if date_val:
        d_str = str(date_val)[:10]
        t_str = str(time_val or "10:00")[:5]
        try:
            dt = datetime.combine(date.fromisoformat(d_str), time.fromisoformat(t_str))
            return d_str, t_str, dt
        except ValueError:
            return d_str, t_str, None

    if ts_val:
        raw = str(ts_val).replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
            ist_dt = to_ist(dt).replace(tzinfo=None)
            return ist_dt.date().isoformat(), ist_dt.strftime("%H:%M"), ist_dt
        except ValueError:
            return raw[:10], "10:00", None

    return "", "10:00", None


def _normalize_status(raw_status: object) -> str:
    s = str(raw_status or "Reserved").strip()
    mapping = {
        "pending": "Pending",
        "confirmed": "Confirmed",
        "ready for pickup": "Ready for Pickup",
        "reserved": "Reserved",
        "unlocked": "Unlocked",
        "active": "Active",
        "return inspection": "Return Inspection",
        "completed": "Completed",
        "cancelled": "Cancelled",
    }
    return mapping.get(s.lower(), s)


def _normalize_booking(
    row: dict,
    ctx: AuthenticatedContext | None = None,
    *,
    check_remote_storage: bool = False,
) -> BookingResponse:
    booking_id_str = str(row.get("id") or "")
    vehicle_id_str = str(row.get("vehicle_id") or "")
    extras = _BOOKING_AUDIT_EXTRAS.get(booking_id_str, {})

    def _pick(key: str):
        val = row.get(key)
        return val if val is not None else extras.get(key)

    pickup_date, pickup_time, start_dt = _parse_dt(
        row.get("pickup_date"), row.get("pickup_time"), row.get("pickup_at")
    )
    return_date, return_time, end_dt = _parse_dt(
        row.get("return_date"), row.get("return_time"), row.get("return_at")
    )

    if row.get("days") is not None:
        days = int(row["days"])
    elif start_dt and end_dt and end_dt > start_dt:
        days = max(1, math.ceil((end_dt - start_dt).total_seconds() / 86400.0))
    else:
        days = 1

    total_raw = row.get("total_amount")
    if row.get("daily_rate") is not None:
        daily_rate = float(row["daily_rate"])
    elif total_raw is not None:
        daily_rate = round(float(total_raw) / max(1, days), 2)
    else:
        daily_rate = 0.0

    subtotal_raw = _pick("subtotal_amount")
    tax_raw = _pick("tax_amount")
    if subtotal_raw is not None:
        subtotal_amount = float(subtotal_raw)
    elif total_raw is not None and tax_raw is not None:
        subtotal_amount = round(max(0.0, float(total_raw) - float(tax_raw)), 2)
    elif total_raw is not None:
        subtotal_amount = float(total_raw)
    else:
        subtotal_amount = round(days * daily_rate, 2)

    tax_amount = float(tax_raw) if tax_raw is not None else 0.0
    estimated_total = (
        float(total_raw)
        if total_raw is not None
        else round(subtotal_amount + tax_amount, 2)
    )

    pickup_hub = row.get("pickup_hub") or row.get("pickup_location") or ""
    pickup_location = row.get("pickup_location") or pickup_hub
    return_location = row.get("return_location") or pickup_location

    if row.get("security_deposit_amount") is not None:
        deposit = float(row["security_deposit_amount"])
    elif row.get("security_deposit") is not None:
        deposit = float(row["security_deposit"])
    else:
        deposit = DEFAULT_SECURITY_DEPOSIT

    normalized_status = _normalize_status(row.get("status"))
    has_pickup = bool(row.get("pickup_inspection"))
    has_return = bool(row.get("return_inspection"))
    has_pickup_started = has_pickup or has_pickup_photos_started(
        ctx,
        booking_id_str,
        str(row.get("user_id") or ""),
        check_remote=check_remote_storage,
    )

    from app.services.digital_key_service import is_booking_unlocked

    unlocked_flag, unlocked_ts = is_booking_unlocked(ctx, booking_id_str, vehicle_id_str)
    unlocked_at = _pick("unlocked_at") or (unlocked_ts if unlocked_flag else None)
    cancelled_at = _pick("cancelled_at")
    cancellation_reason = _pick("cancellation_reason")
    is_unlocked = bool(unlocked_flag or unlocked_at or normalized_status == "Unlocked")

    if is_unlocked:
        lock_status = "Unlocked"
    elif normalized_status in {"Cancelled", "Completed"}:
        lock_status = "Access Denied"
    else:
        lock_status = "Locked"

    if normalized_status == "Cancelled":
        lifecycle_stage = "Cancelled"
        can_edit = False
        can_cancel = False
        edit_blocked_reason = "This booking has been cancelled and can no longer be modified."
    elif normalized_status == "Completed" or has_return:
        lifecycle_stage = "Completed" if has_return else "Return Inspection Completed"
        can_edit = False
        can_cancel = False
        edit_blocked_reason = "Completed bookings cannot be modified or cancelled. View your receipt or contact FleetPass Support."
    elif is_unlocked:
        lifecycle_stage = (
            "Active / Vehicle Rented" if has_pickup else "Unlocked · Pickup Inspection Ready"
        )
        can_edit = False
        can_cancel = False
        edit_blocked_reason = "Booking editing and cancellation are disabled after the vehicle has been unlocked. Please contact FleetPass Support for assistance."
    elif has_pickup_started or normalized_status in {"Active", "Return Inspection"}:
        lifecycle_stage = (
            "Return Inspection"
            if normalized_status == "Return Inspection"
            else "Active / Vehicle Rented"
            if has_pickup
            else "Pickup Inspection Started"
        )
        can_edit = False
        can_cancel = False
        edit_blocked_reason = "Booking editing and cancellation are disabled once pickup inspection has started. Please contact FleetPass Support for assistance."
    else:
        lifecycle_stage = "Confirmed · Ready for Pickup"
        can_edit = normalized_status == "Reserved"
        can_cancel = normalized_status == "Reserved"
        edit_blocked_reason = (
            None
            if can_edit
            else f"Booking changes are disabled while status is {normalized_status}."
        )

    pickup_at_val = (
        str(row["pickup_at"])
        if row.get("pickup_at")
        else (combine_ist(start_dt.date(), start_dt.time()).isoformat() if start_dt else None)
    )
    return_at_val = (
        str(row["return_at"])
        if row.get("return_at")
        else (combine_ist(end_dt.date(), end_dt.time()).isoformat() if end_dt else None)
    )

    linked_payment = None
    try:
        from app.services.payment_service import find_payment_for_booking

        linked_payment = find_payment_for_booking(ctx, booking_id_str)
    except Exception:
        linked_payment = None

    payment_method = (
        linked_payment.payment_method
        if linked_payment is not None
        else str(_pick("payment_method") or "Pay at Pickup")
    )
    payment_status = (
        linked_payment.payment_status
        if linked_payment is not None
        else str(_pick("payment_status") or "Pending")
    )
    tx_ref = (
        linked_payment.transaction_reference
        if linked_payment is not None
        else _pick("transaction_reference")
    )

    return BookingResponse(
        id=booking_id_str,
        booking_code=row.get("booking_code") or booking_id_str,
        user_id=str(row.get("user_id")),
        vehicle_id=vehicle_id_str,
        customer_name=row.get("customer_name"),
        customer_email=row.get("customer_email"),
        pickup_date=pickup_date,
        return_date=return_date,
        pickup_time=pickup_time,
        return_time=return_time,
        pickup_at=pickup_at_val,
        return_at=return_at_val,
        days=days,
        daily_rate=daily_rate,
        subtotal_amount=subtotal_amount,
        tax_amount=tax_amount,
        estimated_total=estimated_total,
        security_deposit_amount=deposit,
        pickup_hub=pickup_hub,
        pickup_location=pickup_location,
        return_location=return_location,
        status=normalized_status,
        lifecycle_stage=lifecycle_stage,
        is_unlocked=is_unlocked,
        has_pickup_started=has_pickup_started,
        lock_status=lock_status,
        can_edit=can_edit,
        can_cancel=can_cancel,
        edit_blocked_reason=edit_blocked_reason,
        unlocked_at=str(unlocked_at) if unlocked_at else None,
        cancelled_at=str(cancelled_at) if cancelled_at else None,
        cancellation_reason=str(cancellation_reason) if cancellation_reason else None,
        pickup_code=row.get("pickup_code") or "",
        payment_method=payment_method,
        payment_status=payment_status,
        transaction_reference=str(tx_ref) if tx_ref else None,
        payment=linked_payment.model_dump() if linked_payment is not None else None,
        pickup_inspection=row.get("pickup_inspection"),
        return_inspection=row.get("return_inspection"),
        created_at=str(row.get("created_at")) if row.get("created_at") else None,
    )


def _intervals_overlap(
    start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime
) -> bool:
    """Return True when two [start, end) booking intervals overlap."""
    return start_a < end_b and end_a > start_b


def _compute_rental_days(
    pickup_date: date, pickup_time_str: str, return_date: date, return_time_str: str
) -> int:
    start_dt = datetime.combine(pickup_date, time.fromisoformat(pickup_time_str))
    end_dt = datetime.combine(return_date, time.fromisoformat(return_time_str))
    total_hours = (end_dt - start_dt).total_seconds() / 3600.0
    return max(1, math.ceil(total_hours / 24.0))


def _translate_db_error(exc: Exception, action: str) -> HTTPException:
    err_text = str(exc)
    if "42501" in err_text or "permission denied" in err_text.lower():
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Database permission denied during {action} on table 'bookings' (42501). "
                "Run backend/sql/001_initial_schema_alignment.sql in Supabase SQL Editor."
            ),
        )
    if "23P01" in err_text or "bookings_no_overlap" in err_text:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Vehicle already booked for overlapping dates (database constraint).",
        )
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Booking {action} failed: {exc}",
    )


def create_booking(ctx: AuthenticatedContext, payload: BookingCreate) -> BookingResponse:
    """Create a booking safely under per-vehicle concurrency lock & backend pricing."""
    vehicle_lock = _get_vehicle_lock(payload.vehicle_id)
    with vehicle_lock:
        veh_res = (
            ctx.supabase.table("vehicles")
            .select("*")
            .eq("id", payload.vehicle_id)
            .limit(1)
            .execute()
        )
        if not veh_res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Vehicle not found.",
            )

        vehicle = veh_res.data[0]
        vehicle_status = vehicle.get("status") or (
            "Available" if vehicle.get("is_available", True) else "Unavailable"
        )
        if vehicle_status in {"Maintenance", "Unavailable"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vehicle is currently unavailable for booking ({vehicle_status}).",
            )

        req_start = datetime.combine(
            payload.pickup_date, time.fromisoformat(payload.pickup_time)
        )
        req_end = datetime.combine(
            payload.return_date, time.fromisoformat(payload.return_time)
        )

        try:
            existing_res = (
                ctx.supabase.table("bookings")
                .select("*")
                .eq("vehicle_id", payload.vehicle_id)
                .execute()
            )
        except Exception as exc:
            raise _translate_db_error(exc, "availability check") from exc

        for row in existing_res.data or []:
            if _normalize_status(row.get("status")) not in {"Reserved", "Active"}:
                continue
            _, _, ex_start = _parse_dt(
                row.get("pickup_date"), row.get("pickup_time"), row.get("pickup_at")
            )
            _, _, ex_end = _parse_dt(
                row.get("return_date"), row.get("return_time"), row.get("return_at")
            )
            if ex_start and ex_end and _intervals_overlap(req_start, req_end, ex_start, ex_end):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Vehicle already has an overlapping reservation for those dates/times.",
                )

        days = _compute_rental_days(
            payload.pickup_date,
            payload.pickup_time,
            payload.return_date,
            payload.return_time,
        )
        raw_rate = vehicle.get("daily_rate")
        if raw_rate is None:
            raw_rate = vehicle.get("price_per_day")
        daily_rate = float(raw_rate or 0)
        quote = compute_booking_quote(
            daily_rate,
            days,
            category=vehicle.get("category"),
            explicit_deposit=vehicle.get("deposit_amount"),
        )

        default_hub = vehicle.get("hub") or "Terminal A · Main Hub"
        pickup_location = (payload.pickup_location or default_hub).strip()
        return_location = (payload.return_location or pickup_location).strip()

        booking_code = f"BK-2026-{1000 + secrets.randbelow(9000)}"
        pickup_code = f"FP-{1000 + secrets.randbelow(9000)}"

        core_payload = {
            "booking_code": booking_code,
            "user_id": ctx.user.id,  # Strictly derived from verified JWT
            "vehicle_id": str(vehicle["id"]),
            "customer_name": ctx.user.full_name,
            "customer_email": ctx.user.email,
            "pickup_date": payload.pickup_date.isoformat(),
            "return_date": payload.return_date.isoformat(),
            "pickup_time": payload.pickup_time,
            "return_time": payload.return_time,
            "pickup_at": combine_ist(payload.pickup_date, time.fromisoformat(payload.pickup_time)).isoformat(),
            "return_at": combine_ist(payload.return_date, time.fromisoformat(payload.return_time)).isoformat(),
            "days": quote.days,
            "daily_rate": quote.daily_rate,
            "total_amount": quote.total_amount,
            "security_deposit": quote.security_deposit_amount,
            "security_deposit_amount": quote.security_deposit_amount,
            "pickup_hub": pickup_location,
            "pickup_location": pickup_location,
            "return_location": return_location,
            "status": "Reserved",
            "pickup_code": pickup_code,
        }
        optional_payload = {
            "subtotal_amount": quote.subtotal_amount,
            "tax_amount": quote.tax_amount,
            "payment_method": payload.payment_method,
            "payment_status": "Pending",
        }

        try:
            created_res = ctx.supabase.table("bookings").insert(
                {**core_payload, **optional_payload}
            ).execute()
        except Exception as exc:
            if _is_missing_column_error(exc):
                try:
                    created_res = ctx.supabase.table("bookings").insert(core_payload).execute()
                except Exception as inner_exc:
                    raise _translate_db_error(inner_exc, "create") from inner_exc
            else:
                raise _translate_db_error(exc, "create") from exc

        if not created_res.data:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Booking insert rejected by RLS policy.",
            )

        row_id = str(created_res.data[0].get("id") or "")
        if row_id:
            with _LOCKS_GUARD:
                _BOOKING_AUDIT_EXTRAS[row_id] = {
                    **_BOOKING_AUDIT_EXTRAS.get(row_id, {}),
                    **optional_payload,
                }

        cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
        created = _normalize_booking(created_res.data[0], ctx)
        try:
            from app.services.payment_service import ensure_initial_booking_payment

            payment_record = ensure_initial_booking_payment(
                ctx,
                booking=created,
                payment_method=payload.payment_method,
                vehicle_name=vehicle.get("name"),
            )
            created.payment_method = payment_record.payment_method
            created.payment_status = payment_record.payment_status
            created.transaction_reference = payment_record.transaction_reference
            created.payment = payment_record.model_dump()
        except Exception:
            pass
        event_service.publish(
            "booking.created",
            {
                "booking_id": created.id,
                "vehicle_id": created.vehicle_id,
                "pickup_date": created.pickup_date,
                "return_date": created.return_date,
                "pickup_location": created.pickup_location,
                "return_location": created.return_location,
                "total_amount": created.estimated_total,
            },
        )
        return created


def list_bookings(
    ctx: AuthenticatedContext, status_filter: str | None = None
) -> BookingListResponse:
    """List bookings visible to the authenticated user under RLS."""
    query = ctx.supabase.table("bookings").select("*")
    if ctx.user.role not in {"admin", "fleet_manager"}:
        query = query.eq("user_id", ctx.user.id)

    try:
        res = query.order("created_at", desc=True).execute()
    except Exception as exc:
        raise _translate_db_error(exc, "select") from exc

    items = [_normalize_booking(row, ctx) for row in (res.data or [])]
    if status_filter:
        wanted = status_filter.strip().lower()
        items = [b for b in items if b.status.lower() == wanted]
    return BookingListResponse(items=items, total=len(items))


def get_booking(ctx: AuthenticatedContext, booking_id: str) -> BookingResponse:
    """Fetch a booking by UUID or booking_code, enforcing ownership or admin."""
    col = "booking_code" if booking_id.startswith("BK-") else "id"
    query = ctx.supabase.table("bookings").select("*").eq(col, booking_id)
    if ctx.user.role not in {"admin", "fleet_manager"}:
        query = query.eq("user_id", ctx.user.id)

    try:
        res = query.limit(1).execute()
    except Exception as exc:
        raise _translate_db_error(exc, "lookup") from exc

    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found.",
        )
    return _normalize_booking(res.data[0], ctx, check_remote_storage=True)


def _is_missing_rpc_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "pgrst202" in msg or "could not find the function" in msg or "42883" in msg


def update_booking(
    ctx: AuthenticatedContext, booking_id: str, payload: BookingUpdate
) -> BookingResponse:
    """Edit booking dates/times/locations prior to vehicle unlock, recalculating INR quote."""
    booking = get_booking(ctx, booking_id)

    if booking.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cancelled bookings cannot be edited.",
        )

    from app.services.digital_key_service import is_booking_unlocked

    unlocked_flag, _ = is_booking_unlocked(ctx, booking.id, booking.vehicle_id)
    if (
        booking.status != "Reserved"
        or unlocked_flag
        or booking.is_unlocked
        or booking.has_pickup_started
        or booking.pickup_inspection
        or has_pickup_photos_started(ctx, booking.id, booking.user_id, check_remote=True)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                booking.edit_blocked_reason
                or "Booking cannot be edited once pickup inspection or unlocking has started. Please contact FleetPass Support."
            ),
        )

    new_pickup_date = payload.pickup_date or date.fromisoformat(booking.pickup_date)
    new_return_date = payload.return_date or date.fromisoformat(booking.return_date)
    new_pickup_time = payload.pickup_time or booking.pickup_time or "10:00"
    new_return_time = payload.return_time or booking.return_time or "10:00"
    new_pickup_loc = (
        payload.pickup_location
        if payload.pickup_location is not None and payload.pickup_location.strip()
        else booking.pickup_location
    ).strip()
    new_return_loc = (
        payload.return_location
        if payload.return_location is not None and payload.return_location.strip()
        else booking.return_location
    ).strip()

    req_start = datetime.combine(new_pickup_date, time.fromisoformat(new_pickup_time))
    req_end = datetime.combine(new_return_date, time.fromisoformat(new_return_time))
    if req_end <= req_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Return date and time must be after pickup date and time.",
        )

    vehicle_lock = _get_vehicle_lock(booking.vehicle_id)
    with vehicle_lock:
        veh_res = (
            ctx.supabase.table("vehicles")
            .select("*")
            .eq("id", booking.vehicle_id)
            .limit(1)
            .execute()
        )
        if not veh_res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assigned vehicle no longer exists.",
            )
        vehicle = veh_res.data[0]
        vehicle_status = vehicle.get("status") or (
            "Available" if vehicle.get("is_available", True) else "Unavailable"
        )
        if vehicle_status in {"Maintenance", "Unavailable"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vehicle is currently unavailable for date changes ({vehicle_status}).",
            )

        try:
            existing_res = (
                ctx.supabase.table("bookings")
                .select("*")
                .eq("vehicle_id", booking.vehicle_id)
                .execute()
            )
        except Exception as exc:
            raise _translate_db_error(exc, "availability check") from exc

        for row in existing_res.data or []:
            if str(row.get("id")) == booking.id:
                continue
            if _normalize_status(row.get("status")) in {"Cancelled", "Completed"}:
                continue
            _, _, ex_start = _parse_dt(
                row.get("pickup_date"), row.get("pickup_time"), row.get("pickup_at")
            )
            _, _, ex_end = _parse_dt(
                row.get("return_date"), row.get("return_time"), row.get("return_at")
            )
            if ex_start and ex_end and _intervals_overlap(req_start, req_end, ex_start, ex_end):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Vehicle already has another reservation overlapping those dates/times.",
                )

        days = _compute_rental_days(
            new_pickup_date, new_pickup_time, new_return_date, new_return_time
        )
        raw_rate = vehicle.get("daily_rate")
        if raw_rate is None:
            raw_rate = vehicle.get("price_per_day")
        daily_rate = float(raw_rate if raw_rate is not None else booking.daily_rate)
        quote = compute_booking_quote(
            daily_rate,
            days,
            category=vehicle.get("category"),
            explicit_deposit=vehicle.get("deposit_amount"),
        )

        core_updates = {
            "pickup_date": new_pickup_date.isoformat(),
            "return_date": new_return_date.isoformat(),
            "pickup_time": new_pickup_time,
            "return_time": new_return_time,
            "pickup_at": combine_ist(new_pickup_date, time.fromisoformat(new_pickup_time)).isoformat(),
            "return_at": combine_ist(new_return_date, time.fromisoformat(new_return_time)).isoformat(),
            "days": quote.days,
            "daily_rate": quote.daily_rate,
            "total_amount": quote.total_amount,
            "security_deposit": quote.security_deposit_amount,
            "security_deposit_amount": quote.security_deposit_amount,
            "pickup_hub": new_pickup_loc,
            "pickup_location": new_pickup_loc,
            "return_location": new_return_loc,
        }
        optional_updates = {
            "subtotal_amount": quote.subtotal_amount,
            "tax_amount": quote.tax_amount,
        }

        res_data = None
        if hasattr(ctx.supabase, "rpc"):
            try:
                rpc_res = ctx.supabase.rpc(
                    "update_own_booking",
                    {
                        "p_booking_id": booking.id,
                        "p_pickup_at": core_updates["pickup_at"],
                        "p_return_at": core_updates["return_at"],
                        "p_pickup_location": new_pickup_loc,
                        "p_return_location": new_return_loc,
                        "p_days": quote.days,
                        "p_daily_rate": quote.daily_rate,
                        "p_subtotal_amount": quote.subtotal_amount,
                        "p_tax_amount": quote.tax_amount,
                        "p_total_amount": quote.total_amount,
                        "p_security_deposit_amount": quote.security_deposit_amount,
                    },
                ).execute()
                if rpc_res.data:
                    res_data = rpc_res.data
            except Exception as exc:
                if not _is_missing_rpc_error(exc):
                    raise _translate_db_error(exc, "update") from exc

        if res_data is None:
            try:
                upd_res = (
                    ctx.supabase.table("bookings")
                    .update({**core_updates, **optional_updates})
                    .eq("id", booking.id)
                    .execute()
                )
                res_data = upd_res.data
            except Exception as exc:
                if _is_missing_column_error(exc):
                    try:
                        upd_res = (
                            ctx.supabase.table("bookings")
                            .update(core_updates)
                            .eq("id", booking.id)
                            .execute()
                        )
                        res_data = upd_res.data
                    except Exception as inner_exc:
                        raise _translate_db_error(inner_exc, "update") from inner_exc
                else:
                    raise _translate_db_error(exc, "update") from exc

        row = res_data[0] if isinstance(res_data, list) and res_data else res_data
        if not isinstance(row, dict) or not row.get("id"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Booking update failed or denied by RLS.",
            )

        with _LOCKS_GUARD:
            _BOOKING_AUDIT_EXTRAS[booking.id] = {
                **_BOOKING_AUDIT_EXTRAS.get(booking.id, {}),
                **optional_updates,
            }

        cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
        updated = _normalize_booking(row, ctx)
        try:
            from app.services.payment_service import sync_pending_payment_amount_after_edit

            synced_payment = sync_pending_payment_amount_after_edit(ctx, updated)
            if synced_payment is not None:
                updated.payment_method = synced_payment.payment_method
                updated.payment_status = synced_payment.payment_status
                updated.transaction_reference = synced_payment.transaction_reference
                updated.payment = synced_payment.model_dump()
        except Exception:
            pass
        event_service.publish(
            "booking.updated",
            {
                "booking_id": updated.id,
                "vehicle_id": updated.vehicle_id,
                "pickup_date": updated.pickup_date,
                "return_date": updated.return_date,
                "pickup_location": updated.pickup_location,
                "return_location": updated.return_location,
                "total_amount": updated.estimated_total,
            },
        )
        return updated


def update_booking_status(
    ctx: AuthenticatedContext, booking_id: str, payload: BookingStatusUpdate
) -> BookingResponse:
    """Update booking status via trusted RPC or admin controls."""
    booking = get_booking(ctx, booking_id)
    if ctx.user.role != "admin":
        if booking.status == "Reserved" and payload.status == "Cancelled":
            return cancel_booking(ctx, booking.id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers must complete pickup or return inspection rather than changing booking status directly.",
        )

    if payload.status == "Completed" and not booking.return_inspection and not (payload.reason and payload.reason.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot mark a booking Completed before return inspection unless an explicit administrative override reason is provided.",
        )

    res_data = None
    if hasattr(ctx.supabase, "rpc"):
        try:
            rpc_res = ctx.supabase.rpc(
                "admin_update_booking_status",
                {"p_booking_id": booking.id, "p_status": payload.status},
            ).execute()
            if rpc_res.data:
                res_data = rpc_res.data
        except Exception as exc:
            if not _is_missing_rpc_error(exc):
                raise _translate_db_error(exc, "status update") from exc

    if res_data is None:
        try:
            res = (
                ctx.supabase.table("bookings")
                .update({"status": payload.status})
                .eq("id", booking.id)
                .execute()
            )
            res_data = res.data
        except Exception as exc:
            raise _translate_db_error(exc, "status update") from exc

    row = res_data[0] if isinstance(res_data, list) and res_data else res_data
    if not isinstance(row, dict) or not row.get("id"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking update failed or denied by RLS.",
        )
    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    updated = _normalize_booking(row, ctx)
    event_service.publish(
        "admin.booking_status_changed",
        {
            "booking_id": updated.id,
            "previous_status": booking.status,
            "new_status": updated.status,
            "admin_id": ctx.user.id,
            "reason": payload.reason or "Admin status update",
        },
    )
    return updated


def cancel_booking(
    ctx: AuthenticatedContext, booking_id: str, reason: str | None = None
) -> BookingResponse:
    """Cancel a booking prior to vehicle unlock, recording timestamp/reason & releasing availability."""
    booking = get_booking(ctx, booking_id)
    if booking.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This booking has already been cancelled.",
        )

    from app.services.digital_key_service import is_booking_unlocked

    unlocked_flag, _ = is_booking_unlocked(ctx, booking.id, booking.vehicle_id)
    if (
        booking.status != "Reserved"
        or unlocked_flag
        or booking.is_unlocked
        or booking.has_pickup_started
        or booking.pickup_inspection
        or has_pickup_photos_started(ctx, booking.id, booking.user_id, check_remote=True)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                booking.edit_blocked_reason
                or "Booking cannot be cancelled once pickup inspection or unlocking has started. Please contact FleetPass Support."
            ),
        )

    cancelled_at = to_ist(datetime.now()).isoformat()
    cancel_reason = (reason or "Cancelled by customer prior to vehicle unlock").strip()

    res_data = None
    if hasattr(ctx.supabase, "rpc"):
        try:
            rpc_res = ctx.supabase.rpc(
                "cancel_own_booking", {"p_booking_id": booking.id}
            ).execute()
            if rpc_res.data:
                res_data = rpc_res.data
        except Exception as exc:
            if not _is_missing_rpc_error(exc):
                raise _translate_db_error(exc, "cancellation") from exc

    if res_data is None:
        core_cancel = {"status": "Cancelled"}
        optional_cancel = {
            "cancelled_at": cancelled_at,
            "cancellation_reason": cancel_reason,
        }
        try:
            res = (
                ctx.supabase.table("bookings")
                .update({**core_cancel, **optional_cancel})
                .eq("id", booking.id)
                .execute()
            )
            res_data = res.data
        except Exception as exc:
            if _is_missing_column_error(exc):
                try:
                    res = (
                        ctx.supabase.table("bookings")
                        .update(core_cancel)
                        .eq("id", booking.id)
                        .execute()
                    )
                    res_data = res.data
                except Exception as inner_exc:
                    raise _translate_db_error(inner_exc, "cancellation") from inner_exc
            else:
                raise _translate_db_error(exc, "cancellation") from exc

    row = res_data[0] if isinstance(res_data, list) and res_data else res_data
    if not isinstance(row, dict) or not row.get("id"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking cancellation failed or denied by RLS.",
        )

    with _LOCKS_GUARD:
        _BOOKING_AUDIT_EXTRAS[booking.id] = {
            **_BOOKING_AUDIT_EXTRAS.get(booking.id, {}),
            "cancelled_at": cancelled_at,
            "cancellation_reason": cancel_reason,
        }

    # Release vehicle availability if no other open bookings exist and it was marked Booked
    try:
        remaining = (
            ctx.supabase.table("bookings")
            .select("id,status")
            .eq("vehicle_id", booking.vehicle_id)
            .execute()
        )
        has_open = any(
            str(r.get("id")) != booking.id
            and _normalize_status(r.get("status")) not in {"Cancelled", "Completed"}
            for r in (remaining.data or [])
        )
        if not has_open:
            veh = (
                ctx.supabase.table("vehicles")
                .select("id,status")
                .eq("id", booking.vehicle_id)
                .limit(1)
                .execute()
            )
            if veh.data and veh.data[0].get("status") == "Booked":
                ctx.supabase.table("vehicles").update(
                    {"status": "Available", "is_available": True}
                ).eq("id", booking.vehicle_id).execute()
    except Exception:
        logger.debug("Skipped vehicle status release check during booking cancellation")

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    cancelled = _normalize_booking(row, ctx)
    event_service.publish(
        "booking.cancelled",
        {
            "booking_id": cancelled.id,
            "vehicle_id": cancelled.vehicle_id,
            "cancelled_at": cancelled_at,
            "reason": cancel_reason,
        },
    )
    return cancelled
