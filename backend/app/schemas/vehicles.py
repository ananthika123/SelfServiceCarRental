"""Vehicle request and response schemas."""

from typing import Literal

from pydantic import BaseModel, Field

VehicleStatus = Literal["Available", "Booked", "Active", "Maintenance", "Unavailable"]


class VehicleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    brand: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=80)
    year: int = Field(default=2025, ge=2000, le=2035)
    category: str = Field(..., min_length=2, max_length=60)
    transmission: str = Field(default="Automatic", max_length=40)
    fuel_type: str = Field(default="Petrol", max_length=40)
    seats: int = Field(default=5, ge=1, le=15)
    daily_rate: float = Field(..., gt=0)
    deposit_amount: float | None = Field(default=None, ge=0)
    hub: str = Field(..., min_length=2, max_length=120)
    plate: str = Field(..., min_length=2, max_length=30)
    odometer_km: int = Field(default=0, ge=0)
    fuel_level: int = Field(default=100, ge=0, le=100)
    status: VehicleStatus = "Available"
    image_url: str | None = None
    powertrain: str | None = None
    efficiency: str | None = None
    features: list[str] = Field(default_factory=list)
    description: str | None = None


class VehicleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    brand: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=80)
    year: int | None = Field(default=None, ge=2000, le=2035)
    category: str | None = Field(default=None, min_length=2, max_length=60)
    transmission: str | None = Field(default=None, max_length=40)
    fuel_type: str | None = Field(default=None, max_length=40)
    seats: int | None = Field(default=None, ge=1, le=15)
    daily_rate: float | None = Field(default=None, gt=0)
    deposit_amount: float | None = Field(default=None, ge=0)
    hub: str | None = Field(default=None, min_length=2, max_length=120)
    odometer_km: int | None = Field(default=None, ge=0)
    fuel_level: int | None = Field(default=None, ge=0, le=100)
    status: VehicleStatus | None = None
    image_url: str | None = None
    powertrain: str | None = None
    efficiency: str | None = None
    features: list[str] | None = None
    description: str | None = None


class VehicleResponse(BaseModel):
    id: str
    name: str
    brand: str | None = None
    model: str | None = None
    year: int = 2025
    category: str
    transmission: str = "Automatic"
    fuel_type: str = "Petrol"
    seats: int = 5
    daily_rate: float
    deposit_amount: float = 5000.0
    hub: str
    plate: str
    odometer_km: int = 0
    fuel_level: int = 100
    status: str = "Available"
    image_url: str | None = None
    powertrain: str | None = None
    efficiency: str | None = None
    features: list[str] = Field(default_factory=list)
    description: str | None = None


class VehicleListResponse(BaseModel):
    items: list[VehicleResponse]
    total: int
    cached: bool = False
    cache_mode: str


class CategoryPricingRule(BaseModel):
    category: str = Field(..., min_length=2, max_length=60)
    daily_rate: float = Field(..., gt=0)
    deposit_amount: float | None = Field(default=None, ge=0)
    apply_to_fleet: bool = True


class CategoryPricingConfigResponse(BaseModel):
    currency: str = "INR"
    gst_rate: float = 0.18
    rules: list[CategoryPricingRule]

