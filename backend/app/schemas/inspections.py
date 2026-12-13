"""Pickup and return inspection schemas."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

InspectionSide = Literal["front", "rear", "left", "right"]
DamageSeverity = Literal["None", "Minor", "Moderate", "Major"]


class PhotoReference(BaseModel):
    side: InspectionSide
    bucket: str = "inspection-photos"
    path: str = Field(..., min_length=1)
    signed_url: str | None = None
    filename: str
    uploaded_at: str | None = None
    booking_id: str | None = None
    vehicle_id: str | None = None
    customer_id: str | None = None
    inspection_type: Literal["pickup", "return"] | None = None
    upload_status: str = "uploaded"


def _validate_four_sides(photos: dict[str, PhotoReference]) -> dict[str, PhotoReference]:
    normalized = dict(photos)
    if "back" in normalized and "rear" not in normalized:
        normalized["rear"] = normalized.pop("back")
    missing = [s for s in ("front", "rear", "left", "right") if s not in normalized]
    if missing:
        raise ValueError(f"Missing required inspection sides: {', '.join(missing)}")
    return normalized


class PickupInspectionSubmit(BaseModel):
    odometer_km: int = Field(..., ge=0)
    fuel_level: int = Field(..., ge=0, le=100)
    notes: str = Field(default="", max_length=1000)
    damage_reported: bool = False
    photos: dict[str, PhotoReference]

    @model_validator(mode="after")
    def validate_photos(self) -> "PickupInspectionSubmit":
        self.photos = _validate_four_sides(self.photos)
        return self


class ReturnInspectionSubmit(BaseModel):
    odometer_km: int = Field(..., ge=0)
    fuel_level: int = Field(..., ge=0, le=100)
    notes: str = Field(default="", max_length=1000)
    damage_reported: bool = False
    damage_severity: DamageSeverity = "None"
    photos: dict[str, PhotoReference]

    @model_validator(mode="after")
    def validate_photos_and_damage(self) -> "ReturnInspectionSubmit":
        self.photos = _validate_four_sides(self.photos)
        if self.damage_reported and self.damage_severity == "None":
            self.damage_severity = "Minor"
        if not self.damage_reported:
            self.damage_severity = "None"
        return self


class ReturnChargeEstimate(BaseModel):
    base_rental_fee: float
    distance_driven_km: int
    included_km: int
    extra_km: int
    extra_mileage_fee: float
    fuel_difference_pct: int
    refuel_fee: float
    damage_assessment_fee: float
    service_fee: float
    total_amount: float


class BaselineComparison(BaseModel):
    pickup_odometer_km: int
    return_odometer_km: int
    distance_driven_km: int
    pickup_fuel_level: int
    return_fuel_level: int
    fuel_difference_pct: int
    new_damage_reported: bool
    damage_severity: str
    ai_comparison_configured: bool = False
    ai_mismatch_detected: bool = False
    ai_risk_level: str | None = None
    ai_summary: str | None = None
    comparison_status: str = "Pending Manual Review"
    comparison_note: str = (
        "Automated AI image comparison is not configured; side-by-side photos are "
        "queued for authorized manual admin review before any damage charge is applied."
    )
    pickup_photos: dict[str, PhotoReference]
    return_photos: dict[str, PhotoReference]


class InspectionActionResponse(BaseModel):
    booking_id: str
    booking_code: str
    status: str
    submitted_at: str
    comparison: BaselineComparison | None = None
    charges: ReturnChargeEstimate | None = None
