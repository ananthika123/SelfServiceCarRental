"""Phase 7 tests: Customer and Admin Backend-for-Frontend (BFF) aggregation routes."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app
from app.services import vehicle_service
from app.services.cache_service import cache_service

client = TestClient(app)


class _BffTableMock:
    def __init__(self, db, name):
        self._db = db
        self._name = name
        self._eq = {}

    def select(self, *_args):
        return self

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        rows = self._db[self._name]
        return SimpleNamespace(
            data=[r for r in rows if all(r.get(k) == v for k, v in self._eq.items())]
        )


class _FakeBffSupabase:
    def __init__(self, role="customer"):
        self.db = {
            "profiles": [
                {"id": "usr-1", "email": "u@example.com", "role": role}
            ],
            "vehicles": [
                {
                    "id": "v1",
                    "name": "BMW 330i",
                    "category": "Sedan",
                    "daily_rate": 89,
                    "hub": "Terminal A",
                    "plate": "NAV-1",
                    "status": "Available",
                }
            ],
            "bookings": [
                {
                    "id": "b1",
                    "booking_code": "BK-2026-1001",
                    "user_id": "usr-1",
                    "vehicle_id": "v1",
                    "pickup_date": "2026-12-10",
                    "return_date": "2026-12-12",
                    "days": 2,
                    "daily_rate": 89,
                    "pickup_hub": "Terminal A",
                    "status": "Active",
                    "pickup_code": "FP-1122",
                }
            ],
            "receipts": [],
        }
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id="usr-1",
                    email="u@example.com",
                    user_metadata={"role": role, "full_name": "Test User"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _BffTableMock(self.db, name)


def test_bff_customer_and_admin_endpoints(monkeypatch):
    cache_service.delete_prefix("vehicles:")
    fake = _FakeBffSupabase(role="customer")
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )

    cust = client.get(
        "/api/v1/bff/customer-dashboard",
        headers={"Authorization": "Bearer cust-jwt"},
    )
    assert cust.status_code == 200
    assert cust.json()["stats"]["available_fleet"] == 1
    assert cust.json()["stats"]["active_trips"] == 1

    # Customer blocked from Admin BFF
    denied = client.get(
        "/api/v1/bff/admin-dashboard",
        headers={"Authorization": "Bearer cust-jwt"},
    )
    assert denied.status_code == 403

    # Admin succeeds
    fake.db["profiles"][0]["role"] = "admin"
    adm = client.get(
        "/api/v1/bff/admin-dashboard",
        headers={"Authorization": "Bearer admin-jwt"},
    )
    assert adm.status_code == 200
    assert adm.json()["kpis"]["total_fleet"] == 1
