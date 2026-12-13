"""Tests for pre-unlock booking edit, cancellation, post-unlock lockout, INR pricing, and vehicle delete guard."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.core.pricing import compute_booking_quote
from app.main import app
from app.services import digital_key_service, vehicle_service

client = TestClient(app)


class _FullMockTable:
    def __init__(self, db, name):
        self._db = db
        self._name = name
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

    def update(self, payload):
        self._mode = "update"
        self._payload = payload
        return self

    def delete(self):
        self._mode = "delete"
        return self

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        rows = self._db.setdefault(self._name, [])
        if self._mode == "select":
            return SimpleNamespace(
                data=[r for r in rows if all(r.get(k) == v for k, v in self._eq.items())]
            )
        if self._mode == "insert":
            new_row = {"id": f"{self._name}-{len(rows) + 1}", **self._payload}
            rows.append(new_row)
            return SimpleNamespace(data=[new_row])
        if self._mode == "update":
            updated = []
            for r in rows:
                if all(r.get(k) == v for k, v in self._eq.items()):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        if self._mode == "delete":
            removed, kept = [], []
            for r in rows:
                if all(r.get(k) == v for k, v in self._eq.items()):
                    removed.append(r)
                else:
                    kept.append(r)
            rows[:] = kept
            return SimpleNamespace(data=removed)
        return SimpleNamespace(data=[])


class _FakeEditCancelSupabase:
    def __init__(self):
        self.db = {
            "profiles": [
                {"id": "cust-1", "email": "cust1@example.com", "full_name": "Aarav Sharma", "role": "customer"},
                {"id": "cust-2", "email": "cust2@example.com", "full_name": "Diya Nair", "role": "customer"},
                {"id": "adm-1", "email": "admin@example.com", "full_name": "Fleet Admin", "role": "admin"},
            ],
            "vehicles": [
                {
                    "id": "veh-ind-1",
                    "brand": "Hyundai",
                    "model": "Creta",
                    "name": "Hyundai Creta",
                    "category": "SUV",
                    "daily_rate": 3499.0,
                    "deposit_amount": 7500.0,
                    "hub": "Delhi NCR · CyberHub Gurugram",
                    "plate": "HR26FP8192",
                    "status": "Available",
                }
            ],
            "bookings": [],
            "vehicle_unlock_events": [],
        }

        def _get_user(token):
            mapping = {
                "cust1-jwt": ("cust-1", "cust1@example.com", "Aarav Sharma", "customer"),
                "cust2-jwt": ("cust-2", "cust2@example.com", "Diya Nair", "customer"),
                "admin-jwt": ("adm-1", "admin@example.com", "Fleet Admin", "admin"),
            }
            uid, email, name, role = mapping.get(token, mapping["cust1-jwt"])
            return SimpleNamespace(
                user=SimpleNamespace(id=uid, email=email, user_metadata={"full_name": name, "role": role})
            )

        self.auth = SimpleNamespace(get_user=_get_user)
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _FullMockTable(self.db, name)


def test_inr_quote_calculation():
    quote = compute_booking_quote(3499.0, 3, category="SUV")
    assert quote.days == 3
    assert quote.subtotal_amount == 10497.0
    assert quote.tax_amount == 1889.46
    assert quote.total_amount == 12386.46
    assert quote.security_deposit_amount == 7500.0


def test_booking_edit_cancel_unlock_lockout_and_vehicle_delete_guard(monkeypatch):
    fake = _FakeEditCancelSupabase()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)
    digital_key_service._VEHICLE_LOCK_CACHE.clear()
    digital_key_service._VEHICLE_UNLOCK_FALLBACK_LOGS.clear()
    digital_key_service._BOOKING_COMMAND_LOGS.clear()
    digital_key_service._UNLOCK_TABLE_MISSING = False

    cust1 = {"Authorization": "Bearer cust1-jwt"}
    cust2 = {"Authorization": "Bearer cust2-jwt"}
    admin = {"Authorization": "Bearer admin-jwt"}

    # Active pickup window so unlock is allowed later
    now = datetime.now(timezone.utc)
    pickup_d = now.date().isoformat()
    return_d = (now + timedelta(days=2)).date().isoformat()
    extended_return_d = (now + timedelta(days=4)).date().isoformat()

    created = client.post(
        "/api/v1/bookings",
        headers=cust1,
        json={
            "vehicle_id": "veh-ind-1",
            "pickup_date": pickup_d,
            "return_date": return_d,
            "pickup_time": "09:00",
            "return_time": "09:00",
            "pickup_location": "Delhi NCR · CyberHub Gurugram",
            "return_location": "Delhi IGI Airport · Terminal 3",
        },
    )
    assert created.status_code == 201
    bk = created.json()
    assert bk["can_edit"] is True
    assert bk["can_cancel"] is True
    assert bk["is_unlocked"] is False
    assert bk["subtotal_amount"] == 6998.0
    assert bk["tax_amount"] == 1259.64
    assert bk["estimated_total"] == 8257.64
    assert bk["security_deposit_amount"] == 7500.0

    # Admin cannot delete vehicle while an active/reserved booking exists
    del_blocked = client.delete("/api/v1/vehicles/veh-ind-1", headers=admin)
    assert del_blocked.status_code == 409

    # Other customer cannot edit or cancel cust1's booking
    assert client.patch(
        f"/api/v1/bookings/{bk['id']}",
        headers=cust2,
        json={"return_location": "Unauthorized Hub"},
    ).status_code == 404
    assert client.post(f"/api/v1/bookings/{bk['id']}/cancel", headers=cust2).status_code == 404

    # Customer 2 creates a non-overlapping booking right after cust1's initial booking
    other_start = (now + timedelta(days=6)).date().isoformat()
    other_end = (now + timedelta(days=8)).date().isoformat()
    bk2 = client.post(
        "/api/v1/bookings",
        headers=cust2,
        json={
            "vehicle_id": "veh-ind-1",
            "pickup_date": other_start,
            "return_date": other_end,
        },
    )
    assert bk2.status_code == 201

    # Overlap validation prevents extending cust1's booking into cust2's slot
    bad_extend = client.patch(
        f"/api/v1/bookings/{bk['id']}",
        headers=cust1,
        json={"return_date": other_end},
    )
    assert bad_extend.status_code == 409

    # Valid edit extends booking to 4 days and updates locations + GST quote
    edited = client.patch(
        f"/api/v1/bookings/{bk['id']}",
        headers=cust1,
        json={
            "return_date": extended_return_d,
            "return_location": "Delhi NCR · CyberHub Gurugram",
        },
    )
    assert edited.status_code == 200
    edited_body = edited.json()
    assert edited_body["days"] == 4
    assert edited_body["subtotal_amount"] == 13996.0
    assert edited_body["tax_amount"] == 2519.28
    assert edited_body["estimated_total"] == 16515.28
    assert edited_body["return_location"] == "Delhi NCR · CyberHub Gurugram"

    # Unlock the vehicle via Mobile Car Unlock endpoint
    unlock_res = client.post(
        "/api/vehicles/veh-ind-1/unlock",
        headers=cust1,
        json={"booking_id": bk["id"]},
    )
    assert unlock_res.status_code == 200
    assert unlock_res.json()["lock_status"] == "Unlocked"

    # Post-unlock check: booking details now lock Edit & Cancel and backend rejects both with 409
    after_unlock = client.get(f"/api/v1/bookings/{bk['id']}", headers=cust1).json()
    assert after_unlock["is_unlocked"] is True
    assert after_unlock["can_edit"] is False
    assert after_unlock["can_cancel"] is False
    assert "unlocked" in after_unlock["edit_blocked_reason"].lower()

    edit_locked = client.patch(
        f"/api/v1/bookings/{bk['id']}",
        headers=cust1,
        json={"return_location": "Late Change"},
    )
    assert edit_locked.status_code == 409

    cancel_locked = client.post(
        f"/api/v1/bookings/{bk['id']}/cancel",
        headers=cust1,
        json={"reason": "Plan changed"},
    )
    assert cancel_locked.status_code == 409

    # Customer 2 (still locked) cancels before unlock with a reason & releases availability cleanly
    fake.db["vehicles"][0]["status"] = "Booked"
    # Cancel bk1's lock directly? Let's complete bk1 in fake DB to confirm releasing vehicle status when bk2 cancels
    fake.db["bookings"][0]["status"] = "Completed"
    cancelled2 = client.post(
        f"/api/v1/bookings/{bk2.json()['id']}/cancel",
        headers=cust2,
        json={"reason": "Flight rescheduled"},
    )
    assert cancelled2.status_code == 200
    c2_body = cancelled2.json()
    assert c2_body["status"] == "Cancelled"
    assert c2_body["cancellation_reason"] == "Flight rescheduled"
    assert c2_body["cancelled_at"] is not None
    assert fake.db["vehicles"][0]["status"] == "Available"

    # Now no active/reserved bookings remain, so admin can safely delete the vehicle
    del_ok = client.delete("/api/v1/vehicles/veh-ind-1", headers=admin)
    assert del_ok.status_code == 200


def test_edit_and_cancel_blocked_after_pickup_inspection_starts(monkeypatch):
    from app.services import booking_service, storage_service

    fake = _FakeEditCancelSupabase()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)
    digital_key_service._VEHICLE_LOCK_CACHE.clear()
    digital_key_service._VEHICLE_UNLOCK_FALLBACK_LOGS.clear()
    digital_key_service._BOOKING_COMMAND_LOGS.clear()
    booking_service._BOOKING_AUDIT_EXTRAS.clear()
    storage_service._UPLOADED_DRAFTS.clear()

    cust1 = {"Authorization": "Bearer cust1-jwt"}
    now = datetime.now(timezone.utc)
    created = client.post(
        "/api/v1/bookings",
        headers=cust1,
        json={
            "vehicle_id": "veh-ind-1",
            "pickup_date": (now + timedelta(days=1)).date().isoformat(),
            "return_date": (now + timedelta(days=3)).date().isoformat(),
        },
    )
    assert created.status_code == 201
    bk_id = created.json()["id"]

    # Simulate uploading first pickup photo draft (pickup inspection started, status still Reserved)
    storage_service._UPLOADED_DRAFTS[(bk_id, "pickup")] = {
        "front": {
            "side": "front",
            "bucket": "inspection-photos",
            "path": f"cust-1/vehicle-inspections/{bk_id}/pickup/front-1.jpg",
            "filename": "front-1.jpg",
        }
    }
    try:
        details = client.get(f"/api/v1/bookings/{bk_id}", headers=cust1).json()
        assert details["has_pickup_started"] is True
        assert details["can_edit"] is False
        assert details["can_cancel"] is False
        assert "pickup inspection" in details["edit_blocked_reason"].lower()

        assert client.patch(
            f"/api/v1/bookings/{bk_id}",
            headers=cust1,
            json={"return_location": "Changed Hub"},
        ).status_code == 409

        assert client.post(f"/api/v1/bookings/{bk_id}/cancel", headers=cust1).status_code == 409
    finally:
        storage_service._UPLOADED_DRAFTS.clear()

