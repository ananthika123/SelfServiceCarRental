"""FastAPI entry point and application factory."""

from contextlib import asynccontextmanager
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.observability import auth_rate_limiter, metrics_collector
from app.services.event_service import event_service
from app.graphql.schema import graphql_router
from app.routers.ai_inspection import router as ai_inspection_router
from app.routers.auth import router as auth_router
from app.routers.bff import router as bff_router
from app.routers.bookings import router as bookings_router
from app.routers.digital_key import router as digital_key_router, vehicle_unlock_router
from app.routers.inspections import router as inspections_router
from app.routers.integrations import router as integrations_router
from app.routers.licence import router as licence_router
from app.routers.notifications import router as notifications_router
from app.routers.parking import router as parking_router
from app.routers.payments import router as payments_router
from app.routers.receipts import router as receipts_router
from app.routers.system import router as system_router
from app.routers.vehicles import router as vehicles_router

settings = get_settings()
logger = configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize and gracefully tear down persistent async integrations."""
    await event_service.start()
    try:
        yield
    finally:
        await event_service.stop()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="REST & BFF API for the Self-Service Car Pickup & Return Inspection App.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Ensure unexpected errors return JSON inside CORSMiddleware instead of opaque 500s."""
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Check backend logs."},
    )


@app.middleware("http")
async def security_and_observability_middleware(request: Request, call_next):
    """Apply auth rate-limiting, security headers, correlation ID, and latency metrics."""
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    start = time.perf_counter()

    if request.url.path in {"/api/v1/auth/login", "/api/v1/auth/register"}:
        client_ip = request.client.host if request.client else "unknown"
        allowed, retry_after = auth_rate_limiter.allow(
            f"{client_ip}:{request.url.path}"
        )
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many authentication attempts. Please wait."},
                headers={
                    "Retry-After": str(retry_after),
                    "X-Request-ID": request_id,
                },
            )

    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    metrics_collector.record(response.status_code, elapsed_ms)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/v1/auth") or request.url.path.startswith(
        "/api/v1/bookings"
    ):
        response.headers["Cache-Control"] = "no-store"

    logger.info(
        "%s %s -> %s (%.2fms) req=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        request_id,
    )
    return response


app.include_router(system_router)
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(vehicles_router, prefix=settings.api_v1_prefix)
app.include_router(bookings_router, prefix=settings.api_v1_prefix)
app.include_router(inspections_router, prefix=settings.api_v1_prefix)
app.include_router(receipts_router, prefix=settings.api_v1_prefix)
app.include_router(payments_router, prefix=settings.api_v1_prefix)
app.include_router(bff_router, prefix=settings.api_v1_prefix)
app.include_router(integrations_router, prefix=settings.api_v1_prefix)
app.include_router(licence_router, prefix=settings.api_v1_prefix)
app.include_router(parking_router, prefix=settings.api_v1_prefix)
app.include_router(digital_key_router, prefix=settings.api_v1_prefix)
app.include_router(vehicle_unlock_router)
app.include_router(ai_inspection_router, prefix=settings.api_v1_prefix)
app.include_router(notifications_router, prefix=settings.api_v1_prefix)
app.include_router(graphql_router, prefix="/graphql", tags=["GraphQL"])
