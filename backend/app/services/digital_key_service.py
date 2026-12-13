"""Digital car unlock & mobile vehicle unlock service with SimulatedSmartLockAdapter."""

from abc import ABC, abstractmethod
from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import secrets
from threading import Lock
import uuid

from fastapi import HTTPException, status

from app.core.observability import metrics_collector, unlock_rate_limiter
from app.core.security import AuthenticatedContext
from app.core.timezone import format_ist_display, now_ist, parse_booking_datetime_ist, to_ist
from app.schemas.digital_key import (
    DigitalKeyOverrideRequest,
    DigitalKeyTokenResponse,
    DigitalUnlockExecuteRequest,
    DigitalUnlockResultResponse,
    VehicleLockStatusResponse,
    VehicleUnlockEventOut,
    VehicleUnlockRequest,
    VehicleUnlockResponse,
)
from app.services.booking_service import _normalize_booking, get_booking
from app.services.event_service import event_service
from app.services.vehicle_service import _normalize_vehicle

logger = logging.getLogger("fleetpass.digital_key")

TOKEN_TTL_SECONDS = 120
MAX_UNLOCK_RETRIES = 2
PICKUP_EARLY_GRACE = timedelta(hours=6)
RETURN_LATE_GRACE = timedelta(hours=1)

_LOCK = Lock()
_SESSIONS_BY_HASH: dict[str, dict] = {}
_BOOKING_COMMAND_LOGS: deque[dict] = deque(maxlen=200)
_VEHICLE_UNLOCK_FALLBACK_LOGS: deque[dict] = deque(maxlen=400)
_VEHICLE_LOCK_CACHE: dict[tuple[str, str], str] = {}
_UNLOCK_TABLE_MISSING = False


class SmartLockAdapter(ABC):
    """Extensible telematics / OEM / IoT vehicle smart-lock interface (BLE / IoT / OEM APIs)."""

    adapter_mode: str

    @abstractmethod
    def send_unlock_command(
        self, *, vehicle_id: str, booking_id: str, simulate_failure: bool = False
    ) -> tuple[bool, str]:
        """Dispatch unlock command and return (success, diagnostic_message)."""


class SimulatedSmartLockAdapter(SmartLockAdapter):
    """Hackathon simulated lock adapter — clearly distinct from physical car hardware."""

    adapter_mode = "simulated_smart_lock"

    def send_unlock_command(
        self, *, vehicle_id: str, booking_id: str, simulate_failure: bool = False
    ) -> tuple[bool, str]:
        if simulate_failure:
            return (
                False,
                "Simulated lock timeout: vehicle telematics unit did not acknowledge within 3s.",
            )
        return (
            True,
            f"Simulated smart-lock unlocked vehicle {vehicle_id} (booking {booking_id}).",
        )


_ADAPTER = SimulatedSmartLockAdapter()


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "pgrst205" in msg
        or "42p01" in msg
        or "could not find the table" in msg
        or "does not exist" in msg
    )


def _persist_unlock_event(
    ctx: AuthenticatedContext,
    *,
    vehicle_id: str,
    booking_id: str | None,
    lock_status: str,
    unlock_result: str,
    failure_reason: str | None,
    command_id: str,
    unlocked_at: str,
) -> tuple[VehicleUnlockEventOut, bool]:
    """Record every successful and failed unlock attempt to Supabase (or fail explicitly on DB error)."""
    row_payload = {
        "vehicle_id": vehicle_id,
        "booking_id": booking_id,
        "customer_id": ctx.user.id,
        "lock_status": lock_status,
        "unlock_result": unlock_result,
        "failure_reason": failure_reason,
        "adapter_mode": _ADAPTER.adapter_mode,
        "command_id": command_id,
        "unlocked_at": unlocked_at,
    }
    persisted = False
    event_id = f"unl-{uuid.uuid4().hex[:10]}"
    global _UNLOCK_TABLE_MISSING
    if _UNLOCK_TABLE_MISSING:
        persisted = False
    else:
        try:
            res = ctx.supabase.table("vehicle_unlock_events").insert(row_payload).execute()
            if res.data:
                event_id = str(res.data[0].get("id") or event_id)
            persisted = True
        except Exception as exc:
            if _is_missing_table_error(exc):
                _UNLOCK_TABLE_MISSING = True
                logger.warning(
                    "vehicle_unlock_events table missing in Supabase; run backend/sql/004_vehicle_unlock_events.sql. Falling back to in-memory log."
                )
            else:
                logger.error("Database failure saving vehicle unlock event: %s", type(exc).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Database error while recording unlock attempt. Vehicle remains Locked.",
                ) from exc

    event_obj = VehicleUnlockEventOut(
        id=event_id,
        vehicle_id=vehicle_id,
        booking_id=booking_id,
        customer_id=ctx.user.id,
        lock_status=lock_status,  # type: ignore[arg-type]
        unlock_result=unlock_result,  # type: ignore[arg-type]
        failure_reason=failure_reason,
        adapter_mode=_ADAPTER.adapter_mode,
        command_id=command_id,
        unlocked_at=unlocked_at,
    )
    with _LOCK:
        _VEHICLE_UNLOCK_FALLBACK_LOGS.appendleft(event_obj.model_dump())
        if unlock_result == "success" and booking_id:
            _VEHICLE_LOCK_CACHE[(vehicle_id, booking_id)] = "Unlocked"
    return event_obj, persisted


