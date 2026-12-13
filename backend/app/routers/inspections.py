"""Pickup & return inspection endpoints and photo upload routes."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from app.core.security import AuthenticatedContext, require_customer
from app.schemas.inspections import (
    InspectionActionResponse,
    PhotoReference,
    PickupInspectionSubmit,
    ReturnInspectionSubmit,
)
from app.services.booking_service import get_booking
from app.services.inspection_service import (
    submit_pickup_inspection,
    submit_return_inspection,
)
from app.services.storage_service import (
    list_uploaded_photos_for_stage,
    refresh_photo_references,
    remove_uploaded_photo_for_stage,
    upload_inspection_photo,
)

router = APIRouter(prefix="/bookings", tags=["Inspections"])


@router.get("/{booking_id}/inspections/photos")
def get_uploaded_inspection_photos(
    booking_id: str,
    stage: str = Query(default="pickup"),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> dict:
    """Restore uploaded inspection photos for a booking & stage across page refreshes."""
    if stage not in {"pickup", "return"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="stage must be pickup or return.",
        )
    booking = get_booking(ctx, booking_id)
    persisted_src = (
        booking.pickup_inspection if stage == "pickup" else booking.return_inspection
    ) or {}
    saved_photos = refresh_photo_references(ctx, persisted_src.get("photos"))

    drafts = list_uploaded_photos_for_stage(
        ctx,
        booking_id=booking.id,
        owner_id=booking.user_id,
        vehicle_id=booking.vehicle_id,
        stage=stage,
    )
    for side_key, ref in drafts.items():
        if side_key not in saved_photos:
            saved_photos[side_key] = ref
        elif ref.get("signed_url") and ref.get("path") == saved_photos[side_key].get("path"):
            saved_photos[side_key] = {**saved_photos[side_key], "signed_url": ref["signed_url"]}

    return {
        "booking_id": booking.id,
        "vehicle_id": booking.vehicle_id,
        "stage": stage,
        "photos": saved_photos,
        "uploaded_count": len(saved_photos),
    }


@router.post("/{booking_id}/inspections/photos", response_model=PhotoReference)
async def upload_vehicle_side_photo(
    booking_id: str,
    stage: str = Form(...),
    side: str = Form(...),
    file: UploadFile = File(...),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> PhotoReference:
    """Verify booking ownership, assigned vehicle & stage, then upload to Supabase Storage."""
    booking = get_booking(ctx, booking_id)
    if not booking.vehicle_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Booking has no assigned vehicle.",
        )
    if stage == "pickup" and booking.status != "Reserved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Pickup photos require Reserved booking status (current: {booking.status}).",
        )
    if stage == "return" and booking.status != "Active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Return photos require Active booking status (current: {booking.status}).",
        )

    file_bytes = await file.read()
    ref = upload_inspection_photo(
        ctx,
        booking_id=booking.id,
        stage=stage,
        side=side,
        file_bytes=file_bytes,
        filename=file.filename or f"{side}.jpg",
        content_type=file.content_type or "application/octet-stream",
        vehicle_id=booking.vehicle_id,
        customer_id=booking.user_id,
    )
    return PhotoReference(**ref)


@router.delete("/{booking_id}/inspections/photos/{side}")
def delete_vehicle_side_photo(
    booking_id: str,
    side: str,
    stage: str = Query(default="pickup"),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> dict:
    """Remove a draft uploaded inspection photo before final submission."""
    if stage not in {"pickup", "return"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="stage must be pickup or return.",
        )
    booking = get_booking(ctx, booking_id)
    remove_uploaded_photo_for_stage(
        ctx,
        booking_id=booking.id,
        stage=stage,
        side=side,
        owner_id=booking.user_id,
    )
    return {"removed": True, "booking_id": booking.id, "stage": stage, "side": side}


@router.post("/{booking_id}/pickup-inspection", response_model=InspectionActionResponse)
def post_pickup_inspection(
    booking_id: str,
    payload: PickupInspectionSubmit,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> InspectionActionResponse:
    """Submit 4-side pickup inspection photos, fuel/odometer baseline, and confirm pickup."""
    return submit_pickup_inspection(ctx, booking_id, payload)


@router.post("/{booking_id}/return-inspection", response_model=InspectionActionResponse)
def post_return_inspection(
    booking_id: str,
    payload: ReturnInspectionSubmit,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> InspectionActionResponse:
    """Submit return 4-side inspection, compare against pickup baseline, and compute charges."""
    return submit_return_inspection(ctx, booking_id, payload)
