"""Backend-for-Frontend (BFF) aggregation endpoints for Customer and Admin MFEs."""

from fastapi import APIRouter, Depends, Query

from app.core.security import (
    AuthenticatedContext,
    require_customer,
    require_fleet_manager,
)
from app.schemas.bookings import BookingResponse
from app.schemas.payments import PaymentResponse
from app.schemas.receipts import ReceiptResponse
from app.schemas.vehicles import VehicleResponse
from app.services.booking_service import list_bookings
from app.services.payment_service import list_payments
from app.services.receipt_service import list_receipts
from app.services.vehicle_service import list_vehicles
from pydantic import BaseModel

router = APIRouter(prefix="/bff", tags=["BFF"])


class CustomerDashboardPayload(BaseModel):
    vehicles: list[VehicleResponse]
    bookings: list[BookingResponse]
    receipts: list[ReceiptResponse]
    payments: list[PaymentResponse] = []
    stats: dict[str, int]


class AdminDashboardPayload(BaseModel):
    vehicles: list[VehicleResponse]
    bookings: list[BookingResponse]
    receipts: list[ReceiptResponse]
    payments: list[PaymentResponse] = []
    kpis: dict[str, float | int]


@router.get("/customer-dashboard", response_model=CustomerDashboardPayload)
def get_customer_bff(
    refresh: bool = Query(default=False),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> CustomerDashboardPayload:
    """Aggregate customer-scoped bookings, receipts, and fleet availability."""
    vehicles_res = list_vehicles(available_only=False, refresh=refresh)
    bookings_res = list_bookings(ctx)
    receipts_res = list_receipts(ctx)
    try:
        payments_items = list_payments(ctx).items
    except Exception:
        payments_items = []

    available_count = sum(1 for v in vehicles_res.items if v.status == "Available")
    active_trips = sum(1 for b in bookings_res.items if b.status == "Active")
    completed = sum(1 for b in bookings_res.items if b.status == "Completed")

    return CustomerDashboardPayload(
        vehicles=vehicles_res.items,
        bookings=bookings_res.items,
        receipts=receipts_res.items,
        payments=payments_items,
        stats={
            "available_fleet": available_count,
            "total_bookings": bookings_res.total,
            "active_trips": active_trips,
            "completed_receipts": completed,
        },
    )


@router.get("/admin-dashboard", response_model=AdminDashboardPayload)
def get_admin_bff(
    refresh: bool = Query(default=False),
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> AdminDashboardPayload:
    """Aggregate admin fleet, bookings, receipts, and settlement KPIs."""
    vehicles_res = list_vehicles(available_only=False, refresh=refresh)
    bookings_res = list_bookings(ctx)
    receipts_res = list_receipts(ctx)
    try:
        payments_items = list_payments(ctx).items
    except Exception:
        payments_items = []

    available_count = sum(1 for v in vehicles_res.items if v.status == "Available")
    active_trips = sum(1 for b in bookings_res.items if b.status == "Active")
    flagged_returns = sum(
        1 for r in receipts_res.items if r.review_status == "Flagged"
    )
    settled_revenue = round(
        sum(r.total_amount for r in receipts_res.items), 2
    )

    return AdminDashboardPayload(
        vehicles=vehicles_res.items,
        bookings=bookings_res.items,
        receipts=receipts_res.items,
        payments=payments_items,
        kpis={
            "total_fleet": vehicles_res.total,
            "available_fleet": available_count,
            "active_trips": active_trips,
            "flagged_returns": flagged_returns,
            "settled_revenue": settled_revenue,
        },
    )