def is_booking_unlocked(
    ctx: AuthenticatedContext | None, booking_id: str, vehicle_id: str | None = None
) -> tuple[bool, str | None]:
    """Return (True, unlocked_at_iso) if digital unlock already occurred for this booking."""
    with _LOCK:
        if vehicle_id and _VEHICLE_LOCK_CACHE.get((vehicle_id, booking_id)) == "Unlocked":
            for item in _VEHICLE_UNLOCK_FALLBACK_LOGS:
                if item.get("booking_id") == booking_id and item.get("lock_status") == "Unlocked":
                    return True, str(item.get("unlocked_at") or datetime.now(timezone.utc).isoformat())
            for item in _BOOKING_COMMAND_LOGS:
                if item.get("booking_id") == booking_id and item.get("status") in {
                    "unlocked",
                    "manual_override",
                }:
                    return True, str(item.get("timestamp") or datetime.now(timezone.utc).isoformat())
            return True, datetime.now(timezone.utc).isoformat()

        for item in _BOOKING_COMMAND_LOGS:
            if item.get("booking_id") == booking_id and item.get("status") in {
                "unlocked",
                "manual_override",
            }:
                return True, str(item.get("timestamp") or datetime.now(timezone.utc).isoformat())

        for item in _VEHICLE_UNLOCK_FALLBACK_LOGS:
            if item.get("booking_id") == booking_id and item.get("unlock_result") in {
                "success",
                "already_unlocked",
            }:
                return True, str(item.get("unlocked_at") or datetime.now(timezone.utc).isoformat())

    if ctx is not None and not _UNLOCK_TABLE_MISSING:
        try:
            res = (
                ctx.supabase.table("vehicle_unlock_events")
                .select("unlocked_at,lock_status,unlock_result")
                .eq("booking_id", booking_id)
                .order("unlocked_at", desc=True)
                .limit(5)
                .execute()
            )
            for row in res.data or []:
                if (
                    row.get("lock_status") == "Unlocked"
                    or row.get("unlock_result") in {"success", "already_unlocked"}
                ):
                    ts = str(row.get("unlocked_at") or datetime.now(timezone.utc).isoformat())
                    if vehicle_id:
                        with _LOCK:
                            _VEHICLE_LOCK_CACHE[(vehicle_id, booking_id)] = "Unlocked"
                    return True, ts
        except Exception:
            pass

    return False, None


