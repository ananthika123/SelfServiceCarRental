"""Observability, CDC webhook, event stream, and legacy integration endpoints."""

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.security import AuthenticatedContext, require_admin
from app.services.cache_service import cache_service
from app.services.event_service import event_service
from app.services.mongo_service import mongo_service
from app.services.vehicle_service import VEHICLE_CACHE_PREFIX, list_vehicles

router = APIRouter(prefix="/integrations", tags=["Integrations & CDC"])


class SupabaseCdcWebhookPayload(BaseModel):
    type: str
    table: str
    record: dict[str, Any] | None = None
    old_record: dict[str, Any] | None = None


@router.get("/events")
def get_recent_events(
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict[str, Any]:
    """Admin-only: inspect recent domain & CDC events plus MongoDB/Redis status."""
    return {
        "requested_by": ctx.user.id,
        "cache_mode": cache_service.backend_mode,
        "mongodb": mongo_service.ping(),
        "rabbitmq": event_service.ping(),
        "events": event_service.recent_events(),
    }


@router.post("/cdc/supabase")
def handle_supabase_cdc_event(
    payload: SupabaseCdcWebhookPayload,
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict[str, Any]:
    """Receive CDC change notifications from Supabase webhooks and invalidate caches."""
    if payload.table == "vehicles":
        cache_service.delete_prefix(VEHICLE_CACHE_PREFIX)
    event = event_service.publish(
        f"cdc.{payload.table}.{payload.type.lower()}",
        {
            "table": payload.table,
            "change_type": payload.type,
            "triggered_by": ctx.user.id,
        },
    )
    return {"processed": True, "event": event}


@router.get("/legacy/fleet-export")
def export_legacy_fleet_feed(
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict[str, Any]:
    """Legacy system adapter: export current fleet catalog in flat ERP-compatible format."""
    fleet = list_vehicles(available_only=False)
    legacy_rows = [
        {
            "UNIT_CODE": v.plate,
            "MODEL_DESC": v.name,
            "CLASS": v.category,
            "LOCATION_HUB": v.hub,
            "ODOMETER_KM": v.odometer_km,
            "FUEL_PCT": v.fuel_level,
            "STATUS_FLAG": v.status.upper(),
            "DAILY_TARIFF_INR": v.daily_rate,
        }
        for v in fleet.items
    ]
    return {
        "schema": "LEGACY_ERP_FLEET_V1",
        "exported_by": ctx.user.id,
        "record_count": len(legacy_rows),
        "records": legacy_rows,
    }
