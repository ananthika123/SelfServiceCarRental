"""Shared system and health-check Pydantic schemas."""

from typing import Any

from pydantic import BaseModel, Field


class HomeResponse(BaseModel):
    message: str
    status: str
    docs: str
    version: str


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str


class SupabaseHealthResponse(BaseModel):
    status: str
    database: str
    message: str


class IntegrationsHealthResponse(BaseModel):
    supabase_configured: bool
    storage_bucket: str
    redis_mode: str
    mongodb_mode: str
    messaging_mode: str
    rabbitmq: dict[str, Any] = Field(default_factory=dict)