def _fetch_unlock_history(
    ctx: AuthenticatedContext, vehicle_id: str, booking_id: str | None = None
) -> list[VehicleUnlockEventOut]:
    """Fetch unlock events for a vehicle (scoped to booking_id when provided)."""
    global _UNLOCK_TABLE_MISSING
    if not _UNLOCK_TABLE_MISSING:
        try:
            query = (
                ctx.supabase.table("vehicle_unlock_events")
                .select("*")
                .eq("vehicle_id", vehicle_id)
            )
            if ctx.user.role not in {"admin", "fleet_manager"}:
                query = query.eq("customer_id", ctx.user.id)
            res = query.order("unlocked_at", desc=True).limit(50).execute()
            rows = res.data or []
            if rows:
                out: list[VehicleUnlockEventOut] = []
                for row in rows:
                    row_booking_id = str(row["booking_id"]) if row.get("booking_id") else None
                    if booking_id and row_booking_id and row_booking_id != booking_id:
                        continue
                    out.append(
                        VehicleUnlockEventOut(
                            id=str(row.get("id") or uuid.uuid4()),
                            vehicle_id=str(row.get("vehicle_id") or vehicle_id),
                            booking_id=row_booking_id,
                            customer_id=str(row.get("customer_id") or ctx.user.id),
                            lock_status=row.get("lock_status") or "Locked",
                            unlock_result=row.get("unlock_result") or "failed",
                            failure_reason=row.get("failure_reason"),
                            adapter_mode=row.get("adapter_mode") or _ADAPTER.adapter_mode,
                            command_id=str(row.get("command_id") or "CMD"),
                            unlocked_at=str(row.get("unlocked_at") or now_ist().isoformat()),
                        )
                    )
                return out[:25]
        except Exception as exc:
            if _is_missing_table_error(exc):
                _UNLOCK_TABLE_MISSING = True
            else:
                logger.error("Database failure reading unlock history: %s", type(exc).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Database failure while retrieving unlock history.",
                ) from exc

    with _LOCK:
        fallback = [
            VehicleUnlockEventOut(**item)
            for item in _VEHICLE_UNLOCK_FALLBACK_LOGS
            if item["vehicle_id"] == vehicle_id
            and (not booking_id or not item.get("booking_id") or item.get("booking_id") == booking_id)
            and (
                ctx.user.role in {"admin", "fleet_manager"}
                or item["customer_id"] == ctx.user.id
            )
        ]
    return fallback[:25]


def _resolve_customer_vehicle_booking(
    ctx: AuthenticatedContext,
    vehicle_id: str,
    requested_booking_id: str | None = None,
) -> tuple[object | None, str | None]:
    """Find caller's booking for vehicle_id and return (booking, denial_reason)."""
    try:
        res = (
            ctx.supabase.table("bookings")
            .select("*")
            .eq("vehicle_id", vehicle_id)
            .execute()
        )
        rows = res.data or []
    except Exception as exc:
        logger.error("Database failure querying bookings for unlock: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database failure while verifying booking authorization.",
        ) from exc

    if requested_booking_id:
        matching_requested = [
            r
            for r in rows
            if str(r.get("id")) == requested_booking_id
            or str(r.get("booking_code")) == requested_booking_id
        ]
        if matching_requested:
            target = matching_requested[0]
            if str(target.get("user_id")) != ctx.user.id:
                return None, "Access Denied: you cannot unlock another customer's booked vehicle."
            return _normalize_booking(target, ctx), None
        # Check if booking exists on a different vehicle or belongs to someone else
        own_or_missing = [
            r for r in rows if str(r.get("user_id")) == ctx.user.id
        ]
        if not own_or_missing:
            return None, "Access Denied: booking does not match your account and this vehicle."

    own_rows = [r for r in rows if str(r.get("user_id")) == ctx.user.id]
    if not own_rows:
        if rows:
            return None, "Access Denied: this vehicle is reserved by another customer."
        return None, "Access Denied: no booking found for your account on this vehicle."

    priority = {"Active": 0, "Reserved": 1, "Confirmed": 1, "Ready for Pickup": 1, "Completed": 2, "Cancelled": 3}
    normalized = [_normalize_booking(r, ctx) for r in own_rows]
    normalized.sort(
        key=lambda b: (
            priority.get(b.status, 4),
            b.pickup_date or "",
        )
    )
    return normalized[0], None


def _evaluate_booking_unlock_eligibility(
    booking,
    *,
    now_utc: datetime | None = None,
) -> tuple[bool, str | None]:
    """Validate booking status and permitted Asia/Kolkata (IST) pickup/rental time window."""
    if booking is None:
        return False, "Access Denied: no active booking for this vehicle."

    if booking.status == "Cancelled":
        return False, "Access Denied: booking has been cancelled."
    if booking.status == "Completed":
        return False, "Access Denied: booking has already been completed."
    if booking.status not in {"Reserved", "Confirmed", "Ready for Pickup", "Active"}:
        return False, f"Access Denied: booking status '{booking.status}' does not permit unlock."

    pickup_dt_ist = parse_booking_datetime_ist(
        booking.pickup_date, booking.pickup_time, getattr(booking, "pickup_at", None)
    )
    return_dt_ist = parse_booking_datetime_ist(
        booking.return_date, booking.return_time, getattr(booking, "return_at", None)
    )
    current_ist = to_ist(now_utc) if now_utc else now_ist()

    if pickup_dt_ist and return_dt_ist:
        window_start = pickup_dt_ist - PICKUP_EARLY_GRACE
        window_end = return_dt_ist + RETURN_LATE_GRACE
        if current_ist < window_start:
            return (
                False,
                f"Access Denied: outside permitted pickup time (unlock opens at {format_ist_display(window_start)}).",
            )
        if current_ist > window_end:
            return (
                False,
                f"Access Denied: rental window expired at {format_ist_display(return_dt_ist)}.",
            )
    return True, None


