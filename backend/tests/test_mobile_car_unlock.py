"""Tests for Mobile-Based Car Unlocking (`POST /api/vehicles/{vehicle_id}/unlock` & lock-status)."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.core import security
from app.core.observability import unlock_rate_limiter
from app.main import app
from app.services import digital_key_service

client = TestClient(app)


class _UnlockTableMock:
    def __init__(self, db, name, *, fail_on_tables=None, enforce_rls_user_id=None):
        self._db = db
        self._name = name
        self._fail_on_tables = fail_on_tables or set()
        self._enforce_rls_user_id = enforce_rls_user_id
        self._mode = "select"
        self._payload = None
        self._eq = {}

    def select(self, *_args):
        self._mode = "select"
        return self

    def insert(self, payload):
        self._mode = "insert"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        if self._name in self._fail_on_tables:
            raise RuntimeError(f"Simulated Supabase DB outage on table {self._name}")

        rows = self._db.setdefault(self._name, [])
        if self._mode == "select":
            matched = [r for r in rows if all(str(r.get(k)) == str(v) for k, v in self._eq.items())]
            if self._name == "bookings" and self._enforce_rls_user_id:
                matched = [r for r in matched if r.get("user_id") == self._enforce_rls_user_id]
            return SimpleNamespace(data=matched)
        if self._mode == "insert":
            new_row = {"id": f"evt-{len(rows) + 1}", **self._payload}
            rows.append(new_row)
            return SimpleNamespace(data=[new_row])
        return SimpleNamespace(data=[])


class _FakeUnlockSupabase:
    def __init__(
        self,
        *,
        user_id="cust-1",
        role="customer",
        bookings=None,
        fail_on_tables=None,
        enforce_rls=True,
    ):
        self.user_id = user_id
        self.role = role
        self.fail_on_tables = fail_on_tables or set()
        self.enforce_rls = enforce_rls
        self.db = {
            "profiles": [
                {"id": user_id, "email": f"{user_id}@example.com", "full_name": "Alex Driver", "role": role}
            ],
            "vehicles": [
                {
                    "id": "veh-100",
                    "name": "BMW 330i xDrive",
                    "plate": "NAV-4082",
                    "hub": "Terminal A · Bay 14",
                    "daily_rate": 89.0,
                    "status": "Available",
                    "is_available": True,
                }
            ],
            "bookings": bookings if bookings is not None else [],
            "vehicle_unlock_events": [],
        }
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id=self.user_id,
                    email=f"{self.user_id}@example.com",
                    user_metadata={"full_name": "Alex Driver"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _UnlockTableMock(
            self.db,
            name,
            fail_on_tables=self.fail_on_tables,
            enforce_rls_user_id=self.user_id if (self.enforce_rls and self.role == "customer") else None,
        )


def _wire_fake_supabase(monkeypatch, fake: _FakeUnlockSupabase):
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)


def _active_window_dates():
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=1)
    end = now + timedelta(days=2)
    return (
        start.date().isoformat(),
        start.strftime("%H:%M"),
        end.date().isoformat(),
        end.strftime("%H:%M"),
    )


@pytest.fixture(autouse=True)
def _reset_unlock_state():
    digital_key_service._VEHICLE_UNLOCK_FALLBACK_LOGS.clear()
    digital_key_service._VEHICLE_LOCK_CACHE.clear()
    unlock_rate_limiter._buckets.clear()


def test_unlock_valid_active_booking_and_history(monkeypatch):
    p_date, p_time, r_date, r_time = _active_window_dates()
    fake = _FakeUnlockSupabase(
        user_id="cust-1",
        bookings=[
            {
                "id": "bk-valid",
                "booking_code": "BK-2026-2001",
                "user_id": "cust-1",
                "vehicle_id": "veh-100",
                "pickup_date": p_date,
                "pickup_time": p_time,
                "return_date": r_date,
                "return_time": r_time,
                "days": 2,
                "daily_rate": 89.0,
                "total_amount": 178.0,
                "status": "Active",
                "pickup_code": "FP-2001",
            }
        ],
    )
    _wire_fake_supabase(monkeypatch, fake)
    headers = {"Authorization": "Bearer cust-jwt"}

    pre = client.get("/api/vehicles/veh-100/lock-status", headers=headers)
    assert pre.status_code == 200
    assert pre.json()["lock_status"] == "Locked"
    assert pre.json()["can_unlock"] is True

    unlock = client.post("/api/vehicles/veh-100/unlock", headers=headers, json={})
    assert unlock.status_code == 200
    body = unlock.json()
    assert body["lock_status"] == "Unlocked"
    assert body["unlock_result"] == "success"
    assert body["persisted_to_supabase"] is True
    assert len(fake.db["vehicle_unlock_events"]) == 1
    assert fake.db["vehicle_unlock_events"][0]["booking_id"] == "bk-valid"

    post = client.get("/api/vehicles/veh-100/lock-status", headers=headers)
    assert post.status_code == 200
    assert post.json()["lock_status"] == "Unlocked"
    assert post.json()["can_unlock"] is False
    assert len(post.json()["unlock_history"]) == 1


def test_unlock_customer_without_booking_denied_and_logged(monkeypatch):
    fake = _FakeUnlockSupabase(user_id="cust-no-booking", bookings=[])
    _wire_fake_supabase(monkeypatch, fake)
    headers = {"Authorization": "Bearer cust-jwt"}

    res = client.post("/api/vehicles/veh-100/unlock", headers=headers, json={})
    assert res.status_code == 403
    assert "access denied" in res.json()["detail"].lower()
    assert len(fake.db["vehicle_unlock_events"]) == 1
    assert fake.db["vehicle_unlock_events"][0]["lock_status"] == "Access Denied"
    assert fake.db["vehicle_unlock_events"][0]["unlock_result"] == "denied"


def test_unlock_other_customers_vehicle_denied(monkeypatch):
    p_date, p_time, r_date, r_time = _active_window_dates()
    fake = _FakeUnlockSupabase(
        user_id="cust-intruder",
        enforce_rls=False,
        bookings=[
            {
                "id": "bk-other",
                "booking_code": "BK-2026-3001",
                "user_id": "cust-owner",
                "vehicle_id": "veh-100",
                "pickup_date": p_date,
                "pickup_time": p_time,
                "return_date": r_date,
                "return_time": r_time,
                "days": 2,
                "daily_rate": 89.0,
                "status": "Active",
            }
        ],
    )
    _wire_fake_supabase(monkeypatch, fake)
    headers = {"Authorization": "Bearer intruder-jwt"}

    res = client.post(
        "/api/vehicles/veh-100/unlock",
        headers=headers,
        json={"booking_id": "bk-other"},
    )
    assert res.status_code == 403
    assert "another customer" in res.json()["detail"].lower()
    assert fake.db["vehicle_unlock_events"][0]["unlock_result"] == "denied"


def test_unlock_cancelled_and_completed_bookings_denied(monkeypatch):
    p_date, p_time, r_date, r_time = _active_window_dates()
    for blocked_status in ("Cancelled", "Completed"):
        fake = _FakeUnlockSupabase(
            user_id="cust-1",
            bookings=[
                {
                    "id": f"bk-{blocked_status.lower()}",
                    "user_id": "cust-1",
                    "vehicle_id": "veh-100",
                    "pickup_date": p_date,
                    "pickup_time": p_time,
                    "return_date": r_date,
                    "return_time": r_time,
                    "days": 2,
                    "daily_rate": 89.0,
                    "status": blocked_status,
                }
            ],
        )
        _wire_fake_supabase(monkeypatch, fake)
        res = client.post(
            "/api/vehicles/veh-100/unlock",
            headers={"Authorization": "Bearer cust-jwt"},
            json={},
        )
        assert res.status_code == 403
        assert blocked_status.lower() in res.json()["detail"].lower()
        assert fake.db["vehicle_unlock_events"][0]["lock_status"] == "Access Denied"


def test_unlock_outside_permitted_pickup_window_denied(monkeypatch):
    future_start = datetime.now(timezone.utc) + timedelta(days=3)
    future_end = future_start + timedelta(days=2)
    fake = _FakeUnlockSupabase(
        user_id="cust-1",
        bookings=[
            {
                "id": "bk-future",
                "user_id": "cust-1",
                "vehicle_id": "veh-100",
                "pickup_date": future_start.date().isoformat(),
                "pickup_time": future_start.strftime("%H:%M"),
                "return_date": future_end.date().isoformat(),
                "return_time": future_end.strftime("%H:%M"),
                "days": 2,
                "daily_rate": 89.0,
                "status": "Reserved",
            }
        ],
    )
    _wire_fake_supabase(monkeypatch, fake)

    res = client.post(
        "/api/vehicles/veh-100/unlock",
        headers={"Authorization": "Bearer cust-jwt"},
        json={},
    )
    assert res.status_code == 403
    assert "outside permitted pickup time" in res.json()["detail"].lower()
    assert fake.db["vehicle_unlock_events"][0]["unlock_result"] == "denied"


def test_unlock_already_unlocked_rejected_with_conflict(monkeypatch):
    p_date, p_time, r_date, r_time = _active_window_dates()
    fake = _FakeUnlockSupabase(
        user_id="cust-1",
        bookings=[
            {
                "id": "bk-dup",
                "user_id": "cust-1",
                "vehicle_id": "veh-100",
                "pickup_date": p_date,
                "pickup_time": p_time,
                "return_date": r_date,
                "return_time": r_time,
                "days": 2,
                "daily_rate": 89.0,
                "status": "Active",
            }
        ],
    )
    _wire_fake_supabase(monkeypatch, fake)
    headers = {"Authorization": "Bearer cust-jwt"}

    first = client.post("/api/vehicles/veh-100/unlock", headers=headers, json={})
    assert first.status_code == 200

    second = client.post("/api/vehicles/veh-100/unlock", headers=headers, json={})
    assert second.status_code == 409
    assert "already unlocked" in second.json()["detail"].lower()
    results = [e["unlock_result"] for e in fake.db["vehicle_unlock_events"]]
    assert "already_unlocked" in results


def test_unlock_database_failure_and_smart_lock_timeout(monkeypatch):
    p_date, p_time, r_date, r_time = _active_window_dates()
    booking = {
        "id": "bk-db-err",
        "user_id": "cust-1",
        "vehicle_id": "veh-100",
        "pickup_date": p_date,
        "pickup_time": p_time,
        "return_date": r_date,
        "return_time": r_time,
        "days": 2,
        "daily_rate": 89.0,
        "status": "Active",
    }

    # 1. Database write outage must fail cleanly (503) and NEVER claim Unlocked
    fake_db_err = _FakeUnlockSupabase(
        user_id="cust-1",
        bookings=[booking],
        fail_on_tables={"vehicle_unlock_events"},
    )
    _wire_fake_supabase(monkeypatch, fake_db_err)
    res_db = client.post(
        "/api/vehicles/veh-100/unlock",
        headers={"Authorization": "Bearer cust-jwt"},
        json={},
    )
    assert res_db.status_code == 503
    assert "database failure" in res_db.json()["detail"].lower()

    # 2. Simulated telematics timeout must return 502 and log Locked / failed
    fake_timeout = _FakeUnlockSupabase(user_id="cust-1", bookings=[booking])
    _wire_fake_supabase(monkeypatch, fake_timeout)
    res_timeout = client.post(
        "/api/vehicles/veh-100/unlock",
        headers={"Authorization": "Bearer cust-jwt"},
        json={"simulate_failure": True},
    )
    assert res_timeout.status_code == 502
    assert fake_timeout.db["vehicle_unlock_events"][0]["lock_status"] == "Locked"
    assert fake_timeout.db["vehicle_unlock_events"][0]["unlock_result"] == "failed"


def test_unlock_status_consistency_ist_window_and_duplicate_block(monkeypatch):
    future_start = datetime.now(timezone.utc) + timedelta(days=3)
    future_end = future_start + timedelta(days=2)
    p_active, p_active_t, r_active, r_active_t = _active_window_dates()

    fake = _FakeUnlockSupabase(
        user_id="cust-1",
        bookings=[
            {
                "id": "bk-early",
                "booking_code": "BK-2026-EARLY",
                "user_id": "cust-1",
                "vehicle_id": "veh-100",
                "pickup_date": future_start.date().isoformat(),
                "pickup_time": future_start.strftime("%H:%M"),
                "return_date": future_end.date().isoformat(),
                "return_time": future_end.strftime("%H:%M"),
                "days": 2,
                "daily_rate": 2999.0,
                "status": "Reserved",
            },
            {
                "id": "bk-ready",
                "booking_code": "BK-2026-READY",
                "user_id": "cust-1",
                "vehicle_id": "veh-100",
                "pickup_date": p_active,
                "pickup_time": p_active_t,
                "return_date": r_active,
                "return_time": r_active_t,
                "days": 2,
                "daily_rate": 2999.0,
                "status": "Reserved",
            },
        ],
    )
    _wire_fake_supabase(monkeypatch, fake)
    headers = {"Authorization": "Bearer cust-jwt"}

    # 1. Early booking: lock-status, mobile unlock, AND digital-key token request all deny in IST
    early_status = client.get("/api/vehicles/veh-100/lock-status?booking_id=bk-early", headers=headers)
    assert early_status.status_code == 200
    assert early_status.json()["lock_status"] == "Access Denied"
    assert "IST" in early_status.json()["denial_reason"]

    early_unlock = client.post("/api/vehicles/veh-100/unlock", headers=headers, json={"booking_id": "bk-early"})
    assert early_unlock.status_code == 403
    assert "IST" in early_unlock.json()["detail"]

    early_key = client.post("/api/v1/digital-keys/bk-early/request", headers=headers)
    assert early_key.status_code == 403

    # Status must REMAIN Access Denied after denied attempt (never flips to Unlocked)
    after_denied = client.get("/api/vehicles/veh-100/lock-status?booking_id=bk-early", headers=headers)
    assert after_denied.status_code == 200
    assert after_denied.json()["lock_status"] == "Access Denied"
    assert len(after_denied.json()["unlock_history"]) == 2

    # 2. Unlocking bk-ready succeeds, blocks duplicate unlock via digital-key too, and doesn't leak into bk-early
    ok_unlock = client.post("/api/vehicles/veh-100/unlock", headers=headers, json={"booking_id": "bk-ready"})
    assert ok_unlock.status_code == 200
    assert ok_unlock.json()["lock_status"] == "Unlocked"

    dup_key = client.post("/api/v1/digital-keys/bk-ready/request", headers=headers)
    assert dup_key.status_code == 409

    # Confirm bk-early STILL shows Access Denied and its history does NOT show bk-ready's Unlocked event!
    early_recheck = client.get("/api/vehicles/veh-100/lock-status?booking_id=bk-early", headers=headers)
    assert early_recheck.json()["lock_status"] == "Access Denied"
    assert all(ev["lock_status"] != "Unlocked" for ev in early_recheck.json()["unlock_history"])

