"""Phase 6 tests: receipt generation, security deposit status, download, and admin review."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core import security
from app.main import app

client = TestClient(app)


class _ReceiptTableMock:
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

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        rows = self._db[self._name]
        if self._mode == "select":
            return SimpleNamespace(
                data=[r for r in rows if all(r.get(k) == v for k, v in self._eq.items())]
            )
        if self._mode == "insert":
            new_row = {"id": f"rcp-uuid-{len(rows) + 1}", **self._payload}
            rows.append(new_row)
            return SimpleNamespace(data=[new_row])
        if self._mode == "update":
            updated = []
            for r in rows:
                if all(r.get(k) == v for k, v in self._eq.items()):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeReceiptSupabase:
    def __init__(self, role="customer"):
        self._role = role
        self.db = {
            "profiles": [
                {"id": "cust-1", "email": "cust@example.com", "role": role}
            ],
            "bookings": [
                {
                    "id": "bk-1",
                    "booking_code": "BK-2026-2001",
                    "user_id": "cust-1",
                    "vehicle_id": "veh-1",
                    "days": 2,
                    "daily_rate": 100.0,
                    "pickup_date": "2026-12-10",
                    "return_date": "2026-12-12",
                    "pickup_hub": "Terminal A",
                    "status": "Completed",
                    "pickup_code": "FP-9921",
                    "pickup_inspection": {"odometer_km": 1000, "fuel_level": 90},
                    "return_inspection": {
                        "odometer_km": 1200,
                        "fuel_level": 88,
                        "damage_reported": True,
                        "damage_severity": "Minor",
                    },
                }
            ],
            "receipts": [],
        }
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id="cust-1",
                    email="cust@example.com",
                    user_metadata={"role": role, "full_name": "Alex Morgan"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _ReceiptTableMock(self.db, name)


def test_receipt_generation_download_and_admin_deposit_release(monkeypatch):
    fake = _FakeReceiptSupabase(role="customer")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )
    headers = {"Authorization": "Bearer cust-jwt"}

    gen = client.post("/api/v1/bookings/bk-1/receipt", headers=headers)
    assert gen.status_code == 201
    receipt = gen.json()
    assert receipt["receipt_number"] == "RCP-2026-2001"
    # Damage charge is 0.0 until authorized by admin review
    assert receipt["damage_assessment_fee"] == 0.0
    assert receipt["security_deposit_status"] == "Hold Pending Review"
    assert receipt["service_fee"] == 199.0
    assert receipt["total_amount"] == 399.0  # 200 + 199
    assert receipt["rental_days"] == 2
    assert receipt["daily_rate"] == 100.0

    # Download TXT format
    dl_txt = client.get(
        "/api/v1/bookings/bk-1/receipt/download?format=txt",
        headers=headers,
    )
    assert dl_txt.status_code == 200
    assert "attachment;" in dl_txt.headers["content-disposition"]
    assert "RCP-2026-2001" in dl_txt.text
    assert "Rental Duration: 2 day(s)" in dl_txt.text

    # Customer cannot approve/release deposit
    forbidden = client.patch(
        f"/api/v1/receipts/{receipt['id']}/review",
        headers=headers,
        json={"review_status": "Approved"},
    )
    assert forbidden.status_code == 403

    # Switch role to admin, authorize $125 damage charge, then release
    fake._role = "admin"
    fake.db["profiles"][0]["role"] = "admin"
    with_damage = client.patch(
        f"/api/v1/receipts/{receipt['id']}/review",
        headers={"Authorization": "Bearer admin-jwt"},
        json={"review_status": "Resolved", "damage_charge": 125.0},
    )
    assert with_damage.status_code == 200
    assert with_damage.json()["damage_assessment_fee"] == 125.0
    assert with_damage.json()["total_amount"] == 524.0
    assert with_damage.json()["security_deposit_status"] == "Partially Retained"

    approved = client.patch(
        f"/api/v1/receipts/{receipt['id']}/review",
        headers={"Authorization": "Bearer admin-jwt"},
        json={"review_status": "Resolved", "damage_charge": 0.0},
    )
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "Resolved"
    assert approved.json()["security_deposit_status"] == "Released"


def test_clean_return_receipt_uses_pending_release_defaults(monkeypatch):
    fake = _FakeReceiptSupabase(role="customer")
    fake.db["bookings"][0]["return_inspection"] = {
        "odometer_km": 1150,
        "fuel_level": 90,
        "damage_reported": False,
    }
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )
    headers = {"Authorization": "Bearer cust-jwt"}

    gen = client.post("/api/v1/bookings/bk-1/receipt", headers=headers)
    assert gen.status_code == 201
    receipt = gen.json()
    assert receipt["security_deposit_status"] == "Pending Release"
    assert receipt["payment_status"] == "Pending Settlement"
    assert receipt["review_status"] == "Pending Review"
    assert receipt["damage_assessment_fee"] == 0.0