def _is_already_unlocked(
    vehicle_id: str,
    booking_id: str,
    history: list[VehicleUnlockEventOut],
) -> bool:
    for event in history:
        if event.booking_id == booking_id:
            if event.unlock_result == "success" and event.lock_status == "Unlocked":
                return True
            if event.lock_status == "Locked" and event.unlock_result == "failed":
                continue
    with _LOCK:
        return _VEHICLE_LOCK_CACHE.get((vehicle_id, booking_id)) == "Unlocked"


def _load_vehicle_for_unlock(ctx: AuthenticatedContext, vehicle_id: str):
    try:
        veh_res = (
            ctx.supabase.table("vehicles")
            .select("*")
            .eq("id", vehicle_id)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        logger.error("Database failure loading vehicle %s: %s", vehicle_id, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database failure while verifying vehicle.",
        ) from exc

    if not veh_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )
    return _normalize_vehicle(veh_res.data[0])


def get_vehicle_lock_status(
    ctx: AuthenticatedContext,
    vehicle_id: str,
    booking_id: str | None = None,
) -> VehicleLockStatusResponse:
    """Return current vehicle lock status, booking eligibility, and unlock history."""
    vehicle = _load_vehicle_for_unlock(ctx, vehicle_id)
    booking, ownership_denial = _resolve_customer_vehicle_booking(
        ctx, vehicle_id, requested_booking_id=booking_id
    )
    history = _fetch_unlock_history(
        ctx, vehicle_id, booking_id=booking.id if booking is not None else None
    )

    if ownership_denial or booking is None:
        return VehicleLockStatusResponse(
            vehicle_id=vehicle.id,
            vehicle=vehicle.model_dump(),
            booking=None,
            lock_status="Access Denied",
            can_unlock=False,
            denial_reason=ownership_denial or "Access Denied: no booking found.",
            adapter_mode=_ADAPTER.adapter_mode,
            unlock_history=history,
        )

    allowed, window_denial = _evaluate_booking_unlock_eligibility(booking)
    already_unlocked = _is_already_unlocked(vehicle.id, booking.id, history)

    if not allowed:
        current_status = "Access Denied"
        can_unlock = False
        denial_reason = window_denial
    elif already_unlocked:
        current_status = "Unlocked"
        can_unlock = False
        denial_reason = None
    else:
        current_status = "Locked"
        can_unlock = True
        denial_reason = None

    return VehicleLockStatusResponse(
        vehicle_id=vehicle.id,
        vehicle=vehicle.model_dump(),
        booking=booking.model_dump(),
        lock_status=current_status,  # type: ignore[arg-type]
        can_unlock=can_unlock,
        denial_reason=denial_reason,
        adapter_mode=_ADAPTER.adapter_mode,
        unlock_history=history,
    )


