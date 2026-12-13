"""AI Vehicle Inspection Assistant & OpenCV visual comparison endpoints."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
import cv2
import numpy as np

from app.core.security import AuthenticatedContext, require_customer, require_fleet_manager
from app.schemas.ai_inspection import (
    AiComparisonReportResponse,
    AiDecisionRequest,
    SideComparisonResult,
)
from app.services.ai_inspection_service import (
    compare_raw_side_pairs,
    get_ai_report_for_booking,
    list_ai_audit_logs,
    record_human_ai_decision,
    run_ai_inspection_orchestrator,
    verify_single_return_photo_against_pickup,
)

router = APIRouter(prefix="/ai-inspections", tags=["AI Inspection Assistant"])


@router.post("/{booking_id}/analyze", response_model=AiComparisonReportResponse)
def post_analyze_booking(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> AiComparisonReportResponse:
    """Trigger OpenCV visual-difference inspection orchestrator for a completed return."""
    return run_ai_inspection_orchestrator(ctx, booking_id)


@router.get("/{booking_id}", response_model=AiComparisonReportResponse)
def get_booking_ai_report(
    booking_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> AiComparisonReportResponse:
    """Fetch existing or compute AI visual comparison report for a booking."""
    return get_ai_report_for_booking(ctx, booking_id)


@router.post("/{booking_id}/decision", response_model=AiComparisonReportResponse)
def post_human_decision(
    booking_id: str,
    payload: AiDecisionRequest,
    ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> AiComparisonReportResponse:
    """Fleet Manager / Admin: record human decision on AI visual difference report."""
    return record_human_ai_decision(ctx, booking_id, payload)


@router.post("/compare-uploads", response_model=AiComparisonReportResponse)
async def post_compare_direct_uploads(
    booking_id: str,
    vehicle_id: str,
    side: str = "front",
    pickup_file: UploadFile = File(...),
    return_file: UploadFile = File(...),
    _ctx: AuthenticatedContext = Depends(require_customer),
) -> AiComparisonReportResponse:
    """Compare two uploaded image files directly using OpenCV for demonstration."""
    if side not in {"front", "rear", "left", "right"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid vehicle side.")
    b1 = await pickup_file.read()
    b2 = await return_file.read()
    if len(b1) == 0 or len(b2) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded files cannot be empty.")
    if (
        cv2.imdecode(np.frombuffer(b1, dtype=np.uint8), cv2.IMREAD_COLOR) is None
        or cv2.imdecode(np.frombuffer(b2, dtype=np.uint8), cv2.IMREAD_COLOR) is None
    ):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Both files must be valid readable image files (PNG, JPG, JPEG, or WEBP).",
        )
    return compare_raw_side_pairs({side: (b1, b2)}, booking_id=booking_id, vehicle_id=vehicle_id)


@router.post("/{booking_id}/verify-side", response_model=SideComparisonResult)
async def post_verify_return_side_photo(
    booking_id: str,
    side: str = Form(...),
    file: UploadFile = File(...),
    ctx: AuthenticatedContext = Depends(require_customer),
) -> SideComparisonResult:
    """Immediately check a return upload against its booking's pickup baseline photo."""
    normalized_side = "rear" if side == "back" else side
    if normalized_side not in {"front", "rear", "left", "right"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid vehicle side.")
    raw = await file.read()
    if len(raw) == 0 or cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR) is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Uploaded file must be a valid readable image.",
        )
    return verify_single_return_photo_against_pickup(ctx, booking_id, normalized_side, raw)


@router.get("/audit/logs")
def get_ai_audit_logs(
    _ctx: AuthenticatedContext = Depends(require_fleet_manager),
) -> dict:
    """Fleet Manager / Admin: inspect recent AI comparison & human review audit logs."""
    items = list_ai_audit_logs()
    return {"items": items, "total": len(items)}
