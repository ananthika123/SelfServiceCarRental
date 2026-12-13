"""Phase 2 tests: authentication validation, JWT verification, and RBAC."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app

client = TestClient(app)


class _DummyTableQuery:
    def __init__(self, row):
        self._row = row

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def execute(self):
        return SimpleNamespace(data=[self._row] if self._row else [])


class _DummyClient:
    def __init__(self, user_obj, profile_row):
        self._user_obj = user_obj
        self._profile_row = profile_row
        self.auth = SimpleNamespace(
            get_user=lambda _token: SimpleNamespace(user=self._user_obj)
        )
        self.postgrest = SimpleNamespace(auth=lambda _token: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        assert name == "profiles"
        return _DummyTableQuery(self._profile_row)


def test_me_requires_token():
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_admin_check_requires_token():
    response = client.get("/api/v1/auth/admin-check")
    assert response.status_code == 401


def test_register_validation_rejects_bad_input():
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "123", "full_name": "A"},
    )
    assert response.status_code == 422


def test_customer_token_verified_and_blocked_from_admin(monkeypatch):
    fake_user = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        email="driver@example.com",
        user_metadata={"full_name": "Alex Driver", "role": "customer"},
    )
    fake_profile = {
        "id": fake_user.id,
        "email": fake_user.email,
        "full_name": "Alex Driver",
        "role": "customer",
        "tier": "FleetPass Priority",
    }
    dummy = _DummyClient(fake_user, fake_profile)
    monkeypatch.setattr(security, "get_supabase_client", lambda: dummy)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _token: dummy
    )

    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer valid-customer-jwt"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["id"] == fake_user.id
    assert me_res.json()["role"] == "customer"

    admin_res = client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": "Bearer valid-customer-jwt"},
    )
    assert admin_res.status_code == 403


def test_admin_token_allowed_on_admin_check(monkeypatch):
    fake_user = SimpleNamespace(
        id="22222222-2222-2222-2222-222222222222",
        email="ops@example.com",
        user_metadata={"full_name": "Jordan Ops", "role": "customer"},
    )
    fake_profile = {
        "id": fake_user.id,
        "email": fake_user.email,
        "full_name": "Jordan Ops",
        "role": "admin",
        "tier": "Fleet Operations",
    }
    dummy = _DummyClient(fake_user, fake_profile)
    monkeypatch.setattr(security, "get_supabase_client", lambda: dummy)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _token: dummy
    )

    admin_res = client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": "Bearer valid-admin-jwt"},
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["status"] == "authorized"


def test_user_metadata_admin_role_is_ignored_without_profile_admin(monkeypatch):
    fake_user = SimpleNamespace(
        id="33333333-3333-3333-3333-333333333333",
        email="spoof@example.com",
        user_metadata={"full_name": "Spoof User", "role": "admin"},
    )
    # Profile row missing or customer -> must stay customer
    dummy = _DummyClient(fake_user, None)
    monkeypatch.setattr(security, "get_supabase_client", lambda: dummy)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _token: dummy
    )

    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer spoof-jwt"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["role"] == "customer"

    admin_res = client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": "Bearer spoof-jwt"},
    )
    assert admin_res.status_code == 403