def unlock_vehicle_by_id(
    ctx: AuthenticatedContext,
    vehicle_id: str,
    payload: VehicleUnlockRequest | None = None,
) -> VehicleUnlockResponse:
    """Authenticate customer, verify booking/window/lock state, execute simulated unlock, and persist audit log."""
    req = payload or VehicleUnlockRequest()
    now_iso = now_ist().isoformat()
    command_id = f"CMD-{uuid.uuid4().hex[:8].upper()}"

    vehicle = _load_vehicle_for_unlock(ctx, vehicle_id)
    booking, ownership_denial = _resolve_customer_vehicle_booking(
        ctx, vehicle.id, requested_booking_id=req.booking_id
    )

    if ownership_denial or booking is None:
        reason = ownership_denial or "Access Denied: you do not have an active booking for this vehicle."
        _persist_unlock_event(
            ctx,
            vehicle_id=vehicle.id,
            booking_id=None,
            lock_status="Access Denied",
            unlock_result="denied",
            failure_reason=reason,
            command_id=command_id,
            unlocked_at=now_iso,
        )
        metrics_collector.record_domain_failure("vehicle_unlock", reason)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    allowed_rate, retry_after = unlock_rate_limiter.allow(f"{ctx.user.id}:{vehicle.id}:{booking.id}")
    if not allowed_rate:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many unlock requests. Retry in {retry_after}s.",
        )

    allowed, window_denial = _evaluate_booking_unlock_eligibility(booking)
    if not allowed:
        reason = window_denial or "Access Denied: booking cannot be unlocked."
        _persist_unlock_event(
            ctx,
            vehicle_id=vehicle.id,
            booking_id=booking.id,
            lock_status="Access Denied",
            unlock_result="denied",
            failure_reason=reason,
            command_id=command_id,
            unlocked_at=now_iso,
        )
        metrics_collector.record_domain_failure("vehicle_unlock", reason)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    history = _fetch_unlock_history(ctx, vehicle.id)
    if _is_already_unlocked(vehicle.id, booking.id, history):
        dup_reason = "Vehicle is already unlocked for this booking."
        _persist_unlock_event(
            ctx,
            vehicle_id=vehicle.id,
            booking_id=booking.id,
            lock_status="Unlocked",
            unlock_result="already_unlocked",
            failure_reason=dup_reason,
            command_id=command_id,
            unlocked_at=now_iso,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=dup_reason,
        )

    attempts = 0
    ok = False
    diag = ""
    while attempts <= MAX_UNLOCK_RETRIES:
        attempts += 1
        ok, diag = _ADAPTER.send_unlock_command(
            vehicle_id=vehicle.id,
            booking_id=booking.id,
            simulate_failure=req.simulate_failure,
        )
        if ok:
            break

    if not ok:
        _persist_unlock_event(
            ctx,
            vehicle_id=vehicle.id,
            booking_id=booking.id,
            lock_status="Locked",
            unlock_result="failed",
            failure_reason=diag,
            command_id=command_id,
            unlocked_at=now_iso,
        )
        metrics_collector.record_domain_failure("vehicle_unlock", diag)
        event_service.publish(
            "DigitalUnlockFailed",
            {
                "booking_id": booking.id,
                "vehicle_id": vehicle.id,
                "user_id": ctx.user.id,
                "reason": diag,
                "retry_count": attempts - 1,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{diag} Retried {attempts - 1}x.",
        )

    _, persisted = _persist_unlock_event(
        ctx,
        vehicle_id=vehicle.id,
        booking_id=booking.id,
        lock_status="Unlocked",
        unlock_result="success",
        failure_reason=None,
        command_id=command_id,
        unlocked_at=now_iso,
    )

    event_service.publish(
        "VehicleUnlocked",
        {
            "booking_id": booking.id,
            "vehicle_id": vehicle.id,
            "user_id": ctx.user.id,
            "command_id": command_id,
            "summary": diag,
        },
    )

    updated_history = _fetch_unlock_history(ctx, vehicle.id, booking_id=booking.id)
    notice = (
        "Simulated smart-lock unlocked the vehicle (hackathon demo — physical vehicles require OEM telematics/BLE hardware)."
        if persisted
        else "Simulated unlock succeeded in local fallback mode (apply backend/sql/004_vehicle_unlock_events.sql for Supabase log persistence)."
    )
    return VehicleUnlockResponse(
        vehicle_id=vehicle.id,
        booking_id=booking.id,
        customer_id=ctx.user.id,
        lock_status="Unlocked",
        unlock_result="success",
        command_id=command_id,
        adapter_mode=_ADAPTER.adapter_mode,
        retry_count=attempts - 1,
        message=diag,
        notice=notice,
        persisted_to_supabase=persisted,
        timestamp=now_iso,
        unlock_history=updated_history,
    )


def request_digital_key(
    ctx: AuthenticatedContext, booking_id: str
) -> DigitalKeyTokenResponse:
    """Issue a short-lived, single-use digital unlock token after booking & pickup checks."""
    allowed, retry_after = unlock_rate_limiter.allow(f"{ctx.user.id}:{booking_id}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Digital unlock rate limit reached. Retry in {retry_after}s.",
        )

    booking = get_booking(ctx, booking_id)
    allowed_window, denial_reason = _evaluate_booking_unlock_eligibility(booking)
    if not allowed_window:
        cmd_id = f"CMD-{uuid.uuid4().hex[:8].upper()}"
        _persist_unlock_event(
            ctx,
            vehicle_id=booking.vehicle_id,
            booking_id=booking.id,
            lock_status="Access Denied",
            unlock_result="denied",
            failure_reason=denial_reason,
            command_id=cmd_id,
            unlocked_at=now_ist().isoformat(),
        )
        metrics_collector.record_domain_failure("digital_unlock", denial_reason or "Window denied")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=denial_reason or "Access Denied: booking not eligible for unlock.",
        )

    history = _fetch_unlock_history(ctx, booking.vehicle_id, booking_id=booking.id)
    if _is_already_unlocked(booking.vehicle_id, booking.id, history):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Vehicle is already unlocked for this booking.",
        )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=TOKEN_TTL_SECONDS)
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    session_id = str(uuid.uuid4())

    session = {
        "session_id": session_id,
        "booking_id": booking.id,
        "user_id": ctx.user.id,
        "vehicle_id": booking.vehicle_id,
        "token_hash": token_hash,
        "status": "issued",
        "retry_count": 0,
        "expires_at": expires_at,
        "used_at": None,
    }
    with _LOCK:
        _SESSIONS_BY_HASH[token_hash] = session

    try:
        ctx.supabase.table("digital_key_sessions").insert(
            {
                "id": session_id,
                "booking_id": booking.id,
                "user_id": ctx.user.id,
                "vehicle_id": booking.vehicle_id,
                "token_hash": token_hash,
                "adapter_mode": _ADAPTER.adapter_mode,
                "status": "issued",
                "expires_at": expires_at.isoformat(),
            }
        ).execute()
    except Exception:
        pass

    event_service.publish(
        "DigitalKeyRequested",
        {
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "user_id": ctx.user.id,
            "session_id": session_id,
            "expires_at": expires_at.isoformat(),
        },
    )
    return DigitalKeyTokenResponse(
        session_id=session_id,
        booking_id=booking.id,
        vehicle_id=booking.vehicle_id,
        unlock_token=raw_token,
        expires_at=expires_at.isoformat(),
        ttl_seconds=TOKEN_TTL_SECONDS,
    )


