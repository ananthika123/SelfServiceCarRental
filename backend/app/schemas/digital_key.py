"""Schemas for Digital Key issuance, Mobile Car Unlock, and Simulated Smart-Lock logs."""

from typing import Literal

from pydantic import BaseModel, Field

LockStatusType = Literal["Locked", "Unlocking", "Unlocked", "Access Denied"]
UnlockResultType = Literal["success", "denied", "already_unlocked", "failed"]


class DigitalUnlockExecuteRequest(BaseModel):
    unlock_token: str = Field(..., min_length=16, max_length=256)
    simulate_failure: bool = False


class DigitalKeyOverrideRequest(BaseModel):
    reason: str = Field(..., min_length=4, max_length=240)


class DigitalKeyTokenResponse(BaseModel):
    session_id: str
    booking_id: str
    vehicle_id: str
    unlock_token: str
    expires_at: str
    ttl_seconds: int
    single_use: bool = True
    adapter_mode: str = "simulated_smart_lock"
    notice: str = (
        "Simulated smart-lock adapter for hackathon demo; physical vehicle doors "
        "require manufacturer telematics or IoT lock hardware."
    )


class DigitalUnlockResultResponse(BaseModel):
    session_id: str
    booking_id: str
    vehicle_id: str
    lock_status: str
    adapter_mode: str = "simulated_smart_lock"
    retry_count: int = 0
    command_id: str
    message: str
    notice: str
    timestamp: str


class VehicleUnlockRequest(BaseModel):
    booking_id: str | None = None
    simulate_failure: bool = False


class VehicleUnlockEventOut(BaseModel):
    id: str
    vehicle_id: str
    booking_id: str | None = None
    customer_id: str
    lock_status: LockStatusType
    unlock_result: UnlockResultType
    failure_reason: str | None = None
    adapter_mode: str = "simulated_smart_lock"
    command_id: str
    unlocked_at: str


class VehicleUnlockResponse(BaseModel):
    vehicle_id: str
    booking_id: str
    customer_id: str
    lock_status: LockStatusType
    unlock_result: UnlockResultType
    command_id: str
    adapter_mode: str = "simulated_smart_lock"
    retry_count: int = 0
    message: str
    notice: str
    persisted_to_supabase: bool = True
    timestamp: str
    unlock_history: list[VehicleUnlockEventOut] = Field(default_factory=list)


class VehicleLockStatusResponse(BaseModel):
    vehicle_id: str
    vehicle: dict | None = None
    booking: dict | None = None
    lock_status: LockStatusType
    can_unlock: bool = False
    denial_reason: str | None = None
    adapter_mode: str = "simulated_smart_lock"
    unlock_history: list[VehicleUnlockEventOut] = Field(default_factory=list)
