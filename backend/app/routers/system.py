"""System, health, and integration status routes."""

import logging

from fastapi import APIRouter, HTTPException

from app.core.config import get_settings
from app.core.observability import metrics_collector
from app.db.supabase import get_supabase_client
from app.services.cache_service import cache_service
from app.services.event_service import event_service
from app.services.mongo_service import mongo_service
from app.schemas.common import (
    HealthResponse,
    HomeResponse,
    IntegrationsHealthResponse,
    SupabaseHealthResponse,
)

logger = logging.getLogger("fleetpass.system")
router = APIRouter(tags=["System"])


@router.get("/", response_model=HomeResponse)
def read_home() -> HomeResponse:
    """Return basic API information."""
    settings = get_settings()
    return HomeResponse(
        message="Self-Service Car Pickup & Return Inspection API",
        status="running",
        docs="/docs",
        version=settings.app_version,
    )


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Check FastAPI backend status."""
    settings = get_settings()
    return HealthResponse(
        status="healthy",
        service="backend-api",
        environment=settings.app_env,
    )


@router.get("/health/supabase", response_model=SupabaseHealthResponse)
def supabase_health_check() -> SupabaseHealthResponse:
    """Check connection to Supabase database."""
    try:
        supabase = get_supabase_client()
        supabase.table("vehicles").select("id").limit(1).execute()
        return SupabaseHealthResponse(
            status="connected",
            database="Supabase",
            message="Supabase connection successful",
        )
    except Exception as exc:
        logger.warning("Supabase health check failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Supabase connection failed. Check backend configuration.",
        ) from exc


@router.get("/health/integrations", response_model=IntegrationsHealthResponse)
def integrations_health_check() -> IntegrationsHealthResponse:
    """Report active configuration mode for external services without exposing secrets."""
    settings = get_settings()
    rabbit_status = event_service.ping()
    return IntegrationsHealthResponse(
        supabase_configured=settings.is_supabase_configured,
        storage_bucket=settings.supabase_storage_bucket,
        redis_mode=cache_service.backend_mode,
        mongodb_mode="mongodb" if settings.is_mongodb_configured else "unconfigured",
        messaging_mode="rabbitmq" if settings.is_rabbitmq_configured else "local-event-log",
        rabbitmq=rabbit_status,
    )


@router.get("/metrics")
def get_metrics() -> dict:
    """Return non-sensitive API latency, request counts, alerts, and integration telemetry."""
    settings = get_settings()
    api_snapshot = metrics_collector.snapshot()
    mongo_status = mongo_service.ping()
    cache_status = cache_service.ping()
    rabbit_status = event_service.ping()
    alerts: list[dict[str, str]] = []
    if api_snapshot.get("total_errors", 0) > 0:
        alerts.append(
            {
                "severity": "warning",
                "source": "api",
                "message": f"{api_snapshot['total_errors']} API error response(s) recorded since startup.",
            }
        )
    domain_failures = api_snapshot.get("domain_failures") or {}
    for domain_key, count in domain_failures.items():
        if count > 0:
            alerts.append(
                {
                    "severity": "high" if domain_key in {"photo_upload", "vehicle_unlock", "inspection_ai"} else "warning",
                    "source": domain_key,
                    "message": f"{count} failure event(s) in {domain_key}.",
                }
            )
    if mongo_status.get("status") in {"unreachable", "auth_failed"}:
        alerts.append(
            {
                "severity": "high",
                "source": "mongodb",
                "message": (
                    "MongoDB authentication failed — check Atlas credentials."
                    if mongo_status.get("status") == "auth_failed"
                    else "MongoDB inspection archive is unreachable."
                ),
            }
        )

    if cache_status.get("status") == "unreachable":
        alerts.append(
            {
                "severity": "high",
                "source": "redis",
                "message": "Redis cache endpoint is unreachable; local fallback active.",
            }
        )

    if rabbit_status.get("status") == "unreachable":
        alerts.append(
            {
                "severity": "high",
                "source": "rabbitmq",
                "message": "RabbitMQ event broker is unreachable; local event fallback active.",
            }
        )

    return {
        "api": api_snapshot,
        "cache": cache_status,
        "mongodb": mongo_status,
        "postgresql": {"provider": "Supabase PostgreSQL", "configured": settings.is_supabase_configured},
        "messaging": rabbit_status,
        "events_buffered": len(event_service.recent_events(limit=100)),
        "alerts": alerts,
    }
