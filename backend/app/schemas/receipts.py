"""Receipt and security deposit schemas."""

from typing import Literal

from pydantic import BaseModel, Field

DepositStatus = Literal[
    "Pending Release",
    "Released",
    "Hold Pending Review",
    "Partially Retained",
]
ReviewStatus = Literal["Pending Review", "Approved", "Flagged", "Resolved"]


class ReceiptResponse(BaseModel):
    id: str
    receipt_number: str
    booking_id: str
    booking_code: str | None = None
    user_id: str
    customer_name: str | None = None
    customer_email: str | None = None
    vehicle_name: str | None = None
    vehicle_plate: str | None = None
    pickup_date: str | None = None
    return_date: str | None = None
    pickup_location: str | None = None
    return_location: str | None = None
    rental_days: int = 1
    daily_rate: float = 0.0
    base_rental_fee: float
    distance_driven_km: int
    included_km: int
    extra_mileage_fee: float
    fuel_difference_pct: int
    refuel_fee: float
    damage_assessment_fee: float
    service_fee: float
    subtotal_amount: float = 0.0
    tax_amount: float = 0.0
    security_deposit_amount: float = 5000.0
    security_deposit_status: str = "Pending Release"
    total_amount: float
    payment_method: str = "Pay at Pickup"
    payment_status: str = "Pending Settlement"
    transaction_reference: str | None = None
    review_status: str = "Pending Review"
    issued_at: str | None = None


class ReceiptListResponse(BaseModel):
    items: list[ReceiptResponse]
    total: int


class ReceiptReviewUpdate(BaseModel):
    review_status: ReviewStatus
    security_deposit_status: DepositStatus | None = None
    damage_charge: float | None = Field(default=None, ge=0, le=500000)
