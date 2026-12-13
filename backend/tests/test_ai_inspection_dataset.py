"""Verification tests for the FleetPass Inspection Image Dataset, ZIP archive, and OpenCV AI scenarios."""

import json
from pathlib import Path
import zipfile

from app.services import ai_inspection_service

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "testing" / "inspection_images"
DATASET_ZIP = REPO_ROOT / "testing" / "inspection_images_dataset.zip"


def test_inspection_dataset_structure_manifest_and_zip():
    assert DATASET_DIR.exists()
    assert (DATASET_DIR / "README.md").exists()
    manifest_path = DATASET_DIR / "manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest.get("scenarios", [])) >= 4

    for expected_sub in [
        "clean/front",
        "clean/rear",
        "clean/left",
        "clean/right",
        "damaged/scratches",
        "damaged/dents",
        "damaged/paint_scuffs",
        "damaged/bumper_damage",
        "pickup/front",
        "pickup/rear",
        "pickup/left",
        "pickup/right",
        "return/front",
        "return/rear",
        "return/left",
        "return/right",
    ]:
        files = list((DATASET_DIR / expected_sub).glob("*.jpg"))
        assert len(files) >= 1, f"Missing JPEG assets in {expected_sub}"

    assert DATASET_ZIP.exists() and DATASET_ZIP.stat().st_size > 100000
    with zipfile.ZipFile(DATASET_ZIP, "r") as zf:
        names = set(zf.namelist())
        assert "inspection_images/README.md" in names
        assert "inspection_images/manifest.json" in names
        assert any("damaged/scratches" in n for n in names)


def test_ai_dataset_clean_damaged_mismatch_and_lighting():
    # 1. Clean 4-side return
    clean_pairs = {
        side: (
            (DATASET_DIR / f"pickup/{side}/pickup_{side}_baseline.jpg").read_bytes(),
            (DATASET_DIR / f"return/{side}/return_{side}_clean.jpg").read_bytes(),
        )
        for side in ("front", "rear", "left", "right")
    }
    clean_report = ai_inspection_service.compare_raw_side_pairs(
        clean_pairs, booking_id="ds-clean", vehicle_id="veh-ds-1"
    )
    assert clean_report.mismatch_detected is False
    assert clean_report.overall_risk == "low"

    # 2. Damaged 4-side return (dent, bumper fracture, door scratch, paint scuff)
    damaged_pairs = {
        "front": (
            (DATASET_DIR / "pickup/front/pickup_front_baseline.jpg").read_bytes(),
            (DATASET_DIR / "return/front/return_front_dent.jpg").read_bytes(),
        ),
        "rear": (
            (DATASET_DIR / "pickup/rear/pickup_rear_baseline.jpg").read_bytes(),
            (DATASET_DIR / "return/rear/return_rear_bumper_damage.jpg").read_bytes(),
        ),
        "left": (
            (DATASET_DIR / "pickup/left/pickup_left_baseline.jpg").read_bytes(),
            (DATASET_DIR / "return/left/return_left_scratch.jpg").read_bytes(),
        ),
        "right": (
            (DATASET_DIR / "pickup/right/pickup_right_baseline.jpg").read_bytes(),
            (DATASET_DIR / "return/right/return_right_paint_scuff.jpg").read_bytes(),
        ),
    }
    dmg_report = ai_inspection_service.compare_raw_side_pairs(
        damaged_pairs, booking_id="ds-damaged", vehicle_id="veh-ds-2"
    )
    assert dmg_report.mismatch_detected is False
    assert dmg_report.requires_manual_review is True
    assert dmg_report.overall_risk in {"uncertain", "elevated"}
    for side_res in dmg_report.sides:
        assert len(side_res.bounding_boxes) >= 1, f"Expected damage box on {side_res.side}"

    # 3. Different vehicle photo mismatch error
    mismatch_pairs = {
        "front": (
            (DATASET_DIR / "pickup/front/pickup_front_baseline.jpg").read_bytes(),
            (DATASET_DIR / "return/front/return_front_wrong_vehicle_suv.jpg").read_bytes(),
        ),
        "rear": clean_pairs["rear"],
        "left": clean_pairs["left"],
        "right": clean_pairs["right"],
    }
    mismatch_report = ai_inspection_service.compare_raw_side_pairs(
        mismatch_pairs, booking_id="ds-mismatch", vehicle_id="veh-ds-3"
    )
    assert mismatch_report.mismatch_detected is True
    assert mismatch_report.mismatch_sides == ["front"]
    assert "Photo mismatch error" in mismatch_report.summary

    # 4. Lighting variation robustness + human-review safeguard (no wrong-car false positive)
    bright_pairs = {
        "front": (
            (DATASET_DIR / "pickup/front/pickup_front_baseline.jpg").read_bytes(),
            (DATASET_DIR / "return/front/return_front_bright_lighting.jpg").read_bytes(),
        ),
        "rear": clean_pairs["rear"],
        "left": clean_pairs["left"],
        "right": clean_pairs["right"],
    }
    bright_report = ai_inspection_service.compare_raw_side_pairs(
        bright_pairs, booking_id="ds-bright", vehicle_id="veh-ds-4"
    )
    assert bright_report.mismatch_detected is False

    # 5. Missing/unreadable photo edge case handled safely via uncertain status
    bad_report = ai_inspection_service.compare_raw_side_pairs(
        {"left": (b"not-an-image", clean_pairs["left"][1])},
        booking_id="ds-bad",
        vehicle_id="veh-ds-5",
    )
    bad_side = next(s for s in bad_report.sides if s.side == "left")
    assert bad_side.opencv_executed is False
    assert bad_side.risk_level == "uncertain"
    missing_side = next(s for s in bad_report.sides if s.side == "front")
    assert missing_side.opencv_executed is False
