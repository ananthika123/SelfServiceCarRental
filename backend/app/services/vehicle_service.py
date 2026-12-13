"""Vehicle catalog and fleet management service backed by Supabase PostgreSQL + Cache."""

import logging

from fastapi import HTTPException, status

from app.core.pricing import (
    get_category_pricing_rules,
    resolve_recommended_inr_rate,
    resolve_security_deposit_inr,
    update_category_pricing_rule,
)
from app.core.security import AuthenticatedContext
from app.db.supabase import get_supabase_client
from app.schemas.vehicles import (
    VehicleCreate,
    VehicleListResponse,
    VehicleResponse,
    VehicleUpdate,
)
from app.services.cache_service import cache_service

logger = logging.getLogger("fleetpass.vehicles")

VEHICLE_CACHE_PREFIX = "vehicles:"


def _normalize_vehicle(row: dict) -> VehicleResponse:
    brand = (row.get("brand") or "").strip()
    model = (row.get("model") or "").strip()
    derived_name = " ".join(part for part in (brand, model) if part).strip()
    name = (row.get("name") or derived_name or "Unnamed Vehicle").strip()

    raw_rate = row.get("daily_rate")
    if raw_rate is None:
        raw_rate = row.get("price_per_day")

    raw_plate = row.get("plate") or row.get("registration_number") or ""

    raw_status = row.get("status")
    if not raw_status:
        is_avail = row.get("is_available")
        raw_status = "Available" if is_avail is not False else "Maintenance"

    category = row.get("category") or "Sedan"
    deposit_amount = resolve_security_deposit_inr(category, row.get("deposit_amount"))

    return VehicleResponse(
        id=str(row.get("id")),
        name=name,
        brand=brand or None,
        model=model or None,
        year=int(row.get("year") or 2025),
        category=category,
        transmission=row.get("transmission") or "Automatic",
        fuel_type=row.get("fuel_type") or "Petrol",
        seats=int(row.get("seats") or 5),
        daily_rate=float(raw_rate or 0),
        deposit_amount=deposit_amount,
        hub=row.get("hub") or "Terminal A · Main Hub",
        plate=str(raw_plate),
        odometer_km=int(row.get("odometer_km") or 0),
        fuel_level=int(row.get("fuel_level") if row.get("fuel_level") is not None else 100),
        status=str(raw_status),
        image_url=row.get("image_url"),
        powertrain=row.get("powertrain"),
        efficiency=row.get("efficiency"),
        features=row.get("features") if isinstance(row.get("features"), list) else [],
        description=row.get("description"),
    )


def list_vehicles(
    *,
    available_only: bool = False,
    category: str | None = None,
    fuel_type: str | None = None,
    status_filter: str | None = None,
    search: str | None = None,
    refresh: bool = False,
) -> VehicleListResponse:
    """Fetch vehicles from Supabase with caching and optional query filters."""
    if refresh:
        cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    cache_key = (
        f"{VEHICLE_CACHE_PREFIX}list:{available_only}:{category or ''}:{fuel_type or ''}"
        f":{status_filter or ''}:{(search or '').strip().lower()}"
    )
    cached_data = cache_service.get_json(cache_key)
    if cached_data is not None:
        items = [VehicleResponse(**item) for item in cached_data]
        return VehicleListResponse(
            items=items,
            total=len(items),
            cached=True,
            cache_mode=cache_service.backend_mode,
        )

    client = get_supabase_client()
    try:
        res = client.table("vehicles").select("*").order("created_at", desc=False).execute()
        rows = res.data or []
    except Exception as exc:
        logger.error("Failed to fetch vehicles from Supabase: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to load vehicles from database.",
        ) from exc

    items = [_normalize_vehicle(row) for row in rows]
    if available_only:
        items = [v for v in items if v.status == "Available"]
    elif status_filter:
        items = [v for v in items if v.status.lower() == status_filter.strip().lower()]

    if category:
        items = [v for v in items if v.category.lower() == category.strip().lower()]
    if fuel_type:
        items = [v for v in items if v.fuel_type.lower() == fuel_type.strip().lower()]

    if search and search.strip():
        q = search.strip().lower()
        items = [
            v
            for v in items
            if q in v.name.lower()
            or q in v.hub.lower()
            or q in v.plate.lower()
            or q in v.category.lower()
        ]

    cache_service.set_json(
        cache_key, [item.model_dump() for item in items], ttl_seconds=60
    )
    return VehicleListResponse(
        items=items,
        total=len(items),
        cached=False,
        cache_mode=cache_service.backend_mode,
    )


