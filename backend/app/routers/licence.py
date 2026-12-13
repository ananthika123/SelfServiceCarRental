"""Driving licence endpoints."""

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.core.security import AuthenticatedContext, require_customer, require_fleet_manager
from app.schemas.licence import (
    LicenceResponse,
    LicenceReviewRequest,
    LicenceSubmitRequest,
)
from app.services.licence_service import (
    get_my_licence,
    list_all_licences,
    review_licence,
    submit_licence,
    upload_licence_image,
)

router = APIRouter(prefix="/licence", tags=["Driving Licence"])


@router.get("/me", response_model=LicenceResponse | None)
def read_my_licence(
    ctx: AuthenticatedContext = Depends(require_customer),
) -> LicenceResponse | None:
    """Return caller's masked driving licence status."""
    return get_my_licence(ctx)


@router.post("/submit", response_model=LicenceResponse)
def post_submit_licence(
    payload: LicenceSubmitRequest,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> LicenceResponse:
    """Submit driving licence details for simulated or manual verification."""
    return submit_licence(ctx, payload)


@router.post("/upload-image")
async def post_upload_licence_image(
    side: str = Form("front"),
    file: UploadFile = File(...),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> dict:
    """Upload validated front/back driving licence image."""
    return await upload_licence_image(ctx, side=side, file=file)


@router.get("/all", response_model=list[LicenceResponse])
def read_all_licences(
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> list[LicenceResponse]:
    """Admin/Fleet Manager: list submitted driving licences for review."""
    return list_all_licences(ctx)


@router.patch("/{user_id}/review", response_model=LicenceResponse)
def patch_review_licence(
    user_id: str,
    payload: LicenceReviewRequest,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> LicenceResponse:
    """Admin/Fleet Manager: approve or reject a customer's driving licence."""
    return review_licence(ctx, user_id, payload)
