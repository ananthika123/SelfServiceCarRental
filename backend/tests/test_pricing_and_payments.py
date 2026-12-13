"""Tests for Indian INR vehicle pricing sync, category config, and payment workflows."""

from datetime import date, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app
from app.services import digital_key_service, payment_service, vehicle_service

client = TestClient(app)


class _PaymentFlowTableMock:
    def __init__(self, db, name):
        self._db = db
        self._name = name
        self._mode = "select"
        self._payload = None
        self._eq = {}
        self._in = {}
        self._limit = None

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

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row):
        return all(row.get(k) == v for k, v in self._eq.items()) and all(
            row.get(k) in vals for k, vals in self._in.items()
        )

    def execute(self):
        rows = self._db[self._name]
        if self._mode == "select":
            matched = [r for r in rows if self._matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._mode == "insert":
            prefix = self._name[:3]
            new_row = {"id": f"{prefix}-uuid-{len(rows) + 1}", **self._payload}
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


class _FakePaymentSupabase:
    def __init__(self):
        self.db = {
            "profiles": [
                {
                    "id": "cust-123",
                    "email": "cust@example.com",
                    "full_name": "Aarav Sharma",
                    "role": "customer",
                },
                {
                    "id": "admin-999",
                    "email": "admin@fleetpass.in",
                    "full_name": "FleetOps Admin",
                    "role": "admin",
                },
            ],
            "vehicles": [
                {
                    "id": "veh-porsche",
                    "name": "Porsche Macan S",
                    "brand": "Porsche",
                    "model": "Macan S",
                    "category": "Luxury SUV",
                    "daily_rate": 149.0,
                    "price_per_day": 149.0,
                    "deposit_amount": 500.0,
                    "hub": "Bengaluru Kempegowda T2",
                    "status": "Available",
                    "is_available": True,
                },
                {
                    "id": "veh-lexus",
                    "name": "Lexus NX 350h",
                    "brand": "Lexus",
                    "model": "NX 350h",
                    "category": "Midsize SUV",
                    "daily_rate": 106.0,
                    "price_per_day": 106.0,
                    "deposit_amount": 500.0,
                    "hub": "Mumbai CSMIA T2",
                    "status": "Booked",
                    "is_available": False,
                },
            ],
            "bookings": [],
            "payments": [],
            "receipts": [],
            "vehicle_unlock_events": [],
        }

        def _get_user(token):
            mapping = {
                "cust-jwt": ("cust-123", "cust@example.com", "Aarav Sharma", "customer"),
                "admin-jwt": ("admin-999", "admin@fleetpass.in", "FleetOps Admin", "admin"),
            }
            uid, email, name, role = mapping.get(token, mapping["cust-jwt"])
            return SimpleNamespace(
                user=SimpleNamespace(
                    id=uid,
                    email=email,
                    user_metadata={"full_name": name, "role": role},
                )
            )

        self.auth = SimpleNamespace(get_user=_get_user)
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _PaymentFlowTableMock(self.db, name)


def _setup_fake(monkeypatch):
    payment_service._PAYMENT_FALLBACK_BY_BOOKING.clear()
    payment_service._PAYMENTS_TABLE_MISSING = False
    digital_key_service._VEHICLE_LOCK_CACHE.clear()
    digital_key_service._VEHICLE_UNLOCK_FALLBACK_LOGS.clear()
    digital_key_service._BOOKING_COMMAND_LOGS.clear()
    digital_key_service._UNLOCK_TABLE_MISSING = False

    fake = _FakePaymentSupabase()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    monkeypatch.setattr(vehicle_service, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        vehicle_service,
        "cache_service",
        SimpleNamespace(
            get_json=lambda _k: None,
            set_json=lambda *_a, **_kw: None,
            delete_prefix=lambda *_a: None,
        ),
    )
    return fake


def test_admin_sync_legacy_inr_pricing_preserves_availability(monkeypatch):
    fake = _setup_fake(monkeypatch)
    cust_headers = {"Authorization": "Bearer cust-jwt"}
    admin_headers = {"Authorization": "Bearer admin-jwt"}

    # Customer cannot update category pricing or run sync
    denied = client.post("/api/v1/vehicles/sync-inr-pricing", headers=cust_headers)
    assert denied.status_code == 403

    # Admin sync upgrades < 500 legacy rows to realistic INR without touching Booked status
    res = client.post("/api/v1/vehicles/sync-inr-pricing", headers=admin_headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["updated_count"] == 2

    porsche = fake.db["vehicles"][0]
    lexus = fake.db["vehicles"][1]
    assert porsche["daily_rate"] == 12500.0
    assert porsche["deposit_amount"] == 15000.0
    assert porsche["status"] == "Available"
    assert lexus["daily_rate"] == 8500.0
    assert lexus["deposit_amount"] == 10000.0
    assert lexus["status"] == "Booked"

    cfg_res = client.patch(
        "/api/v1/vehicles/pricing-config",
        headers=admin_headers,
        json={"category": "Compact", "daily_rate": 2600.0, "deposit_amount": 5000.0, "apply_to_fleet": False},
    )
    assert cfg_res.status_code == 200, cfg_res.text
    assert cfg_res.json()["rule"]["daily_rate"] == 2600.0

    cfg_list = client.get("/api/v1/vehicles/pricing-config", headers=admin_headers)
    assert cfg_list.status_code == 200
    compact = [r for r in cfg_list.json()["rules"] if r["category"] == "Compact"][0]
    assert compact["daily_rate"] == 2600.0


def test_booking_inr_breakdown_and_pay_at_pickup_pending(monkeypatch):
    fake = _setup_fake(monkeypatch)
    fake.db["vehicles"][0]["daily_rate"] = 12500.0
    fake.db["vehicles"][0]["deposit_amount"] = 15000.0
    cust_headers = {"Authorization": "Bearer cust-jwt"}

    pickup = (date.today() + timedelta(days=2)).isoformat()
    ret = (date.today() + timedelta(days=4)).isoformat()
    res = client.post(
        "/api/v1/bookings",
        headers=cust_headers,
        json={
            "vehicle_id": "veh-porsche",
            "pickup_date": pickup,
            "return_date": ret,
            "pickup_time": "10:00",
            "return_time": "10:00",
            "payment_method": "Pay at Pickup",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["days"] == 2
    assert body["daily_rate"] == 12500.0
    assert body["subtotal_amount"] == 25000.0
    assert body["tax_amount"] == 4500.0  # 18% GST
    assert body["estimated_total"] == 29500.0
    assert body["security_deposit_amount"] == 15000.0
    assert body["payment_method"] == "Pay at Pickup"
    assert body["payment_status"] == "Pending"

    pay_res = client.get(f"/api/v1/bookings/{body['id']}/payment", headers=cust_headers)
    assert pay_res.status_code == 200
    pay = pay_res.json()
    assert pay["amount"] == 29500.0
    assert pay["security_deposit_amount"] == 15000.0
    assert pay["payment_status"] == "Pending"
    assert pay["currency"] == "INR"


def test_demo_upi_failure_success_duplicate_guard_tamper_and_unlock_isolation(monkeypatch):
    fake = _setup_fake(monkeypatch)
    fake.db["vehicles"][0]["daily_rate"] = 12500.0
    fake.db["vehicles"][0]["deposit_amount"] = 15000.0
    cust_headers = {"Authorization": "Bearer cust-jwt"}

    # Booking 3 days in the future (outside unlock pickup window)
    pickup = (date.today() + timedelta(days=3)).isoformat()
    ret = (date.today() + timedelta(days=5)).isoformat()
    create_res = client.post(
        "/api/v1/bookings",
        headers=cust_headers,
        json={
            "vehicle_id": "veh-porsche",
            "pickup_date": pickup,
            "return_date": ret,
            "payment_method": "Pay at Pickup",
        },
    )
    assert create_res.status_code == 201
    booking_id = create_res.json()["id"]

    # Duplicate Pay at Pickup while Pending is blocked
    dup_pap = client.post(
        "/api/v1/payments",
        headers=cust_headers,
        json={"booking_id": booking_id, "payment_method": "Pay at Pickup"},
    )
    assert dup_pap.status_code == 409

    # Demo UPI Failure marks Failed (can still be retried)
    fail_res = client.post(
        "/api/v1/payments",
        headers=cust_headers,
        json={
            "booking_id": booking_id,
            "payment_method": "Demo UPI",
            "upi_id": "driver@okaxis",
            "simulate_outcome": "failed",
        },
    )
    assert fail_res.status_code == 201
    fail_pay = fail_res.json()
    assert fail_pay["payment_status"] == "Failed"
    assert "No Real Money Transferred" in fail_pay["notice"]
    assert fail_pay["amount"] == 29500.0

    # Demo UPI Success (even if frontend tries passing extra amount=1, backend ignores & uses 29500)
    ok_res = client.post(
        "/api/v1/payments",
        headers=cust_headers,
        json={
            "booking_id": booking_id,
            "payment_method": "Demo UPI",
            "upi_id": "driver@okaxis",
            "simulate_outcome": "success",
            "amount": 1.0,
        },
    )
    assert ok_res.status_code == 201
    ok_pay = ok_res.json()
    assert ok_pay["payment_status"] == "Successful"
    assert ok_pay["amount"] == 29500.0
    assert ok_pay["transaction_reference"].startswith("UPI-DEMO-")

    # Duplicate payment after Successful is blocked with 409
    dup_ok = client.post(
        "/api/v1/payments",
        headers=cust_headers,
        json={
            "booking_id": booking_id,
            "payment_method": "Demo UPI",
            "simulate_outcome": "success",
        },
    )
    assert dup_ok.status_code == 409

    # Paying NEVER unlocks the vehicle outside pickup window / eligibility
    unlock_res = client.post(
        "/api/vehicles/veh-porsche/unlock",
        headers=cust_headers,
        json={"booking_id": booking_id},
    )
    assert unlock_res.status_code in (400, 403, 409)
    booking_after = client.get(f"/api/v1/bookings/{booking_id}", headers=cust_headers).json()
    assert booking_after["is_unlocked"] is False
    assert booking_after["payment_status"] == "Successful"


def test_admin_payment_status_update_and_customer_block(monkeypatch):
    fake = _setup_fake(monkeypatch)
    fake.db["vehicles"][0]["daily_rate"] = 12500.0
    fake.db["vehicles"][0]["deposit_amount"] = 15000.0
    cust_headers = {"Authorization": "Bearer cust-jwt"}
    admin_headers = {"Authorization": "Bearer admin-jwt"}

    pickup = (date.today() + timedelta(days=1)).isoformat()
    ret = (date.today() + timedelta(days=2)).isoformat()
    bk = client.post(
        "/api/v1/bookings",
        headers=cust_headers,
        json={
            "vehicle_id": "veh-porsche",
            "pickup_date": pickup,
            "return_date": ret,
            "payment_method": "Pay at Pickup",
        },
    ).json()
    payment_id = bk["payment"]["id"]

    # Customer must NOT mark their own Pay at Pickup as Successful
    cust_patch = client.patch(
        f"/api/v1/payments/{payment_id}/status",
        headers=cust_headers,
        json={"payment_status": "Successful"},
    )
    assert cust_patch.status_code == 403

    admin_patch = client.patch(
        f"/api/v1/payments/{payment_id}/status",
        headers=admin_headers,
        json={"payment_status": "Successful", "notes": "Collected UPI at desk"},
    )
    assert admin_patch.status_code == 200, admin_patch.text
    updated = admin_patch.json()
    assert updated["payment_status"] == "Successful"
    assert updated["paid_at"] is not None

    refund_patch = client.patch(
        f"/api/v1/payments/{payment_id}/status",
        headers=admin_headers,
        json={"payment_status": "Refunded"},
    )
    assert refund_patch.status_code == 200
    assert refund_patch.json()["payment_status"] == "Refunded"


def test_receipt_displays_gst_payment_status_and_separate_deposit(monkeypatch):
    fake = _setup_fake(monkeypatch)
    fake.db["vehicles"][0]["daily_rate"] = 12500.0
    fake.db["vehicles"][0]["deposit_amount"] = 15000.0
    cust_headers = {"Authorization": "Bearer cust-jwt"}

    pickup = (date.today() + timedelta(days=1)).isoformat()
    ret = (date.today() + timedelta(days=3)).isoformat()
    bk = client.post(
        "/api/v1/bookings",
        headers=cust_headers,
        json={
            "vehicle_id": "veh-porsche",
            "pickup_date": pickup,
            "return_date": ret,
            "payment_method": "Pay at Pickup",
        },
    ).json()
    booking_id = bk["id"]

    # Process Demo UPI payment
    pay_res = client.post(
        "/api/v1/payments",
        headers=cust_headers,
        json={
            "booking_id": booking_id,
            "payment_method": "Demo UPI",
            "upi_id": "aarav@okicici",
            "simulate_outcome": "success",
        },
    )
    assert pay_res.status_code == 201
    tx_ref = pay_res.json()["transaction_reference"]

    # Simulate Completed return inspection ready for digital receipt generation
    fake.db["bookings"][0]["status"] = "Completed"
    fake.db["bookings"][0]["pickup_inspection"] = {
        "odometer_km": 10000,
        "fuel_level": 90,
        "notes": "Clean",
        "damage_reported": False,
        "photos": {},
    }
    fake.db["bookings"][0]["return_inspection"] = {
        "odometer_km": 10150,
        "fuel_level": 90,
        "notes": "Returned clean",
        "damage_reported": False,
        "damage_severity": "None",
        "photos": {},
    }

    rcp_res = client.post(f"/api/v1/bookings/{booking_id}/receipt", headers=cust_headers)
    assert rcp_res.status_code == 201, rcp_res.text
    rcp = rcp_res.json()
    assert rcp["daily_rate"] == 12500.0
    assert rcp["rental_days"] == 2
    assert rcp["base_rental_fee"] == 25000.0
    assert rcp["tax_amount"] == 4500.0
    assert rcp["security_deposit_amount"] == 15000.0
    assert rcp["security_deposit_status"] == "Pending Release"
    assert rcp["payment_method"] == "Demo UPI"
    assert rcp["payment_status"] == "Successful"
    assert rcp["transaction_reference"] == tx_ref

    txt_res = client.get(
        f"/api/v1/bookings/{booking_id}/receipt/download?format=txt",
        headers=cust_headers,
    )
    assert txt_res.status_code == 200
    assert "GST (18%): INR 4,500.00" in txt_res.text
    assert "Payment Method: Demo UPI" in txt_res.text
    assert "Payment Status: Successful" in txt_res.text
    assert tx_ref in txt_res.text
    assert "Refundable): Pending Release" in txt_res.text