def get_vehicle_by_id(vehicle_id: str) -> VehicleResponse:
    """Fetch a single vehicle by ID with short-TTL caching."""
    cache_key = f"{VEHICLE_CACHE_PREFIX}detail:{vehicle_id}"
    cached = cache_service.get_json(cache_key)
    if cached is not None:
        return VehicleResponse(**cached)

    client = get_supabase_client()
    try:
        res = (
            client.table("vehicles")
            .select("*")
            .eq("id", vehicle_id)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid vehicle lookup: {exc}",
        ) from exc

    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )

    vehicle = _normalize_vehicle(res.data[0])
    cache_service.set_json(cache_key, vehicle.model_dump(), ttl_seconds=60)
    return vehicle


def _strip_optional_columns(payload_dict: dict) -> dict:
    return {k: v for k, v in payload_dict.items() if k not in {"brand", "model", "deposit_amount"}}


def create_vehicle(ctx: AuthenticatedContext, payload: VehicleCreate) -> VehicleResponse:
    """Admin-only vehicle creation in Supabase with cache invalidation."""
    data = payload.model_dump(exclude_none=True)
    try:
        res = ctx.supabase.table("vehicles").insert(data).execute()
    except Exception as exc:
        msg = str(exc).lower()
        if "pgrst204" in msg or "42703" in msg or "column" in msg:
            try:
                res = ctx.supabase.table("vehicles").insert(_strip_optional_columns(data)).execute()
            except Exception as inner_exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Could not create vehicle: {inner_exc}",
                ) from inner_exc
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Could not create vehicle: {exc}",
            ) from exc

    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vehicle creation rejected by database policy.",
        )

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    return _normalize_vehicle(res.data[0])


def update_vehicle(
    ctx: AuthenticatedContext, vehicle_id: str, payload: VehicleUpdate
) -> VehicleResponse:
    """Admin-only vehicle update with cache invalidation."""
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        return get_vehicle_by_id(vehicle_id)

    try:
        res = (
            ctx.supabase.table("vehicles")
            .update(updates)
            .eq("id", vehicle_id)
            .execute()
        )
    except Exception as exc:
        msg = str(exc).lower()
        if "pgrst204" in msg or "42703" in msg or "column" in msg:
            stripped = _strip_optional_columns(updates)
            if not stripped:
                return get_vehicle_by_id(vehicle_id)
            try:
                res = (
                    ctx.supabase.table("vehicles")
                    .update(stripped)
                    .eq("id", vehicle_id)
                    .execute()
                )
            except Exception as inner_exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Could not update vehicle: {inner_exc}",
                ) from inner_exc
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Could not update vehicle: {exc}",
            ) from exc

    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found or update denied by RLS policy.",
        )

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    return _normalize_vehicle(res.data[0])


def delete_vehicle(ctx: AuthenticatedContext, vehicle_id: str) -> dict[str, str]:
    """Admin-only vehicle deletion with active-booking guard & cache invalidation."""
    try:
        active_check = (
            ctx.supabase.table("bookings")
            .select("id,status")
            .eq("vehicle_id", vehicle_id)
            .execute()
        )
        blocking = [
            row
            for row in (active_check.data or [])
            if str(row.get("status") or "").strip().lower()
            not in {"", "cancelled", "completed"}
        ]
        if blocking:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Cannot delete vehicle while active or upcoming reservations exist. "
                    "Deactivate it or change status to Maintenance instead."
                ),
            )
    except HTTPException:
        raise
    except Exception:
        pass

    try:
        res = (
            ctx.supabase.table("vehicles")
            .delete()
            .eq("id", vehicle_id)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not delete vehicle: {exc}",
        ) from exc

    if not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found or deletion denied by RLS policy.",
        )

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    return {"message": "Vehicle deleted successfully.", "id": vehicle_id}


