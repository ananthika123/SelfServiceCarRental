"""Strawberry GraphQL schema coexisting cleanly alongside REST endpoints."""

import strawberry
from strawberry.fastapi import GraphQLRouter

from app.core.config import get_settings
from app.services.cache_service import cache_service
from app.services.vehicle_service import get_vehicle_by_id, list_vehicles


@strawberry.type
class HealthGql:
    status: str
    service: str
    environment: str


@strawberry.type
class IntegrationsGql:
    supabase_configured: bool
    storage_bucket: str
    redis_mode: str
    mongodb_mode: str
    messaging_mode: str


@strawberry.type
class VehicleGql:
    id: str
    name: str
    year: int
    category: str
    transmission: str
    fuel_type: str
    seats: int
    daily_rate: float
    hub: str
    plate: str
    odometer_km: int
    fuel_level: int
    status: str
    image_url: str | None = None


def _to_vehicle_gql(v) -> VehicleGql:
    return VehicleGql(
        id=v.id,
        name=v.name,
        year=v.year,
        category=v.category,
        transmission=v.transmission,
        fuel_type=v.fuel_type,
        seats=v.seats,
        daily_rate=v.daily_rate,
        hub=v.hub,
        plate=v.plate,
        odometer_km=v.odometer_km,
        fuel_level=v.fuel_level,
        status=v.status,
        image_url=v.image_url,
    )


@strawberry.type
class Query:
    @strawberry.field
    def health(self) -> HealthGql:
        settings = get_settings()
        return HealthGql(
            status="healthy",
            service="backend-api",
            environment=settings.app_env,
        )

    @strawberry.field
    def integrations_status(self) -> IntegrationsGql:
        settings = get_settings()
        return IntegrationsGql(
            supabase_configured=settings.is_supabase_configured,
            storage_bucket=settings.supabase_storage_bucket,
            redis_mode=cache_service.backend_mode,
            mongodb_mode="mongodb" if settings.is_mongodb_configured else "unconfigured",
            messaging_mode="rabbitmq" if settings.is_rabbitmq_configured else "local-event-log",
        )

    @strawberry.field
    def vehicles(
        self,
        available_only: bool = False,
        category: str | None = None,
        search: str | None = None,
    ) -> list[VehicleGql]:
        res = list_vehicles(
            available_only=available_only,
            category=category,
            search=search,
        )
        return [_to_vehicle_gql(item) for item in res.items]

    @strawberry.field
    def vehicle(self, id: str) -> VehicleGql | None:
        try:
            return _to_vehicle_gql(get_vehicle_by_id(id))
        except Exception:
            return None


schema = strawberry.Schema(query=Query)
graphql_router = GraphQLRouter(schema)
