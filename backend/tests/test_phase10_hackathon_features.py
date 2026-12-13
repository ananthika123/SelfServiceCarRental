"""Phase 10 tests: Driving licence, Digital unlock, OpenCV AI inspection, Parking/Readiness, Notifications & Deposit Release."""

from datetime import date, timedelta
from types import SimpleNamespace

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.core import security
from app.main import app
from app.services.ai_inspection_service import compare_raw_side_pairs
from app.services.event_service import event_service

client = TestClient(app)


class _SimpleTableMock:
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
        rows = self._db.setdefault(self._name, [])
        if self._mode == "select":
            return SimpleNamespace(
                data=[r for r in rows if all(r.get(k) == v for k, v in self._eq.items())]
            )
        if self._mode == "insert":
            new_row = {"id": f"{self._name[:3]}-{len(rows) + 1}", **self._payload}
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


class _FakeHackathonSupabase:
    def __init__(self, role="customer", user_id="cust-10"):
        self._role = role
        self._user_id = user_id
        self.db = {
            "profiles": [
                {"id": user_id, "email": f"{user_id}@example.com", "full_name": "Demo User", "role": role}
            ],
            "vehicles": [
                {
                    "id": "veh-10",
                    "name": "Polestar 2",
                    "daily_rate": 98.0,
                    "hub": "Terminal B · EV Zone 04",
                    "plate": "EVN-7731",
                    "status": "Available",
                    "is_available": True,
                }
            ],
            "bookings": [
                {
                    "id": "bk-10",
                    "booking_code": "BK-2026-1010",
                    "user_id": "cust-10",
                    "vehicle_id": "veh-10",
                    "days": 2,
                    "daily_rate": 98.0,
                    "pickup_date": date.today().isoformat(),
                    "return_date": (date.today() + timedelta(days=2)).isoformat(),
                    "pickup_hub": "Terminal B · EV Zone 04",
                    "status": "Reserved",
                    "pickup_code": "FP-1010",
                    "pickup_inspection": {"odometer_km": 9000, "fuel_level": 85},
                    "return_inspection": {"odometer_km": 9180, "fuel_level": 84, "damage_reported": False},
                }
            ],
            "receipts": [
                {
                    "id": "rcp-10",
                    "receipt_number": "RCP-2026-1010",
                    "booking_id": "bk-10",
                    "user_id": "cust-10",
                    "base_rental_fee": 196.0,
                    "distance_driven_km": 180,
                    "included_km": 400,
                    "extra_mileage_fee": 0.0,
                    "fuel_difference_pct": 1,
                    "refuel_fee": 0.0,
                    "damage_assessment_fee": 0.0,
                    "service_fee": 18.0,
                    "security_deposit_amount": 250.0,
                    "security_deposit_status": "Pending Release",
                    "total_amount": 214.0,
                    "payment_status": "Pending Settlement",
                    "review_status": "Pending Review",
                }
            ],
            "driving_licences": [],
            "digital_key_sessions": [],
            "maintenance_records": [],
            "parking_bays": [],
        }
        self.auth = SimpleNamespace(
            get_user=lambda _t: SimpleNamespace(
                user=SimpleNamespace(
                    id=self._user_id,
                    email=f"{self._user_id}@example.com",
                    user_metadata={"full_name": "Demo User", "role": self._role},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(_headers={})

    def table(self, name):
        return _SimpleTableMock(self.db, name)


def _make_png_bytes(draw_damage_patch: bool = False) -> bytes:
    img = np.full((240, 360, 3), 180, dtype=np.uint8)
    cv2.rectangle(img, (40, 60), (320, 190), (90, 110, 130), -1)
    if draw_damage_patch:
        cv2.rectangle(img, (130, 90), (240, 165), (15, 15, 220), -1)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_driving_licence_submission_masking_and_review(monkeypatch):
    fake = _FakeHackathonSupabase(role="customer", user_id="cust-10")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    headers = {"Authorization": "Bearer cust-jwt"}

    # Expired licence rejected
    expired = client.post(
        "/api/v1/licence/submit",
        headers=headers,
        json={
            "licence_number": "DL-99887766",
            "issuing_country": "US",
            "expiry_date": (date.today() - timedelta(days=2)).isoformat(),
        },
    )
    assert expired.status_code == 422

    # Valid submission gets masked & simulated verification
    ok = client.post(
        "/api/v1/licence/submit",
        headers=headers,
        json={
            "licence_number": "DL-99887766",
            "issuing_country": "US",
            "expiry_date": (date.today() + timedelta(days=365)).isoformat(),
            "simulate_instant_verify": True,
        },
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["masked_number"].endswith("7766")
    assert "9988" not in data["masked_number"]
    assert data["verification_mode"] == "simulated"
    assert data["verification_status"] == "verified_simulated"


def test_digital_unlock_single_use_failure_and_override(monkeypatch):
    fake = _FakeHackathonSupabase(role="customer", user_id="cust-10")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    headers = {"Authorization": "Bearer cust-jwt"}

    # 1. Request short-lived single-use unlock token
    req = client.post("/api/v1/digital-keys/bk-10/request", headers=headers)
    assert req.status_code == 200
    token_info = req.json()
    assert token_info["single_use"] is True
    assert token_info["adapter_mode"] == "simulated_smart_lock"
    raw_token = token_info["unlock_token"]

    # 2. Simulated unlock failure returns 502 & increments observability failure metric
    failed = client.post(
        "/api/v1/digital-keys/bk-10/unlock",
        headers=headers,
        json={"unlock_token": raw_token, "simulate_failure": True},
    )
    assert failed.status_code == 502
    metrics = client.get("/metrics").json()
    assert metrics["api"]["domain_failures"].get("digital_unlock", 0) >= 1

    # 3. Request fresh token and unlock once
    req2 = client.post("/api/v1/digital-keys/bk-10/request", headers=headers)
    assert req2.status_code == 200
    raw_token2 = req2.json()["unlock_token"]

    unlocked = client.post(
        "/api/v1/digital-keys/bk-10/unlock",
        headers=headers,
        json={"unlock_token": raw_token2, "simulate_failure": False},
    )
    assert unlocked.status_code == 200
    assert unlocked.json()["lock_status"] == "unlocked"

    # 4. Duplicate unlock request & replay with same single-use token are both rejected (409)
    replay = client.post(
        "/api/v1/digital-keys/bk-10/unlock",
        headers=headers,
        json={"unlock_token": raw_token2},
    )
    assert replay.status_code == 409
    assert client.post("/api/v1/digital-keys/bk-10/request", headers=headers).status_code == 409

    # 5. Customer cannot trigger manual override; fleet_manager can
    cust_ovr = client.post(
        "/api/v1/digital-keys/bk-10/override",
        headers=headers,
        json={"reason": "Customer at bay verified by phone"},
    )
    assert cust_ovr.status_code == 403

    fake._role = "fleet_manager"
    fake.db["profiles"][0]["role"] = "fleet_manager"
    fm_ovr = client.post(
        "/api/v1/digital-keys/bk-10/override",
        headers={"Authorization": "Bearer fm-jwt"},
        json={"reason": "Customer verified via video booth"},
    )
    assert fm_ovr.status_code == 200
    assert fm_ovr.json()["status"] == "manual_override"


def test_opencv_visual_difference_engine_and_human_review(monkeypatch):
    base_png = _make_png_bytes(draw_damage_patch=False)
    damaged_png = _make_png_bytes(draw_damage_patch=True)

    clean_report = compare_raw_side_pairs(
        {
            "front": (base_png, base_png),
            "rear": (base_png, base_png),
            "left": (base_png, base_png),
            "right": (base_png, base_png),
        },
        booking_id="bk-clean",
        vehicle_id="veh-10",
    )
    assert clean_report.overall_risk == "low"
    assert clean_report.requires_manual_review is False
    assert all(s.opencv_executed for s in clean_report.sides)

    diff_report = compare_raw_side_pairs(
        {
            "front": (base_png, damaged_png),
            "rear": (base_png, base_png),
            "left": (base_png, base_png),
            "right": (base_png, base_png),
        },
        booking_id="bk-diff",
        vehicle_id="veh-10",
    )
    assert diff_report.overall_risk == "elevated"
    assert diff_report.requires_manual_review is True
    assert diff_report.sides[0].anomaly_region_count >= 1
    assert "human review required" in diff_report.assessment_label.lower()

    # Orchestrator + human decision via API
    fake = _FakeHackathonSupabase(role="customer", user_id="cust-10")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    analyzed = client.post(
        "/api/v1/ai-inspections/bk-10/analyze",
        headers={"Authorization": "Bearer cust-jwt"},
    )
    assert analyzed.status_code == 200

    # Customer cannot record Fleet Manager AI decision
    forbidden = client.post(
        "/api/v1/ai-inspections/bk-10/decision",
        headers={"Authorization": "Bearer cust-jwt"},
        json={"decision": "approved_clean", "notes": "Looks good"},
    )
    assert forbidden.status_code == 403

    fake._role = "fleet_manager"
    fake.db["profiles"][0]["role"] = "fleet_manager"
    decided = client.post(
        "/api/v1/ai-inspections/bk-10/decision",
        headers={"Authorization": "Bearer fm-jwt"},
        json={"decision": "approved_clean", "notes": "Lighting glare confirmed safe"},
    )
    assert decided.status_code == 200
    assert decided.json()["human_decision"] == "approved_clean"


def test_fleet_readiness_deposit_release_and_event_idempotency(monkeypatch):
    fake = _FakeHackathonSupabase(role="fleet_manager", user_id="fm-1")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    fm_headers = {"Authorization": "Bearer fm-jwt"}

    # Readiness approval updates vehicle status cleanly
    ready = client.post(
        "/api/v1/vehicles/veh-10/readiness",
        headers=fm_headers,
        json={"decision": "mark_maintenance", "reason": "Bumper inspection pending"},
    )
    assert ready.status_code == 200
    assert ready.json()["status"] == "Maintenance"
    assert ready.json()["is_available"] is False

    # Deposit release initiation reports simulated payment mode
    fake._role = "customer"
    fake._user_id = "cust-10"
    fake.db["profiles"][0]["id"] = "cust-10"
    fake.db["profiles"][0]["role"] = "customer"
    dep = client.post(
        "/api/v1/receipts/rcp-10/initiate-deposit-release",
        headers={"Authorization": "Bearer cust-jwt"},
    )
    assert dep.status_code == 200
    assert dep.json()["payment_mode"] == "simulated"

    # Duplicate event idempotency guard
    sample_event = {"event_id": "evt-unique-100", "event_type": "BookingCreated", "payload": {}}
    assert event_service.dispatch_event(sample_event) is True
    assert event_service.dispatch_event(sample_event) is False


def test_ai_image_quality_check_and_admin_unlock_audit_access(monkeypatch):
    # Blurry / dark solid frame triggers unsuitable image quality gate
    blank_dark = np.full((240, 360, 3), 5, dtype=np.uint8)
    ok, dark_buf = cv2.imencode(".png", blank_dark)
    assert ok
    good_png = _make_png_bytes(draw_damage_patch=False)

    q_report = compare_raw_side_pairs(
        {"front": (good_png, dark_buf.tobytes())},
        booking_id="bk-qual",
        vehicle_id="veh-10",
    )
    front_side = next(s for s in q_report.sides if s.side == "front")
    assert front_side.quality_ok is False
    assert "Retake Recommended" in front_side.suspected_category
    assert q_report.requires_manual_review is True

    # Customer cannot access fleet/admin unlock audit logs (403); admin allowed (200)
    fake = _FakeHackathonSupabase(role="customer", user_id="cust-10")
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    denied = client.get(
        "/api/v1/digital-keys/audit/logs",
        headers={"Authorization": "Bearer cust-jwt"},
    )
    assert denied.status_code == 403

    fake._role = "admin"
    fake.db["profiles"][0]["role"] = "admin"
    allowed = client.get(
        "/api/v1/digital-keys/audit/logs",
        headers={"Authorization": "Bearer admin-jwt"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["adapter_mode"] == "simulated_smart_lock"