def get_pricing_config_payload() -> dict:
    """Return configured category daily INR rates and deposit tiers."""
    return {
        "currency": "INR",
        "gst_rate": 0.18,
        "rules": get_category_pricing_rules(),
    }


def apply_category_pricing_update(
    ctx: AuthenticatedContext,
    *,
    category: str,
    daily_rate: float,
    deposit_amount: float | None = None,
    apply_to_fleet: bool = True,
) -> dict:
    """Admin-only: update category INR tariff & optionally apply to matching DB vehicles."""
    updated_rule = update_category_pricing_rule(
        category, daily_rate, deposit_amount=deposit_amount
    )
    updated_vehicles = 0
    if apply_to_fleet:
        res = ctx.supabase.table("vehicles").select("id,category").execute()
        for row in res.data or []:
            if str(row.get("category") or "").strip().lower() == category.strip().lower():
                update_payload = {
                    "daily_rate": float(updated_rule["daily_rate"]),
                    "price_per_day": float(updated_rule["daily_rate"]),
                    "deposit_amount": float(updated_rule["deposit_amount"]),
                }
                try:
                    ctx.supabase.table("vehicles").update(update_payload).eq(
                        "id", row["id"]
                    ).execute()
                    updated_vehicles += 1
                except Exception as exc:
                    msg = str(exc).lower()
                    if "pgrst204" in msg or "42703" in msg or "column" in msg:
                        ctx.supabase.table("vehicles").update(
                            {"daily_rate": float(updated_rule["daily_rate"])}
                        ).eq("id", row["id"]).execute()
                        updated_vehicles += 1
                    else:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Failed updating category vehicle pricing: {exc}",
                        ) from exc
        cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)

    return {
        "rule": updated_rule,
        "updated_vehicles": updated_vehicles,
    }


def sync_legacy_vehicles_to_inr(ctx: AuthenticatedContext) -> dict:
    """Admin-only: upgrade any legacy low-number (<500) vehicle rates in Supabase to realistic INR."""
    res = ctx.supabase.table("vehicles").select("*").execute()
    rows = res.data or []
    updated_ids: list[str] = []
    for row in rows:
        raw_rate = float(row.get("daily_rate") or row.get("price_per_day") or 0)
        if raw_rate >= 500:
            continue
        target_rate = resolve_recommended_inr_rate(row.get("name"), row.get("category"))
        raw_dep = float(row.get("deposit_amount") or 0)
        target_deposit = resolve_security_deposit_inr(
            row.get("category"), raw_dep if raw_dep >= 1000 else None
        )
        payload = {
            "daily_rate": target_rate,
            "price_per_day": target_rate,
            "deposit_amount": target_deposit,
        }
        try:
            ctx.supabase.table("vehicles").update(payload).eq("id", row["id"]).execute()
            updated_ids.append(str(row["id"]))
        except Exception as exc:
            msg = str(exc).lower()
            if "pgrst204" in msg or "42703" in msg or "column" in msg:
                ctx.supabase.table("vehicles").update({"daily_rate": target_rate}).eq(
                    "id", row["id"]
                ).execute()
                updated_ids.append(str(row["id"]))
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unable to sync INR vehicle rate for {row.get('name')}: {exc}",
                ) from exc

    cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    return {
        "updated_count": len(updated_ids),
        "updated_vehicle_ids": updated_ids,
        "message": (
            f"Updated {len(updated_ids)} legacy vehicle(s) to realistic INR rates."
            if updated_ids
            else "All vehicles already use realistic INR daily rates."
        ),
    }
