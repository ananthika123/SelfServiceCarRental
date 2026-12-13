"""Phase 3 tests: vehicle catalog endpoints, caching, invalidation, and admin RBAC."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app
from app.services import vehicle_service
from app.services.cache_service import cache_service

client = TestClient(app)


class _VehicleQuery:
    def __init__(self, store, mode="select", payload=None):
        self._store = store
        self._mode = mode
        self._payload = payload
        self._filters = {}

    def select(self, *_args):
        self._mode = "select"
        return self

    def insert(self, payload):
        self._mode = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._mode = "update"
        self._payload = payload
        return self

    def delete(self):
        self._mode = "delete"
        return self

    def eq(self, col, val):
        self._filters[col] = val
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        if self._mode == "select":
            rows = [
                row
                for row in self._store
                if all(row.get(k) == v for k, v in self._filters.items())
            ]
            return SimpleNamespace(data=rows)
        if self._mode == "insert":
            new_row = {"id": "veh-new-1", **self._payload}
            self._store.append(new_row)
            return SimpleNamespace(data=[new_row])
        if self._mode == "update":
            updated = []
            for row in self._store:
                if all(row.get(k) == v for k, v in self._filters.items()):
                    row.update(self._payload)
                    updated.append(row)
            return SimpleNamespace(data=updated)
        if self._mode == "delete":
            kept = []
            removed = []
            for row in self._store:
                if all(row.get(k) == v for k, v in self._filters.items()):
                    removed.append(row)
                else:
                    kept.append(row)
            self._store[:] = kept
            return SimpleNamespace(data=removed)
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, role="customer"):
        self.vehicles = [
            {
                "id": "veh-101",
                "name": "BMW 330i xDrive",
                "year": 2025,
                "category": "Executive Sedan",
                "transmission": "Automatic",
                "fuel_type": "Petrol",
                "seats": 5,
                "daily_rate": 89.0,
                "hub": "Terminal A",
                "plate": "NAV-4082",
                "odometer_km": 18420,
                "fuel_level": 92,
                "status": "Available",
            },
            {
                "id": "veh-102",
                "name": "Lexus NX 350h",
                "year": 2025,
                "category": "Midsize SUV",
                "transmission": "Automatic",
                "fuel_type": "Hybrid",
                "seats": 5,
                "daily_rate": 106.0,
                "hub": "Terminal A",
                "plate": "LEX-5519",
                "odometer_km": 15210,
                "fuel_level": 78,
                "status": "Maintenance",
            },
        ]
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id="user-1",
                    email="user@example.com",
                    user_metadata={"role": role, "full_name": "Test User"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})
        self._role = role

    def table(self, name):
        if name == "profiles":
            return _VehicleQuery(
                [{"id": "user-1", "email": "user@example.com", "role": self._role}]
            )
        return _VehicleQuery(self.vehicles)


def test_live_supabase_vehicles_endpoint():
    cache_service.delete_prefix("vehicles:")
    res = client.get("/api/v1/vehicles")
    assert res.status_code == 200
    body = res.json()
    assert isinstance(body["items"], list)
    assert body["total"] == len(body["items"])


def test_vehicle_listing_cache_and_admin_invalidation(monkeypatch):
    cache_service.delete_prefix("vehicles:")
    fake = _FakeSupabase(role="admin")
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )

    first = client.get("/api/v1/vehicles/available")
    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert first.json()["total"] == 1

    second = client.get("/api/v1/vehicles/available")
    assert second.status_code == 200
    assert second.json()["cached"] is True

    create_res = client.post(
        "/api/v1/vehicles",
        headers={"Authorization": "Bearer admin-jwt"},
        json={
            "name": "Polestar 2",
            "category": "Electric",
            "fuel_type": "Electric",
            "daily_rate": 98,
            "hub": "Terminal B",
            "plate": "EVN-7731",
            "status": "Available",
        },
    )
    assert create_res.status_code == 201

    after_create = client.get("/api/v1/vehicles/available")
    assert after_create.status_code == 200
    assert after_create.json()["cached"] is False
    assert after_create.json()["total"] == 2


def test_customer_cannot_mutate_vehicles(monkeypatch):
    fake = _FakeSupabase(role="customer")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )

    res = client.post(
        "/api/v1/vehicles",
        headers={"Authorization": "Bearer customer-jwt"},
        json={
            "name": "Unauthorized Car",
            "category": "Compact",
            "daily_rate": 50,
            "hub": "City Center",
            "plate": "NO-123",
        },
    )
    assert res.status_code == 403


def test_legacy_supabase_vehicle_column_aliases(monkeypatch):
    cache_service.delete_prefix("vehicles:")
    legacy_row = {
        "id": "veh-legacy-1",
        "brand": "Volvo",
        "model": "XC60",
        "category": "SUV",
        "transmission": "Automatic",
        "fuel_type": "Hybrid",
        "seats": 5,
        "price_per_day": 115.0,
        "registration_number": "VLV-9120",
        "is_available": True,
    }
    fake = _FakeSupabase(role="customer")
    fake.vehicles = [legacy_row]
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)

    res = client.get("/api/v1/vehicles/available")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 1
    assert items[0]["name"] == "Volvo XC60"
    assert items[0]["daily_rate"] == 115.0
    assert items[0]["plate"] == "VLV-9120"
    assert items[0]["status"] == "Available"
