"""Phase 5 tests: photo uploads to Storage, 4-side validation, pickup & return inspections."""

from types import SimpleNamespace

import cv2
from fastapi.testclient import TestClient
import numpy as np

from app.core import security
from app.core.config import Settings
from app.main import app
from app.services import ai_inspection_service, event_service as event_mod, mongo_service as mongo_mod, storage_service

client = TestClient(app)


class _InspectionTableMock:
    def __init__(self, db, name):
        self._db = db
        self._name = name
        self._mode = "select"
        self._payload = None
        self._eq = {}

    def select(self, *_args):
        self._mode = "select"
        return self

    def update(self, payload):
        self._mode = "update"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._eq[col] = val
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        rows = self._db[self._name]
        if self._mode == "select":
            return SimpleNamespace(
                data=[r for r in rows if all(r.get(k) == v for k, v in self._eq.items())]
            )
        if self._mode == "update":
            updated = []
            for r in rows:
                if all(r.get(k) == v for k, v in self._eq.items()):
                    r.update(self._payload)
                    updated.append(r)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeStorageBucket:
    def __init__(self, uploaded, fail_upload=False):
        self._uploaded = uploaded
        self._fail_upload = fail_upload

    def upload(self, path, file, file_options):
        if self._fail_upload:
            raise RuntimeError("Storage bucket offline")
        self._uploaded.append(
            {"path": path, "bytes": bytes(file), "size": len(file), "options": file_options}
        )
        return {"path": path}

    def download(self, path):
        for item in self._uploaded:
            if item["path"] == path:
                return item["bytes"]
        return None

    def create_signed_url(self, path, _expires):
        return {"signed_url": f"https://storage.local/signed/{path}"}

    def list(self, prefix=""):
        prefix = prefix.rstrip("/") + "/"
        out = []
        for item in self._uploaded:
            p = item["path"]
            if p.startswith(prefix):
                out.append({"name": p[len(prefix):], "updated_at": "2026-12-12T10:00:00Z"})
        return out

    def remove(self, paths):
        remove_set = set(paths)
        self._uploaded[:] = [item for item in self._uploaded if item["path"] not in remove_set]
        return []


class _FakeInspectionSupabase:
    def __init__(self):
        self.uploaded = []
        self.fail_upload = False
        self.current_user = {"id": "cust-1", "email": "cust@example.com", "full_name": "Alex Morgan", "role": "customer"}
        self.db = {
            "profiles": [
                {
                    "id": "cust-1",
                    "email": "cust@example.com",
                    "full_name": "Alex Morgan",
                    "role": "customer",
                },
                {
                    "id": "cust-2",
                    "email": "other@example.com",
                    "full_name": "Other Driver",
                    "role": "customer",
                },
                {
                    "id": "adm-1",
                    "email": "ops@example.com",
                    "full_name": "Fleet Admin",
                    "role": "admin",
                },
            ],
            "vehicles": [
                {
                    "id": "veh-1",
                    "name": "BMW 330i",
                    "daily_rate": 100.0,
                    "hub": "Terminal A",
                    "status": "Booked",
                    "odometer_km": 10000,
                    "fuel_level": 90,
                }
            ],
            "bookings": [
                {
                    "id": "bk-1",
                    "booking_code": "BK-2026-1001",
                    "user_id": "cust-1",
                    "vehicle_id": "veh-1",
                    "customer_name": "Alex Morgan",
                    "customer_email": "cust@example.com",
                    "pickup_date": "2026-12-10",
                    "return_date": "2026-12-12",
                    "days": 2,
                    "daily_rate": 100.0,
                    "pickup_hub": "Terminal A",
                    "status": "Reserved",
                    "pickup_code": "FP-4411",
                    "pickup_inspection": None,
                    "return_inspection": None,
                }
            ],
        }
        self.auth = SimpleNamespace(
            get_user=lambda token: SimpleNamespace(
                user=SimpleNamespace(
                    id="cust-2" if token == "other-jwt" else ("adm-1" if token == "admin-jwt" else "cust-1"),
                    email="other@example.com" if token == "other-jwt" else ("ops@example.com" if token == "admin-jwt" else "cust@example.com"),
                    user_metadata={"full_name": "Alex Morgan", "role": "customer"},
                )
            )
        )
        self.postgrest = SimpleNamespace(auth=lambda _t: None)
        self.storage = SimpleNamespace(
            _headers={},
            list_buckets=lambda: [SimpleNamespace(name="inspection-photos")],
            from_=lambda _bucket: _FakeStorageBucket(self.uploaded, fail_upload=self.fail_upload),
        )

    def table(self, name):
        return _InspectionTableMock(self.db, name)