def execute_digital_unlock(
    ctx: AuthenticatedContext, booking_id: str, payload: DigitalUnlockExecuteRequest
) -> DigitalUnlockResultResponse:
    """Validate single-use digital unlock token & dispatch simulated unlock command with retries."""
    booking = get_booking(ctx, booking_id)
    allowed_window, denial_reason = _evaluate_booking_unlock_eligibility(booking)
    if not allowed_window:
        metrics_collector.record_domain_failure("digital_unlock", denial_reason or "Window denied")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=denial_reason or "Access Denied: booking not eligible for unlock.",
        )
    history = _fetch_unlock_history(ctx, booking.vehicle_id, booking_id=booking.id)
    if _is_already_unlocked(booking.vehicle_id, booking.id, history):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Vehicle is already unlocked for this booking.",
        )
    token_hash = _hash_token(payload.unlock_token)
    now = now_ist()

    with _LOCK:
        session = _SESSIONS_BY_HASH.get(token_hash)
        if not session or session["booking_id"] != booking.id:
            metrics_collector.record_domain_failure("digital_unlock", "Invalid unlock token")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid digital unlock token for this booking.",
            )
        if session["user_id"] != ctx.user.id and ctx.user.role not in {"admin", "fleet_manager"}:
            metrics_collector.record_domain_failure("digital_unlock", "Unauthorized unlock caller")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to use this digital unlock token.",
            )
        if session["used_at"] is not None or session["status"] == "unlocked":
            metrics_collector.record_domain_failure("digital_unlock", "Replay attempt blocked")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Digital unlock token has already been used (single-use enforcement).",
            )
        if now > session["expires_at"]:
            session["status"] = "expired"
            metrics_collector.record_domain_failure("digital_unlock", "Expired unlock token")
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Digital unlock token has expired. Request a new key token.",
            )

        attempts = 0
        ok = False
        diag = ""
        while attempts <= MAX_UNLOCK_RETRIES:
            attempts += 1
            ok, diag = _ADAPTER.send_unlock_command(
                vehicle_id=booking.vehicle_id,
                booking_id=booking.id,
                simulate_failure=payload.simulate_failure,
            )
            if ok:
                break

        session["retry_count"] = attempts - 1
        session["used_at"] = now if ok else None
        session["status"] = "unlocked" if ok else "failed"

        command_id = f"CMD-{uuid.uuid4().hex[:8].upper()}"
        log_entry = {
            "command_id": command_id,
            "session_id": session["session_id"],
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "user_id": ctx.user.id,
            "status": session["status"],
            "retry_count": session["retry_count"],
            "adapter_mode": _ADAPTER.adapter_mode,
            "message": diag,
            "timestamp": now.isoformat(),
        }
        _BOOKING_COMMAND_LOGS.appendleft(log_entry)

    if not ok:
        metrics_collector.record_domain_failure("digital_unlock", diag)
        event_service.publish(
            "DigitalUnlockFailed",
            {
                "booking_id": booking.id,
                "vehicle_id": booking.vehicle_id,
                "user_id": ctx.user.id,
                "reason": diag,
                "retry_count": attempts - 1,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{diag} Retried {attempts - 1}x. Request a fresh token or contact Fleet Support for manual override.",
        )

    with _LOCK:
        _VEHICLE_LOCK_CACHE[(booking.vehicle_id, booking.id)] = "Unlocked"
    try:
        _persist_unlock_event(
            ctx,
            vehicle_id=booking.vehicle_id,
            booking_id=booking.id,
            lock_status="Unlocked",
            unlock_result="success",
            failure_reason=None,
            command_id=command_id,
            unlocked_at=now.isoformat(),
        )
    except HTTPException:
        pass

    event_service.publish(
        "VehicleUnlocked",
        {
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "user_id": ctx.user.id,
            "command_id": command_id,
            "summary": diag,
        },
    )
    return DigitalUnlockResultResponse(
        session_id=session["session_id"],
        booking_id=booking.id,
        vehicle_id=booking.vehicle_id,
        lock_status="unlocked",
        retry_count=attempts - 1,
        command_id=command_id,
        message=diag,
        notice="Simulated smart-lock unlock succeeded (demo mode — not physical hardware).",
        timestamp=now.isoformat(),
    )


def manual_override_unlock(
    ctx: AuthenticatedContext, booking_id: str, payload: DigitalKeyOverrideRequest
) -> dict:
    """Fleet Manager / Admin manual override for unlock failures."""
    booking = get_booking(ctx, booking_id)
    now = datetime.now(timezone.utc).isoformat()
    command_id = f"OVR-{uuid.uuid4().hex[:8].upper()}"
    entry = {
        "command_id": command_id,
        "booking_id": booking.id,
        "vehicle_id": booking.vehicle_id,
        "user_id": ctx.user.id,
        "status": "manual_override",
        "retry_count": 0,
        "adapter_mode": _ADAPTER.adapter_mode,
        "message": f"Manual override by {ctx.user.full_name}: {payload.reason}",
        "timestamp": now,
    }
    with _LOCK:
        _BOOKING_COMMAND_LOGS.appendleft(entry)
        _VEHICLE_LOCK_CACHE[(booking.vehicle_id, booking.id)] = "Unlocked"
    event_service.publish(
        "VehicleUnlocked",
        {
            "booking_id": booking.id,
            "vehicle_id": booking.vehicle_id,
            "override": True,
            "summary": entry["message"],
        },
    )
    return entry


def get_unlock_command_history(
    ctx: AuthenticatedContext, booking_id: str
) -> list[dict]:
    booking = get_booking(ctx, booking_id)
    with _LOCK:
        return [item for item in _BOOKING_COMMAND_LOGS if item["booking_id"] == booking.id]


def list_all_unlock_events(ctx: AuthenticatedContext, limit: int = 50) -> list[dict]:
    """Admin / Fleet Manager: list recent vehicle unlock events across all bookings."""
    global _UNLOCK_TABLE_MISSING
    if not _UNLOCK_TABLE_MISSING:
        try:
            res = (
                ctx.supabase.table("vehicle_unlock_events")
                .select("*")
                .order("unlocked_at", desc=True)
                .limit(limit)
                .execute()
            )
            if res.data:
                return list(res.data)
        except Exception as exc:
            if _is_missing_table_error(exc):
                _UNLOCK_TABLE_MISSING = True
            else:
                logger.warning("Failed to list unlock audit logs: %s", type(exc).__name__)
    with _LOCK:
        combined = list(_VEHICLE_UNLOCK_FALLBACK_LOGS) + list(_BOOKING_COMMAND_LOGS)
    return combined[:limit]
