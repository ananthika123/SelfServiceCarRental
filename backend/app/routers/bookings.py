"""Booking management endpoints."""

from fastapi import APIRouter, Body, Depends, Query, status

from app.core.security import AuthenticatedContext, require_customer
from app.schemas.bookings import (
    BookingCancelRequest,
    BookingCreate,
    BookingListResponse,
    BookingResponse,
    BookingStatusUpdate,
    BookingUpdate,
)
from app.services.booking_service import (
    cancel_booking,
    create_booking,
    get_booking,
    list_bookings,
    update_booking,
    update_booking_status,
)

router = APIRouter(prefix="/bookings", tags=["Bookings"])


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def create_customer_booking(
    payload: BookingCreate,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> BookingResponse:
    """Create a booking after validating availability and overlapping dates."""
    return create_booking(ctx, payload)


@router.get("", response_model=BookingListResponse)
def get_customer_bookings(
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> BookingListResponse:
    """List bookings for the authenticated user (or all bookings for admin)."""
    return list_bookings(ctx, status_filter=status_filter)


@router.get("/{booking_id}", response_model=BookingResponse)
def get_booking_details(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> BookingResponse:
    """Retrieve a single booking."""
    return get_booking(ctx, booking_id)


@router.patch("/{booking_id}", response_model=BookingResponse)
def edit_customer_booking(
    booking_id: str,
    payload: BookingUpdate,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> BookingResponse:
    """Edit booking dates, times, or locations prior to vehicle unlocking."""
    return update_booking(ctx, booking_id, payload)


@router.patch("/{booking_id}/status", response_model=BookingResponse)
def patch_booking_status(
    booking_id: str,
    payload: BookingStatusUpdate,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> BookingResponse:
    """Update booking status."""
    return update_booking_status(ctx, booking_id, payload)


@router.post("/{booking_id}/cancel", response_model=BookingResponse)
def post_cancel_booking(
    booking_id: str,
    payload: BookingCancelRequest | None = Body(default=None),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> BookingResponse:
    """Cancel a booking prior to vehicle unlocking."""
    return cancel_booking(ctx, booking_id, reason=payload.reason if payload else None)
