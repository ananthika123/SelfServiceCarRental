"""Phase 4 tests: booking creation, overlap prevention, status transitions, cancellation."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app

client = TestClient(app)


class _TableMock:
    def __init__(self, db, name):
        self._db = db
        self._name = name
        self._mode = "select"
        self._payload = None
        self._eq = {}
        self._in = {}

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

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def in_(self, col, vals):
        self._in[col] = set(vals)
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def _matches(self, row):
        return all(row.get(k) == v for k, v in self._eq.items()) and all(
            row.get(k) in vals for k, vals in self._in.items()
        )

    def execute(self):
        rows = self._db[self._name]
        if self._mode == "select":
            return SimpleNamespace(data=[r for r in rows if self._matches(r)])
        if self._mode == "insert":
            new_row = {"id": f"bk-uuid-{len(rows) + 1}", **self._payload}
            rows.append(new_row)
            return SimpleNamespace(data=[new_row])
        if self._mode == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeBookingSupabase:
    def __init__(self):
        self.db = {
            "profiles": [
                {
                    "id": "cust-123",
                    "email": "cust@example.com",
                    "full_name": "Alex Morgan",
                    "role": "customer",
                }
            ],
            "vehicles": [
                {
                    "id": "veh-1",
                    "name": "BMW 330i",
                    "daily_rate": 89.0,
                    "hub": "Terminal A",
                    "status": "Available",
                },
                {
                    "id": "veh-maint",
                    "name": "Lexus NX",
                    "daily_rate": 106.0,
                    "hub": "Terminal A",
                    "status": "Maintenance",
                },
                {
                    "id": "veh-legacy-unavail",
                    "name": "Audi A4",
                    "daily_rate": 98.0,
                    "hub": "Terminal A",
                    "is_available": False,
                },
            ],
            "bookings": [],
        }
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id="cust-123",
                    email="cust@example.com",
                    user_metadata={"full_name": "Alex Morgan", "role": "customer"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _TableMock(self.db, name)


def test_booking_requires_auth():
    res = client.get("/api/v1/bookings")
    assert res.status_code == 401


def test_booking_lifecycle_and_overlap_guard(monkeypatch):
    fake = _FakeBookingSupabase()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )
    headers = {"Authorization": "Bearer customer-jwt"}

    # 1. Invalid date range
    bad_dates = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-1",
            "pickup_date": "2026-12-20",
            "return_date": "2026-12-18",
        },
    )
    assert bad_dates.status_code == 422

    # 2. Maintenance vehicle blocked
    maint = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-maint",
            "pickup_date": "2026-12-20",
            "return_date": "2026-12-22",
        },
    )
    assert maint.status_code == 409

    # 2b. Legacy is_available=False vehicle blocked
    legacy_unavail = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-legacy-unavail",
            "pickup_date": "2026-12-20",
            "return_date": "2026-12-22",
        },
    )
    assert legacy_unavail.status_code == 409

    # 3. Create valid booking with pickup/return locations and times
    created = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-1",
            "pickup_date": "2026-12-20",
            "return_date": "2026-12-23",
            "pickup_time": "09:00",
            "return_time": "09:00",
            "pickup_location": "Terminal A · Bay 14",
            "return_location": "Downtown Hub · Level 2",
            "daily_rate": 1.0,  # Frontend price tampering must be ignored
        },
    )
    assert created.status_code == 201
    booking = created.json()
    assert booking["user_id"] == "cust-123"
    assert booking["days"] == 3
    assert booking["daily_rate"] == 89.0
    assert booking["subtotal_amount"] == 267.0
    assert booking["tax_amount"] == 48.06
    assert booking["estimated_total"] == 315.06
    assert booking["security_deposit_amount"] == 5000.0
    assert booking["can_edit"] is True
    assert booking["can_cancel"] is True
    assert booking["is_unlocked"] is False
    assert booking["pickup_location"] == "Terminal A · Bay 14"
    assert booking["return_location"] == "Downtown Hub · Level 2"
    assert booking["status"] == "Reserved"

    # 4. Overlapping dates blocked
    overlap = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-1",
            "pickup_date": "2026-12-21",
            "return_date": "2026-12-24",
        },
    )
    assert overlap.status_code == 409

    # 5. Adjacent turnaround booking succeeds
    adjacent = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-1",
            "pickup_date": "2026-12-23",
            "return_date": "2026-12-25",
        },
    )
    assert adjacent.status_code == 201

    # 6. Customer cannot bypass pickup inspection via PATCH /status
    bypass = client.patch(
        f"/api/v1/bookings/{booking['id']}/status",
        headers=headers,
        json={"status": "Active"},
    )
    assert bypass.status_code == 403

    # 7. Cancel first booking
    cancelled = client.post(
        f"/api/v1/bookings/{booking['id']}/cancel",
        headers=headers,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "Cancelled"


def test_legacy_pickup_at_return_at_schema_and_42501_error(monkeypatch):
    fake = _FakeBookingSupabase()
    fake.db["bookings"] = [
        {
            "id": "legacy-bk-1",
            "user_id": "cust-123",
            "vehicle_id": "veh-1",
            "pickup_location": "Terminal A",
            "return_location": "Downtown Hub",
            "pickup_at": "2026-12-13T10:00:00+00:00",
            "return_at": "2026-12-16T10:00:00+00:00",
            "status": "reserved",
            "total_amount": 267.0,
            "security_deposit": 250.0,
            "created_at": "2026-12-12T10:00:00+00:00",
        }
    ]
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )
    headers = {"Authorization": "Bearer customer-jwt"}

    # Listing normalizes pickup_at/return_at, total_amount, security_deposit, and lowercase 'reserved'
    listed = client.get("/api/v1/bookings", headers=headers)
    assert listed.status_code == 200
    item = listed.json()["items"][0]
    assert item["pickup_date"] == "2026-12-13"
    assert item["return_date"] == "2026-12-16"
    assert item["days"] == 3
    assert item["daily_rate"] == 89.0
    assert item["estimated_total"] == 267.0
    assert item["security_deposit_amount"] == 250.0
    assert item["status"] == "Reserved"

    # Overlapping request against legacy pickup_at/return_at row is blocked (409)
    overlap = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "vehicle_id": "veh-1",
            "pickup_date": "2026-12-14",
            "return_date": "2026-12-15",
        },
    )
    assert overlap.status_code == 409

    # 42501 permission denied is surfaced clearly with 503
    def _deny_table(_name):
        if _name == "profiles":
            return _TableMock(fake.db, "profiles")
        return SimpleNamespace(
            select=lambda *_a: SimpleNamespace(
                eq=lambda *_a: SimpleNamespace(
                    order=lambda *_a, **_k: SimpleNamespace(
                        execute=lambda: (_ for _ in ()).throw(
                            RuntimeError("{'message': 'permission denied for table bookings', 'code': '42501'}")
                        )
                    )
                )
            )
        )

    fake_denied = SimpleNamespace(
        auth=fake.auth,
        postgrest=fake.postgrest,
        storage=fake.storage,
        table=_deny_table,
    )
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake_denied
    )
    denied_res = client.get("/api/v1/bookings", headers=headers)
    assert denied_res.status_code == 503
    assert "42501" in denied_res.json()["detail"]
