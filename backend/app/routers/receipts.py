"""Receipt generation, listing, download, and admin deposit review endpoints."""

import json

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.security import (
    AuthenticatedContext,
    require_customer,
    require_fleet_manager,
)
from app.schemas.receipts import (
    ReceiptListResponse,
    ReceiptResponse,
    ReceiptReviewUpdate,
)
from app.services.receipt_service import (
    generate_receipt_for_booking,
    get_receipt_for_booking,
    initiate_deposit_release,
    list_receipts,
    update_receipt_review,
)

router = APIRouter(tags=["Receipts"])


@router.get("/receipts", response_model=ReceiptListResponse)
def get_all_receipts(
    ctx: AuthenticatedContext = Depends(require_customer),
) -> ReceiptListResponse:
    """List receipts for the current customer (or all receipts for admin)."""
    return list_receipts(ctx)


@router.post(
    "/bookings/{booking_id}/receipt",
    response_model=ReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_generate_receipt(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> ReceiptResponse:
    """Generate and persist a digital return receipt for a completed booking."""
    return generate_receipt_for_booking(ctx, booking_id)


@router.get("/bookings/{booking_id}/receipt", response_model=ReceiptResponse)
def get_booking_receipt(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> ReceiptResponse:
    """Retrieve a booking's digital return receipt."""
    return get_receipt_for_booking(ctx, booking_id)


@router.get("/bookings/{booking_id}/receipt/download")
def download_booking_receipt(
    booking_id: str,
    format_type: str = Query(default="json", alias="format"),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> Response:
    """Download a digital return receipt as JSON or plain-text summary."""
    receipt = get_receipt_for_booking(ctx, booking_id)
    if format_type == "txt":
        body = (
            f"FleetPass Digital Return Receipt\n"
            f"Receipt Number: {receipt.receipt_number}\n"
            f"Booking ID: {receipt.booking_code or receipt.booking_id}\n"
            f"Customer: {receipt.customer_name or 'N/A'} ({receipt.customer_email or 'N/A'})\n"
            f"Vehicle: {receipt.vehicle_name or 'N/A'} (Plate: {receipt.vehicle_plate or 'N/A'})\n"
            f"Pickup: {receipt.pickup_date or 'N/A'} at {receipt.pickup_location or 'N/A'}\n"
            f"Return: {receipt.return_date or 'N/A'} at {receipt.return_location or 'N/A'}\n"
            f"Rental Duration: {receipt.rental_days} day(s) @ INR {receipt.daily_rate:,.2f}/day\n"
            f"Issued At: {receipt.issued_at}\n"
            f"----------------------------------------\n"
            f"Base Rental: INR {receipt.base_rental_fee:,.2f}\n"
            f"Distance Driven: {receipt.distance_driven_km} km (Included: {receipt.included_km} km)\n"
            f"Extra Mileage Fee: INR {receipt.extra_mileage_fee:,.2f}\n"
            f"Fuel Difference: {receipt.fuel_difference_pct}% | Refuel Fee: INR {receipt.refuel_fee:,.2f}\n"
            f"Authorized Damage Charge: INR {receipt.damage_assessment_fee:,.2f}\n"
            f"Service Fee: INR {receipt.service_fee:,.2f}\n"
            f"Subtotal: INR {receipt.subtotal_amount:,.2f}\n"
            f"GST (18%): INR {receipt.tax_amount:,.2f}\n"
            f"Total Charged: INR {receipt.total_amount:,.2f}\n"
            f"Payment Method: {receipt.payment_method}\n"
            f"Payment Status: {receipt.payment_status}\n"
            f"Transaction Reference: {receipt.transaction_reference or 'N/A'}\n"
            f"Security Deposit (INR {receipt.security_deposit_amount:,.2f} - Refundable): {receipt.security_deposit_status}\n"
            f"Review Status: {receipt.review_status}\n"
        )
        return Response(
            content=body,
            media_type="text/plain",
            headers={
                "Content-Disposition": f'attachment; filename="{receipt.receipt_number}.txt"'
            },
        )

    return Response(
        content=json.dumps(receipt.model_dump(), indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{receipt.receipt_number}.json"'
        },
    )


@router.post("/receipts/{receipt_id}/initiate-deposit-release")
def post_initiate_deposit_release(
    receipt_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> dict:
    """Customer/Admin: initiate simulated security deposit release workflow."""
    return initiate_deposit_release(ctx, receipt_id)


@router.patch("/receipts/{receipt_id}/review", response_model=ReceiptResponse)
def patch_receipt_review(
    receipt_id: str,
    payload: ReceiptReviewUpdate,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> ReceiptResponse:
    """Admin / Fleet Manager: approve/flag receipt inspection and authorize deposit release."""
    return update_receipt_review(ctx, receipt_id, payload)
