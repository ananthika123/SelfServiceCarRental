"""Schemas for Driving Licence submission and verification."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

LicenceStatus = Literal["pending", "verified_simulated", "verified", "rejected"]


class LicenceSubmitRequest(BaseModel):
    licence_number: str = Field(..., min_length=4, max_length=32)
    issuing_country: str = Field(default="US", min_length=2, max_length=40)
    expiry_date: date
    front_photo_path: str | None = Field(default=None, max_length=300)
    back_photo_path: str | None = Field(default=None, max_length=300)
    simulate_instant_verify: bool = True


class LicenceReviewRequest(BaseModel):
    verification_status: Literal["verified", "rejected", "pending"]
    notes: str | None = Field(default=None, max_length=400)


class LicenceResponse(BaseModel):
    user_id: str
    masked_number: str
    issuing_country: str
    expiry_date: str
    front_photo_path: str | None = None
    back_photo_path: str | None = None
    verification_status: str
    verification_mode: str = "simulated"
    notice: str = "Simulated hackathon verification provider — not live DMV/government integration."
    notes: str | None = None
    verified_at: str | None = None
    persisted_to: str = "supabase"
