"""Booking request and response schemas."""

from datetime import date, datetime, time
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

BookingStatus = Literal[
    "Pending",
    "Confirmed",
    "Ready for Pickup",
    "Reserved",
    "Unlocked",
    "Active",
    "Return Inspection",
    "Completed",
    "Cancelled",
]


class BookingCreate(BaseModel):
    vehicle_id: str = Field(..., min_length=1)
    pickup_date: date
    return_date: date
    pickup_time: str = Field(default="10:00", pattern=r"^\d{2}:\d{2}$")
    return_time: str = Field(default="10:00", pattern=r"^\d{2}:\d{2}$")
    pickup_location: str | None = Field(default=None, max_length=140)
    return_location: str | None = Field(default=None, max_length=140)
    payment_method: Literal["Pay at Pickup", "Demo UPI"] = "Pay at Pickup"

    @model_validator(mode="after")
    def validate_dates_and_times(self) -> "BookingCreate":
        start_t = time.fromisoformat(self.pickup_time)
        end_t = time.fromisoformat(self.return_time)
        start_dt = datetime.combine(self.pickup_date, start_t)
        end_dt = datetime.combine(self.return_date, end_t)
        if end_dt <= start_dt:
            raise ValueError("Return date and time must be after pickup date and time.")
        return self


class BookingUpdate(BaseModel):
    pickup_date: date | None = None
    return_date: date | None = None
    pickup_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    return_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    pickup_location: str | None = Field(default=None, max_length=140)
    return_location: str | None = Field(default=None, max_length=140)


class BookingCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=240)


class BookingStatusUpdate(BaseModel):
    status: BookingStatus
    reason: str | None = Field(default=None, max_length=240)


class BookingResponse(BaseModel):
    id: str
    booking_code: str
    user_id: str
    vehicle_id: str
    customer_name: str | None = None
    customer_email: str | None = None
    pickup_date: str
    return_date: str
    pickup_time: str = "10:00"
    return_time: str = "10:00"
    pickup_at: str | None = None
    return_at: str | None = None
    days: int
    daily_rate: float
    subtotal_amount: float = 0.0
    tax_amount: float = 0.0
    estimated_total: float = 0.0
    security_deposit_amount: float = 5000.0
    pickup_hub: str
    pickup_location: str = ""
    return_location: str = ""
    status: str
    lifecycle_stage: str = "Pickup Inspection Pending"
    is_unlocked: bool = False
    has_pickup_started: bool = False
    lock_status: str = "Locked"
    can_edit: bool = False
    can_cancel: bool = False
    edit_blocked_reason: str | None = None
    unlocked_at: str | None = None
    cancelled_at: str | None = None
    cancellation_reason: str | None = None
    pickup_code: str
    payment_method: str = "Pay at Pickup"
    payment_status: str = "Pending"
    transaction_reference: str | None = None
    payment: dict[str, Any] | None = None
    pickup_inspection: dict[str, Any] | None = None
    return_inspection: dict[str, Any] | None = None
    created_at: str | None = None


class BookingListResponse(BaseModel):
    items: list[BookingResponse]
    total: int
