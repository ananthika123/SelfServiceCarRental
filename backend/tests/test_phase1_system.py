"""Phase 1 tests: configuration, observability headers, and system health endpoints."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def test_settings_loaded_safely():
    settings = get_settings()
    assert settings.app_name
    assert settings.supabase_storage_bucket == "inspection-photos"
    assert settings.is_supabase_configured is True


def test_home_route():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "running"
    assert data["docs"] == "/docs"
    assert "X-Request-ID" in response.headers
    assert "X-Process-Time-Ms" in response.headers


def test_health_route():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "backend-api"


def test_supabase_health_route():
    response = client.get("/health/supabase")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "connected"
    assert data["database"] == "Supabase"


def test_integrations_health_route():
    response = client.get("/health/integrations")
    assert response.status_code == 200
    data = response.json()
    assert data["supabase_configured"] is True
    assert data["storage_bucket"] == "inspection-photos"
    assert "redis_mode" in data


def test_authenticated_supabase_client_forwards_jwt_to_postgrest_and_storage():
    from app.db.supabase import get_authenticated_supabase_client

    scoped = get_authenticated_supabase_client("user.jwt.token")
    req = scoped.table("bookings").select("*").request
    assert req.headers.get("authorization") == "Bearer user.jwt.token"
    assert scoped.storage.session.headers.get("authorization") == "Bearer user.jwt.token"
