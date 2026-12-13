"""Schemas for OpenCV Visual Difference Assessment & Agentic AI Inspection Orchestrator."""

from typing import Literal

from pydantic import BaseModel, Field


class SideComparisonResult(BaseModel):
    side: str
    opencv_executed: bool
    quality_ok: bool = True
    quality_issue: str | None = None
    suspected_category: str = "None Detected"
    diff_area_pct: float = 0.0
    mean_intensity_delta: float = 0.0
    anomaly_region_count: int = 0
    confidence: float = 0.0
    risk_level: Literal["low", "uncertain", "elevated", "unavailable"] = "unavailable"
    mismatch_detected: bool = False
    bounding_boxes: list[dict[str, int]] = Field(default_factory=list)
    pickup_photo_url: str | None = None
    return_photo_url: str | None = None
    diagnostic: str


class AiComparisonReportResponse(BaseModel):
    report_id: str
    booking_id: str
    vehicle_id: str
    engine: str = "OpenCV Visual Difference Engine (v1)"
    assessment_label: str = (
        "Visual Difference Assessment (OpenCV) — Not definitive damage detection; "
        "human review required before any financial charge."
    )
    overall_risk: Literal["low", "uncertain", "elevated"]
    overall_confidence: float
    requires_manual_review: bool
    mismatch_detected: bool = False
    mismatch_sides: list[str] = Field(default_factory=list)
    human_decision: Literal["pending", "approved_clean", "confirmed_damage", "rejected_false_positive"] = "pending"
    human_reviewer: str | None = None
    human_notes: str | None = None
    summary: str
    sides: list[SideComparisonResult]
    persisted_to_mongodb: bool = False
    created_at: str


class AiDecisionRequest(BaseModel):
    decision: Literal["approved_clean", "confirmed_damage", "rejected_false_positive"]
    notes: str = Field(..., min_length=3, max_length=400)
