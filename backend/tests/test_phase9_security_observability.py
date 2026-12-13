"""Phase 9 tests: security headers, no-secret-leakage, observability metrics, and ownership."""

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def test_security_headers_and_metrics():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "X-Request-ID" in res.headers
    assert "X-Process-Time-Ms" in res.headers

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    data = metrics.json()
    assert data["api"]["total_requests"] >= 1
    assert "cache" in data


def test_no_secrets_exposed_in_public_system_endpoints():
    settings = get_settings()
    for path in ("/", "/health", "/health/integrations", "/metrics"):
        res = client.get(path)
        body_str = json.dumps(res.json())
        if settings.supabase_key:
            assert settings.supabase_key not in body_str
        if settings.supabase_url:
            assert settings.supabase_url not in body_str
        if settings.rabbitmq_url:
            assert settings.rabbitmq_url not in body_str
        if settings.redis_url:
            assert settings.redis_url not in body_str
        if settings.mongodb_uri:
            assert settings.mongodb_uri not in body_str


def test_frontend_supplied_user_id_is_ignored(monkeypatch):
    inserted_records = []

    class _Table:
        def __init__(self, name):
            self._name = name
            self._mode = "select"
            self._payload = None

        def select(self, *_a):
            self._mode = "select"
            return self

        def insert(self, payload):
            self._mode = "insert"
            self._payload = payload
            return self

        def eq(self, *_a):
            return self

        def in_(self, *_a):
            return self

        def limit(self, *_a):
            return self

        def execute(self):
            if self._name == "profiles":
                return SimpleNamespace(
                    data=[{"id": "verified-jwt-user", "role": "customer"}]
                )
            if self._name == "vehicles":
                return SimpleNamespace(
                    data=[
                        {
                            "id": "veh-1",
                            "daily_rate": 89,
                            "hub": "Terminal A",
                            "status": "Available",
                        }
                    ]
                )
            if self._name == "bookings" and self._mode == "select":
                return SimpleNamespace(data=[])
            if self._name == "bookings" and self._mode == "insert":
                row = {"id": "bk-1", **self._payload}
                inserted_records.append(row)
                return SimpleNamespace(data=[row])
            return SimpleNamespace(data=[])

    fake = SimpleNamespace(
        auth=SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id="verified-jwt-user",
                    email="real@example.com",
                    user_metadata={"full_name": "Real User", "role": "customer"},
                )
            )
        ),
        postgrest=SimpleNamespace(auth=lambda _t: None),
        storage=SimpleNamespace(_headers={}),
        table=lambda name: _Table(name),
    )

    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )

    res = client.post(
        "/api/v1/bookings",
        headers={"Authorization": "Bearer real-jwt"},
        json={
            "vehicle_id": "veh-1",
            "user_id": "attacker-spoofed-id",
            "pickup_date": "2026-12-20",
            "return_date": "2026-12-22",
        },
    )
    assert res.status_code == 201
    assert res.json()["user_id"] == "verified-jwt-user"
    assert inserted_records[0]["user_id"] == "verified-jwt-user"