def _valid_jpeg_bytes(color=(160, 175, 190)) -> bytes:
    img = np.full((180, 240, 3), color, dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (200, 140), (70, 80, 95), 3)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _sample_photos():
    return {
        side: {
            "side": side,
            "bucket": "inspection-photos",
            "path": f"cust-1/bk-1/{side}.jpg",
            "signed_url": f"https://storage.local/signed/{side}.jpg",
            "filename": f"{side}.jpg",
        }
        for side in ("front", "rear", "left", "right")
    }


def test_upload_photo_and_inspection_workflow(monkeypatch):
    fake = _FakeInspectionSupabase()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(
        security, "get_authenticated_supabase_client", lambda _t: fake
    )
    headers = {"Authorization": "Bearer cust-jwt"}

    valid_jpg = _valid_jpeg_bytes()

    # Upload rejected for unknown booking
    unknown_bk = client.post(
        "/api/v1/bookings/non-existent-id/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "front"},
        files={"file": ("front.jpg", valid_jpg, "image/jpeg")},
    )
    assert unknown_bk.status_code == 404

    # Spoofed/corrupted file with .jpg extension rejected with 415
    corrupted_jpg = client.post(
        "/api/v1/bookings/bk-1/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "front"},
        files={"file": ("spoofed.jpg", b"not-a-real-jpeg-image", "image/jpeg")},
    )
    assert corrupted_jpg.status_code == 415

    # Empty file rejected with 400
    empty_file = client.post(
        "/api/v1/bookings/bk-1/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "front"},
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert empty_file.status_code == 400

    # Upload with `back` alias normalizes to `rear` and records structured metadata
    upload_res = client.post(
        "/api/v1/bookings/bk-1/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "back"},
        files={"file": ("rear.jpg", valid_jpg, "image/jpeg")},
    )
    assert upload_res.status_code == 200
    up_json = upload_res.json()
    assert up_json["side"] == "rear"
    assert "/vehicle-inspections/bk-1/pickup/rear-" in up_json["path"]
    assert up_json["booking_id"] == "bk-1"
    assert up_json["vehicle_id"] == "veh-1"
    assert up_json["customer_id"] == "cust-1"
    assert up_json["inspection_type"] == "pickup"
    assert up_json["upload_status"] == "uploaded"
    assert len(fake.uploaded) == 1

    # GET restores uploaded draft photos cleanly even if in-memory draft cache was cleared (restart/refresh)
    storage_service._UPLOADED_DRAFTS.clear()
    restored = client.get(
        "/api/v1/bookings/bk-1/inspections/photos?stage=pickup",
        headers=headers,
    )
    assert restored.status_code == 200
    assert restored.json()["uploaded_count"] == 1
    assert "rear" in restored.json()["photos"]
    assert restored.json()["photos"]["rear"]["signed_url"].startswith("https://storage.local/signed/")

    # DELETE removes draft photo from Storage even when in-memory cache is empty
    storage_service._UPLOADED_DRAFTS.clear()
    deleted = client.delete(
        "/api/v1/bookings/bk-1/inspections/photos/rear?stage=pickup",
        headers=headers,
    )
    assert deleted.status_code == 200
    restored_after = client.get(
        "/api/v1/bookings/bk-1/inspections/photos?stage=pickup",
        headers=headers,
    )
    assert restored_after.json()["uploaded_count"] == 0
    assert len(fake.uploaded) == 0

    # Oversize image (> 10 MB) rejected with 413
    too_big = client.post(
        "/api/v1/bookings/bk-1/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "front"},
        files={"file": ("huge.jpg", b"x" * (10 * 1024 * 1024 + 5), "image/jpeg")},
    )
    assert too_big.status_code == 413

    # Non-image rejected
    bad_file = client.post(
        "/api/v1/bookings/bk-1/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "front"},
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_file.status_code == 415

    # Missing side rejected
    incomplete_pickup = client.post(
        "/api/v1/bookings/bk-1/pickup-inspection",
        headers=headers,
        json={
            "odometer_km": 10000,
            "fuel_level": 90,
            "photos": {"front": _sample_photos()["front"]},
        },
    )
    assert incomplete_pickup.status_code == 422

    # Valid pickup inspection transitions Reserved -> Active
    pickup_res = client.post(
        "/api/v1/bookings/bk-1/pickup-inspection",
        headers=headers,
        json={
            "odometer_km": 10000,
            "fuel_level": 90,
            "notes": "Clean pickup",
            "damage_reported": False,
            "photos": _sample_photos(),
        },
    )
    assert pickup_res.status_code == 200
    assert pickup_res.json()["status"] == "Active"

    # Return odometer below pickup rejected
    bad_odo = client.post(
        "/api/v1/bookings/bk-1/return-inspection",
        headers=headers,
        json={
            "odometer_km": 9950,
            "fuel_level": 80,
            "photos": _sample_photos(),
        },
    )
    assert bad_odo.status_code == 422

    # Valid return inspection computes distance, fuel drop, extra km & total
    # Damage is reported to test that NO unreviewed auto-damage fee is charged
    return_res = client.post(
        "/api/v1/bookings/bk-1/return-inspection",
        headers=headers,
        json={
            "odometer_km": 10500,  # 500 km driven vs 400 included -> 100 extra km * 12.0 = ₹1,200
            "fuel_level": 80,  # 10% drop > 5% -> 10 * 45.0 = ₹450
            "notes": "Small scratch on rear bumper",
            "damage_reported": True,
            "damage_severity": "Minor",
            "photos": _sample_photos(),
        },
    )
    assert return_res.status_code == 200
    body = return_res.json()
    assert body["status"] == "Completed"
    assert body["comparison"]["ai_comparison_configured"] is False
    assert "Pending Manual Review" in body["comparison"]["comparison_status"]
    assert body["charges"]["damage_assessment_fee"] == 0.0
    assert body["charges"]["extra_mileage_fee"] == 1200.0
    assert body["charges"]["refuel_fee"] == 450.0
    assert body["charges"]["service_fee"] == 199.0
    assert body["charges"]["total_amount"] == 2049.0  # 200 + 1200 + 450 + 199

    # Duplicate pickup & duplicate return transitions are cleanly blocked (409)
    dup_pickup = client.post(
        "/api/v1/bookings/bk-1/pickup-inspection",
        headers=headers,
        json={"odometer_km": 10000, "fuel_level": 90, "photos": _sample_photos()},
    )
    assert dup_pickup.status_code == 400

    dup_return = client.post(
        "/api/v1/bookings/bk-1/return-inspection",
        headers=headers,
        json={"odometer_km": 10500, "fuel_level": 80, "photos": _sample_photos()},
    )
    assert dup_return.status_code == 409
    assert "already been completed" in dup_return.json()["detail"].lower()

    # Failed storage upload returns 503 cleanly instead of silent success
    fake.db["bookings"].append(
        {
            **fake.db["bookings"][0],
            "id": "bk-fail-up",
            "booking_code": "BK-2026-1099",
            "status": "Reserved",
            "pickup_inspection": None,
            "return_inspection": None,
        }
    )
    fake.fail_upload = True
    failed_up = client.post(
        "/api/v1/bookings/bk-fail-up/inspections/photos",
        headers=headers,
        data={"stage": "pickup", "side": "front"},
        files={"file": ("front.jpg", valid_jpg, "image/jpeg")},
    )
    assert failed_up.status_code == 503


def test_real_car_images_end_to_end_ai_mongo_rabbit_and_role_access(monkeypatch):
    from pathlib import Path

    car_img_path = Path(__file__).resolve().parents[2] / "frontend" / "public" / "vehicles" / "sedan-silver.jpg"
    clean_bytes = car_img_path.read_bytes()
    car_mat = cv2.imdecode(np.frombuffer(clean_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert car_mat is not None
    h, w = car_mat.shape[:2]

    # Simulate realistic scratch on left door & dent on rear bumper
    damaged_left = car_mat.copy()
    cv2.line(damaged_left, (int(w * 0.35), int(h * 0.52)), (int(w * 0.62), int(h * 0.56)), (240, 240, 240), 5)
    cv2.line(damaged_left, (int(w * 0.35), int(h * 0.52) + 4), (int(w * 0.62), int(h * 0.56) + 4), (40, 40, 40), 4)
    ok_l, scratch_buf = cv2.imencode(".jpg", damaged_left)
    assert ok_l

    damaged_rear = car_mat.copy()
    cv2.ellipse(damaged_rear, (int(w * 0.50), int(h * 0.76)), (int(w * 0.09), int(h * 0.06)), 0, 0, 360, (35, 30, 30), -1)
    ok_r, bumper_buf = cv2.imencode(".jpg", damaged_rear)
    assert ok_r

    fake = _FakeInspectionSupabase()
    storage_service._UPLOADED_DRAFTS.clear()
    ai_inspection_service._REPORTS_BY_BOOKING.clear()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)

    # Track MongoDB writes and restores without needing external network in unit tests
    mongo_store = {"damage_comparisons": [], "inspection_audit_logs": [], "inspection_reports": [], "vehicle_photos": []}

    class _Col:
        def __init__(self, name):
            self.name = name

        def create_index(self, *_a, **_k):
            return "idx"

        def insert_one(self, doc):
            mongo_store[self.name].append(dict(doc))
            return SimpleNamespace(inserted_id=f"{self.name}-{len(mongo_store[self.name])}")

        def update_one(self, filt, upd, upsert=False):
            for row in mongo_store[self.name]:
                if all(row.get(k) == v for k, v in filt.items()):
                    row.update(upd.get("$set", {}))
                    return
            if upsert:
                mongo_store[self.name].append(dict(upd.get("$set", {})))

        def find_one(self, filt, *_a, **_k):
            matches = [r for r in mongo_store[self.name] if all(r.get(k) == v for k, v in filt.items())]
            return dict(matches[-1]) if matches else None

        def find(self, *_a, **_k):
            rows = [dict(r) for r in mongo_store[self.name]]
            return SimpleNamespace(sort=lambda *_a, **_k: SimpleNamespace(limit=lambda n: rows[:n]))

    class _FakeDb:
        def __getitem__(self, name):
            return _Col(name)

        def command(self, _c):
            return {"ok": 1.0}

    monkeypatch.setattr(mongo_mod, "get_settings", lambda: Settings(mongodb_uri="mongodb://mock", mongodb_db="fleetpass"))
    monkeypatch.setattr(mongo_mod.mongo_service, "_get_db", lambda: _FakeDb())

    published_events = []
    monkeypatch.setattr(event_mod.event_service, "publish", lambda et, pl, **_k: published_events.append((et, pl)) or {"event_type": et})

    cust_headers = {"Authorization": "Bearer cust-jwt"}
    other_headers = {"Authorization": "Bearer other-jwt"}
    admin_headers = {"Authorization": "Bearer admin-jwt"}

    # 1. Customer uploads 4 real pickup photos & completes pickup inspection
    pickup_refs = {}
    for side in ("front", "rear", "left", "right"):
        up = client.post(
            "/api/v1/bookings/bk-1/inspections/photos",
            headers=cust_headers,
            data={"stage": "pickup", "side": side},
            files={"file": (f"pickup-{side}.jpg", clean_bytes, "image/jpeg")},
        )
        assert up.status_code == 200
        pickup_refs[side] = up.json()

    # Return inspection blocked before pickup completion
    early_ret = client.post(
        "/api/v1/bookings/bk-1/return-inspection",
        headers=cust_headers,
        json={"odometer_km": 10050, "fuel_level": 88, "photos": pickup_refs},
    )
    assert early_ret.status_code == 400

    # Other customer blocked from uploading or reading bk-1
    assert client.get("/api/v1/bookings/bk-1/inspections/photos?stage=pickup", headers=other_headers).status_code == 404

    p_done = client.post(
        "/api/v1/bookings/bk-1/pickup-inspection",
        headers=cust_headers,
        json={"odometer_km": 10000, "fuel_level": 90, "notes": "Clean studio pickup", "photos": pickup_refs},
    )
    assert p_done.status_code == 200
    assert p_done.json()["status"] == "Active"

    # 2. Customer uploads 4 return photos (scratch on left, bumper dent on rear)
    return_payloads = {
        "front": clean_bytes,
        "rear": bumper_buf.tobytes(),
        "left": scratch_buf.tobytes(),
        "right": clean_bytes,
    }
    return_refs = {}
    for side, img_bytes in return_payloads.items():
        up = client.post(
            "/api/v1/bookings/bk-1/inspections/photos",
            headers=cust_headers,
            data={"stage": "return", "side": side},
            files={"file": (f"return-{side}.jpg", img_bytes, "image/jpeg")},
        )
        assert up.status_code == 200
        return_refs[side] = up.json()

    r_done = client.post(
        "/api/v1/bookings/bk-1/return-inspection",
        headers=cust_headers,
        json={
            "odometer_km": 10180,
            "fuel_level": 86,
            "notes": "Minor scratch and bumper mark",
            "damage_reported": True,
            "damage_severity": "Minor",
            "photos": return_refs,
        },
    )
    assert r_done.status_code == 200
    assert r_done.json()["status"] == "Completed"
    assert r_done.json()["comparison"]["ai_comparison_configured"] is True

    # 3. Verify AI report, bounding boxes, MongoDB persistence & RabbitMQ event emission
    ai_res = client.get("/api/v1/ai-inspections/bk-1", headers=cust_headers)
    assert ai_res.status_code == 200
    report = ai_res.json()
    assert report["persisted_to_mongodb"] is True
    assert report["requires_manual_review"] is True
    sides_map = {s["side"]: s for s in report["sides"]}
    assert sides_map["front"]["risk_level"] == "low"
    assert sides_map["left"]["suspected_category"] == "Possible Scratch / Scrape"
    assert len(sides_map["left"]["bounding_boxes"]) >= 1
    assert sides_map["left"]["pickup_photo_url"].startswith("https://storage.local/signed/")
    assert sides_map["rear"]["suspected_category"] == "Possible Bumper / Lower Panel Damage"
    assert len(sides_map["rear"]["bounding_boxes"]) >= 1

    # Verify RabbitMQ domain events emitted
    emitted_names = [e[0] for e in published_events]
    assert "inspection.pickup_submitted" in emitted_names
    assert "inspection.return_submitted" in emitted_names
    assert "damage.detected" in emitted_names
    assert "vehicle.returned" in emitted_names
    assert "DamageReviewRequired" in emitted_names

    # Verify MongoDB hydration after clearing in-memory cache + Admin access + Customer RBAC
    ai_inspection_service._REPORTS_BY_BOOKING.clear()
    admin_ai = client.get("/api/v1/ai-inspections/bk-1", headers=admin_headers)
    assert admin_ai.status_code == 200
    assert admin_ai.json()["report_id"] == report["report_id"]

    # Customer cannot view other customer's report or post admin decision
    assert client.get("/api/v1/ai-inspections/bk-1", headers=other_headers).status_code == 404
    assert client.post(
        "/api/v1/ai-inspections/bk-1/decision",
        headers=cust_headers,
        json={"decision": "confirmed_damage", "notes": "Trying self-review"},
    ).status_code == 403

    dec = client.post(
        "/api/v1/ai-inspections/bk-1/decision",
        headers=admin_headers,
        json={"decision": "confirmed_damage", "notes": "Confirmed left door scratch"},
    )
    assert dec.status_code == 200
    assert dec.json()["human_decision"] == "confirmed_damage"
    assert mongo_store["damage_comparisons"][-1]["human_decision"] == "confirmed_damage"


def test_different_car_photo_mismatch_detected_on_verify_side_and_report(monkeypatch):
    from pathlib import Path

    vehicles_dir = Path(__file__).resolve().parents[2] / "frontend" / "public" / "vehicles"
    sedan_bytes = (vehicles_dir / "sedan-silver.jpg").read_bytes()
    suv_bytes = (vehicles_dir / "suv-navy.jpg").read_bytes()

    fake = _FakeInspectionSupabase()
    storage_service._UPLOADED_DRAFTS.clear()
    ai_inspection_service._REPORTS_BY_BOOKING.clear()
    monkeypatch.setattr(security, "get_supabase_client", lambda: fake)
    monkeypatch.setattr(security, "get_authenticated_supabase_client", lambda _t: fake)
    monkeypatch.setattr(mongo_mod, "get_settings", lambda: Settings(mongodb_uri=""))
    monkeypatch.setattr(event_mod, "get_settings", lambda: Settings(rabbitmq_url=""))

    cust_headers = {"Authorization": "Bearer cust-jwt"}
    pickup_refs = {}
    for side in ("front", "rear", "left", "right"):
        up = client.post(
            "/api/v1/bookings/bk-1/inspections/photos",
            headers=cust_headers,
            data={"stage": "pickup", "side": side},
            files={"file": (f"pickup-{side}.jpg", sedan_bytes, "image/jpeg")},
        )
        assert up.status_code == 200
        pickup_refs[side] = up.json()

    assert (
        client.post(
            "/api/v1/bookings/bk-1/pickup-inspection",
            headers=cust_headers,
            json={"odometer_km": 10000, "fuel_level": 90, "photos": pickup_refs},
        ).status_code
        == 200
    )

    # Matching car photo passes instant side verification
    ok_side = client.post(
        "/api/v1/ai-inspections/bk-1/verify-side",
        headers=cust_headers,
        data={"side": "front"},
        files={"file": ("return-front.jpg", sedan_bytes, "image/jpeg")},
    )
    assert ok_side.status_code == 200
    assert ok_side.json()["mismatch_detected"] is False

    # Completely different car photo triggers explicit mismatch_detected error
    bad_side = client.post(
        "/api/v1/ai-inspections/bk-1/verify-side",
        headers=cust_headers,
        data={"side": "front"},
        files={"file": ("wrong-car.jpg", suv_bytes, "image/jpeg")},
    )
    assert bad_side.status_code == 200
    bad_json = bad_side.json()
    assert bad_json["mismatch_detected"] is True
    assert bad_json["risk_level"] == "elevated"
    assert "Photo Mismatch" in bad_json["suspected_category"]

    # Full comparison report also flags mismatch_detected & mismatch_sides
    direct_report = ai_inspection_service.compare_raw_side_pairs(
        {
            "front": (sedan_bytes, suv_bytes),
            "rear": (sedan_bytes, sedan_bytes),
            "left": (sedan_bytes, sedan_bytes),
            "right": (sedan_bytes, sedan_bytes),
        },
        booking_id="bk-1",
        vehicle_id="veh-1",
    )
    assert direct_report.mismatch_detected is True
    assert direct_report.mismatch_sides == ["front"]
    assert "Photo mismatch error" in direct_report.summary
