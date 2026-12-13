"""Payment endpoints for Pay at Pickup, Demo UPI simulation, and Admin status updates."""

from fastapi import APIRouter, Depends

from app.core.security import AuthenticatedContext, require_customer, require_fleet_manager
from app.schemas.payments import (
    PaymentAdminStatusUpdate,
    PaymentCreateRequest,
    PaymentListResponse,
    PaymentResponse,
)
from app.services.payment_service import (
    admin_update_payment_status,
    create_or_process_payment,
    get_booking_payment,
    list_payments,
)

router = APIRouter(tags=["Payments"])


@router.post("/payments", response_model=PaymentResponse, status_code=201)
def post_booking_payment(
    payload: PaymentCreateRequest,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> PaymentResponse:
    """Create a Pay at Pickup record or simulate a Demo UPI payment (no real money)."""
    return create_or_process_payment(ctx, payload)


@router.get("/payments", response_model=PaymentListResponse)
def get_my_or_all_payments(
    ctx: AuthenticatedContext = Depends(require_customer),
) -> PaymentListResponse:
    """List payment records for the customer (or all fleet payments for Admin)."""
    return list_payments(ctx)


@router.get("/bookings/{booking_id}/payment", response_model=PaymentResponse)
def get_payment_for_booking(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> PaymentResponse:
    """Retrieve the authoritative payment record & breakdown for a booking."""
    return get_booking_payment(ctx, booking_id)


@router.patch("/payments/{payment_id}/status", response_model=PaymentResponse)
def patch_admin_payment_status(
    payment_id: str,
    payload: PaymentAdminStatusUpdate,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> PaymentResponse:
    """Admin-only: update booking payment status (e.g. mark Pay at Pickup as Successful or Refunded)."""
    return admin_update_payment_status(ctx, payment_id, payload)
