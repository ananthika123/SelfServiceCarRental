"""Payment request and response schemas for Pay at Pickup and Demo UPI."""

from typing import Literal

from pydantic import BaseModel, Field

PaymentMethod = Literal["Pay at Pickup", "Demo UPI"]
PaymentStatus = Literal["Pending", "Successful", "Failed", "Refunded"]


class PaymentCreateRequest(BaseModel):
    booking_id: str = Field(..., min_length=1)
    payment_method: PaymentMethod = "Pay at Pickup"
    upi_id: str | None = Field(default=None, max_length=120)
    simulate_outcome: Literal["success", "failed"] = "success"


class PaymentAdminStatusUpdate(BaseModel):
    payment_status: PaymentStatus
    notes: str | None = Field(default=None, max_length=240)


class PaymentResponse(BaseModel):
    id: str
    booking_id: str
    booking_code: str | None = None
    user_id: str
    vehicle_id: str | None = None
    vehicle_name: str | None = None
    customer_name: str | None = None
    customer_email: str | None = None
    payment_method: str
    payment_status: str
    payment_mode: str = "simulated"
    amount: float
    security_deposit_amount: float = 5000.0
    currency: str = "INR"
    transaction_reference: str
    upi_id: str | None = None
    notes: str | None = None
    paid_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    persisted_to_supabase: bool = True
    notice: str = "Demo Payment – No Real Money Transferred"


class PaymentListResponse(BaseModel):
    items: list[PaymentResponse]
    total: int
