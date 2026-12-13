"""Vehicle catalog and admin fleet management endpoints."""

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedContext, require_admin
from app.schemas.vehicles import (
    CategoryPricingConfigResponse,
    CategoryPricingRule,
    VehicleCreate,
    VehicleListResponse,
    VehicleResponse,
    VehicleUpdate,
)
from app.services.vehicle_service import (
    apply_category_pricing_update,
    create_vehicle,
    delete_vehicle,
    get_pricing_config_payload,
    get_vehicle_by_id,
    list_vehicles,
    sync_legacy_vehicles_to_inr,
    update_vehicle,
)

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])


@router.get("/pricing-config", response_model=CategoryPricingConfigResponse)
def get_vehicle_pricing_config() -> CategoryPricingConfigResponse:
    """Return configurable Indian Rupee (INR) daily rate and deposit rules by category."""
    return CategoryPricingConfigResponse(**get_pricing_config_payload())


@router.patch("/pricing-config")
def admin_update_pricing_config(
    payload: CategoryPricingRule,
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict:
    """Admin-only: update category INR rate/deposit and optionally sync matching fleet vehicles."""
    return apply_category_pricing_update(
        ctx,
        category=payload.category,
        daily_rate=payload.daily_rate,
        deposit_amount=payload.deposit_amount,
        apply_to_fleet=payload.apply_to_fleet,
    )


@router.post("/sync-inr-pricing")
def admin_sync_inr_pricing(
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict:
    """Admin-only: convert any legacy low-number (<500) database vehicle rates to realistic INR."""
    return sync_legacy_vehicles_to_inr(ctx)


@router.get("", response_model=VehicleListResponse)
def get_all_vehicles(
    category: str | None = Query(default=None),
    fuel_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    refresh: bool = Query(default=False),
) -> VehicleListResponse:
    """List fleet vehicles from Supabase with optional filters and caching."""
    return list_vehicles(
        available_only=False,
        category=category,
        fuel_type=fuel_type,
        status_filter=status_filter,
        search=search,
        refresh=refresh,
    )


@router.get("/available", response_model=VehicleListResponse)
def get_available_vehicles(
    category: str | None = Query(default=None),
    fuel_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    refresh: bool = Query(default=False),
) -> VehicleListResponse:
    """List only currently available fleet vehicles."""
    return list_vehicles(
        available_only=True,
        category=category,
        fuel_type=fuel_type,
        search=search,
        refresh=refresh,
    )


@router.get("/{vehicle_id}", response_model=VehicleResponse)
def get_vehicle(vehicle_id: str) -> VehicleResponse:
    """Get details for a single vehicle."""
    return get_vehicle_by_id(vehicle_id)


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
def admin_create_vehicle(
    payload: VehicleCreate,
    ctx: AuthenticatedContext = Depends(require_admin),
) -> VehicleResponse:
    """Admin-only: add a vehicle to the fleet."""
    return create_vehicle(ctx, payload)


@router.patch("/{vehicle_id}", response_model=VehicleResponse)
def admin_update_vehicle(
    vehicle_id: str,
    payload: VehicleUpdate,
    ctx: AuthenticatedContext = Depends(require_admin),
) -> VehicleResponse:
    """Admin-only: update vehicle details or status."""
    return update_vehicle(ctx, vehicle_id, payload)


@router.delete("/{vehicle_id}")
def admin_delete_vehicle(
    vehicle_id: str,
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict[str, str]:
    """Admin-only: remove a vehicle from the fleet."""
    return delete_vehicle(ctx, vehicle_id)
