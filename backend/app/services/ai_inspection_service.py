"""Extensible OpenCV Visual Difference Inspection Assistant & Workflow Orchestrator."""

from abc import ABC, abstractmethod
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
from threading import Lock
import uuid

import cv2
import httpx
import numpy as np
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.observability import metrics_collector
from app.core.security import AuthenticatedContext
from app.schemas.ai_inspection import (
    AiComparisonReportResponse,
    AiDecisionRequest,
    SideComparisonResult,
)
from app.services.booking_service import get_booking
from app.services.event_service import event_service
from app.services.mongo_service import mongo_service
from app.services.storage_service import refresh_photo_references

logger = logging.getLogger("fleetpass.ai_inspection")

_REPORT_LOCK = Lock()
_REPORTS_BY_BOOKING: dict[str, AiComparisonReportResponse] = {}
_AI_AUDIT_LOGS: deque[dict] = deque(maxlen=200)

DIFF_AREA_MISMATCH_PCT = 20.0
DIFF_AREA_ELEVATED_PCT = 4.5
DIFF_AREA_UNCERTAIN_PCT = 1.2
LOW_CONFIDENCE_THRESHOLD = 0.72
STANDARD_SIZE = (480, 320)


class VisionComparisonProvider(ABC):
    """Extensible interface for computer-vision comparison backends."""

    engine_name: str

    @abstractmethod
    def compare_bytes(self, side: str, pickup_bytes: bytes, return_bytes: bytes) -> SideComparisonResult:
        """Compare pickup and return image bytes for one vehicle side."""


class OpenCvVisualDiffProvider(VisionComparisonProvider):
    """OpenCV CLAHE-normalized + ORB-aligned absdiff + contour analyzer for vehicle comparison."""

    engine_name = "OpenCV Visual Difference Engine (v2)"

    @staticmethod
    def _check_quality(img: np.ndarray, label: str) -> str | None:
        h, w = img.shape[:2]
        if h < 120 or w < 160:
            return f"{label} photo resolution is too low ({w}x{h}) for reliable inspection."
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        mean_luma = float(np.mean(gray))
        if mean_luma < 12.0:
            return f"{label} photo is too dark to inspect vehicle surface details."
        if mean_luma > 246.0:
            return f"{label} photo is overexposed; please retake in balanced lighting."
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if sharpness < 6.0:
            return f"{label} photo appears too blurry or featureless; please retake a sharp photo."
        return None

    @staticmethod
    def _align_return_to_pickup(img_a: np.ndarray, img_b: np.ndarray) -> np.ndarray:
        """Best-effort ORB perspective alignment to compensate for slight camera shift."""
        try:
            gray_a = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY)
            gray_b = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY)
            orb = cv2.ORB_create(350)
            kp1, des1 = orb.detectAndCompute(gray_a, None)
            kp2, des2 = orb.detectAndCompute(gray_b, None)
            if des1 is None or des2 is None or len(kp1) < 15 or len(kp2) < 15:
                return img_b
            matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
            matches = sorted(matcher.match(des1, des2), key=lambda m: m.distance)
            good = [m for m in matches[:40] if m.distance < 48]
            if len(good) < 12:
                return img_b
            src_pts = np.float32([kp2[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            dst_pts = np.float32([kp1[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            homography, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 4.0)
            if homography is None or mask is None or int(np.sum(mask)) < 10:
                return img_b
            return cv2.warpPerspective(
                img_b,
                homography,
                (img_a.shape[1], img_a.shape[0]),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            )
        except Exception:
            return img_b

    @staticmethod
    def _has_clear_damage_region(boxes: list[dict[str, int]]) -> bool:
        """Detect localized scratches or distinct dents even when total frame % is small."""
        for b in boxes:
            ratio = b["w"] / max(1, b["h"])
            length = max(b["w"], b["h"])
            area = b["w"] * b["h"]
            if (ratio >= 3.2 or ratio <= 0.31) and length >= 22:
                return True
            if area >= 400:
                return True
        return False

    @staticmethod
    def _classify_category(
        boxes: list[dict[str, int]],
        diff_area_pct: float,
        box_hue_delta: float,
        *,
        clear_damage_region: bool,
    ) -> str:
        if not clear_damage_region and diff_area_pct < DIFF_AREA_UNCERTAIN_PCT and len(boxes) < 3:
            return "None Detected"
        if diff_area_pct >= DIFF_AREA_MISMATCH_PCT:
            return "Photo Mismatch — Different Vehicle or Angle Detected"
        if box_hue_delta >= 18.0 and boxes:
            return "Possible Paint Scuff / Mark"
        lower_bumper = any((b["y"] + b["h"] / 2.0) > (STANDARD_SIZE[1] * 0.65) for b in boxes)
        if lower_bumper and any(b["h"] >= 10 and b["w"] * b["h"] >= 300 for b in boxes):
            return "Possible Bumper / Lower Panel Damage"
        for box in boxes:
            ratio = box["w"] / max(1, box["h"])
            if (ratio >= 3.2 or ratio <= 0.31) and max(box["w"], box["h"]) >= 20:
                return "Possible Scratch / Scrape"
        if boxes:
            return "Possible Dent / Surface Mark"
        return "Surface / Lighting Change"

    def compare_bytes(
        self, side: str, pickup_bytes: bytes, return_bytes: bytes
    ) -> SideComparisonResult:
        arr_a = np.frombuffer(pickup_bytes, dtype=np.uint8)
        arr_b = np.frombuffer(return_bytes, dtype=np.uint8)
        img_a = cv2.imdecode(arr_a, cv2.IMREAD_COLOR)
        img_b = cv2.imdecode(arr_b, cv2.IMREAD_COLOR)

        if img_a is None or img_b is None:
            return SideComparisonResult(
                side=side,
                opencv_executed=False,
                quality_ok=False,
                quality_issue="Unreadable or corrupted image file.",
                suspected_category="Unsuitable Image Quality",
                confidence=0.35,
                risk_level="uncertain",
                diagnostic="Could not decode one or both image buffers; manual review required.",
            )

        q_err = self._check_quality(img_a, "Pickup") or self._check_quality(img_b, "Return")
        if q_err:
            return SideComparisonResult(
                side=side,
                opencv_executed=True,
                quality_ok=False,
                quality_issue=q_err,
                suspected_category="Retake Recommended (Low Quality)",
                confidence=0.40,
                risk_level="uncertain",
                diagnostic=f"{q_err} Please request a clearer photo or perform manual review.",
            )

        resized_a = cv2.resize(img_a, STANDARD_SIZE, interpolation=cv2.INTER_AREA)
        resized_b_raw = cv2.resize(img_b, STANDARD_SIZE, interpolation=cv2.INTER_AREA)
        resized_b = self._align_return_to_pickup(resized_a, resized_b_raw)

        # Normalize local exposure via CLAHE + match global mean/std brightness to resist daylight shift
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        lab_a = cv2.cvtColor(resized_a, cv2.COLOR_BGR2LAB)
        lab_b = cv2.cvtColor(resized_b, cv2.COLOR_BGR2LAB)
        clahe_a = clahe.apply(lab_a[:, :, 0]).astype(np.float32)
        clahe_b = clahe.apply(lab_b[:, :, 0]).astype(np.float32)
        std_b = float(np.std(clahe_b)) or 1.0
        norm_b = np.clip(
            (clahe_b - float(np.mean(clahe_b))) * (float(np.std(clahe_a)) / std_b)
            + float(np.mean(clahe_a)),
            0,
            255,
        ).astype(np.uint8)
        l_a = cv2.GaussianBlur(clahe_a.astype(np.uint8), (5, 5), 0)
        l_b = cv2.GaussianBlur(norm_b, (5, 5), 0)
        l_diff = cv2.absdiff(l_a, l_b)
        chroma_a_diff = cv2.absdiff(lab_a[:, :, 1], lab_b[:, :, 1])
        chroma_b_diff = cv2.absdiff(lab_a[:, :, 2], lab_b[:, :, 2])
        chroma_diff = cv2.GaussianBlur(cv2.max(chroma_a_diff, chroma_b_diff), (5, 5), 0)

        hsv_a = cv2.cvtColor(resized_a, cv2.COLOR_BGR2HSV)
        hsv_b = cv2.cvtColor(resized_b, cv2.COLOR_BGR2HSV)
        raw_hue_diff = cv2.absdiff(hsv_a[:, :, 0], hsv_b[:, :, 0])
        # Circular HSV hue distance masked to saturated pixels avoids noise on silver/grey panels
        sat_mask = np.maximum(hsv_a[:, :, 1], hsv_b[:, :, 1]) > 45
        hue_diff = np.where(sat_mask, np.minimum(raw_hue_diff, 180 - raw_hue_diff), 0)

        diff = cv2.max(l_diff, chroma_diff)
        mean_delta = round(float(np.mean(diff)), 2)

        _, thresh = cv2.threshold(diff, 45, 255, cv2.THRESH_BINARY)
        opened = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
        cleaned = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=1)

        total_pixels = STANDARD_SIZE[0] * STANDARD_SIZE[1]
        changed_pixels = int(np.count_nonzero(cleaned))
        diff_area_pct = round((changed_pixels / total_pixels) * 100.0, 2)

        contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        boxes: list[dict[str, int]] = []
        for cnt in contours:
            if cv2.contourArea(cnt) >= 45:
                x, y, w, h = cv2.boundingRect(cnt)
                boxes.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})

        box_hue_delta = 0.0
        if boxes:
            box_hue_delta = max(
                float(np.mean(hue_diff[b["y"] : b["y"] + b["h"], b["x"] : b["x"] + b["w"]]))
                for b in boxes
            )

        clear_damage_region = self._has_clear_damage_region(boxes)
        suspected_category = self._classify_category(
            boxes,
            diff_area_pct,
            box_hue_delta,
            clear_damage_region=clear_damage_region,
        )

        mismatch_detected = diff_area_pct >= DIFF_AREA_MISMATCH_PCT
        if mismatch_detected:
            risk = "elevated"
            confidence = round(min(0.95, 0.72 + (diff_area_pct / 100.0)), 2)
            diag = (
                f"Photo mismatch on {side}: return photo differs by {diff_area_pct}% from pickup baseline "
                f"and does not appear to match the same vehicle/angle. Retake matching photo or escalate for Admin review."
            )
        elif diff_area_pct >= DIFF_AREA_ELEVATED_PCT:
            risk = "elevated"
            confidence = round(min(0.92, 0.58 + (diff_area_pct / 40.0)), 2)
            diag = (
                f"Elevated visual change on {side} ({suspected_category}): {diff_area_pct}% "
                f"normalized area across {len(boxes)} region(s). Requires Fleet Manager inspection."
            )
        elif clear_damage_region or diff_area_pct >= DIFF_AREA_UNCERTAIN_PCT or len(boxes) >= 3:
            risk = "uncertain"
            confidence = 0.71 if clear_damage_region else 0.64
            diag = (
                f"Visual anomaly on {side} ({suspected_category}): {diff_area_pct}% area "
                f"({len(boxes)} region(s)). Flagged for human verification."
            )
        else:
            risk = "low"
            confidence = round(max(0.78, 0.96 - (diff_area_pct / 10.0)), 2)
            diag = f"Low visual delta on {side} ({diff_area_pct}% area across {len(boxes)} region(s))."

        return SideComparisonResult(
            side=side,
            opencv_executed=True,
            quality_ok=True,
            suspected_category=suspected_category,
            diff_area_pct=diff_area_pct,
            mean_intensity_delta=mean_delta,
            anomaly_region_count=len(boxes),
            confidence=confidence,
            risk_level=risk,
            mismatch_detected=mismatch_detected,
            bounding_boxes=boxes[:10],
            diagnostic=diag,
        )


_PROVIDER = OpenCvVisualDiffProvider()


def _download_photo_bytes(ctx: AuthenticatedContext, ref: dict | None) -> bytes | None:
    if not isinstance(ref, dict):
        return None
    signed_url = ref.get("signed_url")
    if (
        isinstance(signed_url, str)
        and signed_url.startswith("http")
        and "storage.local" not in signed_url
    ):
        try:
            resp = httpx.get(signed_url, timeout=6.0)
            if resp.status_code == 200 and resp.content:
                return resp.content
        except Exception:
            pass
    bucket = ref.get("bucket") or get_settings().supabase_storage_bucket
    path = ref.get("path")
    if path and hasattr(ctx.supabase, "storage"):
        try:
            data = ctx.supabase.storage.from_(bucket).download(path)
            if isinstance(data, (bytes, bytearray)) and len(data) > 0:
                return bytes(data)
        except Exception:
            pass
    return None


def _persist_mongo_report(report: AiComparisonReportResponse, audit_entry: dict) -> bool:
    """Persist AI damage comparison & audit entry to MongoDB via pooled connection."""
    return mongo_service.record_ai_comparison_bundle(report.model_dump(), audit_entry)


def compare_raw_side_pairs(
    side_pairs: dict[str, tuple[bytes, bytes]],
    *,
    booking_id: str,
    vehicle_id: str,
    damage_reported: bool = False,
) -> AiComparisonReportResponse:
    """Run OpenCV comparison directly on provided pickup/return side image byte pairs."""
    sides: list[SideComparisonResult] = []
    for side in ("front", "rear", "left", "right"):
        pair = side_pairs.get(side)
        if not pair:
            sides.append(
                SideComparisonResult(
                    side=side,
                    opencv_executed=False,
                    confidence=0.4,
                    risk_level="unavailable",
                    diagnostic=f"Missing binary image pair for {side}; human review needed.",
                )
            )
            continue
        sides.append(_PROVIDER.compare_bytes(side, pair[0], pair[1]))

    executed = [s for s in sides if s.opencv_executed]
    if any(s.risk_level == "elevated" for s in sides):
        overall_risk = "elevated"
    elif (
        damage_reported
        or any(s.risk_level in {"uncertain", "unavailable"} for s in sides)
        or not executed
    ):
        overall_risk = "uncertain"
    else:
        overall_risk = "low"

    avg_conf = (
        round(sum(s.confidence for s in sides) / len(sides), 2)
        if sides
        else 0.0
    )
    requires_review = (
        overall_risk in {"elevated", "uncertain"}
        or avg_conf < LOW_CONFIDENCE_THRESHOLD
        or damage_reported
    )

    mismatch_sides = [s.side for s in sides if s.mismatch_detected]
    mismatch_detected = bool(mismatch_sides)

    if mismatch_detected:
        summary = (
            f"Photo mismatch error: Return image(s) for {', '.join(mismatch_sides)} do not match "
            "the pickup vehicle baseline. Please upload matching vehicle photos or escalate for Admin verification."
        )
    elif overall_risk == "elevated":
        summary = (
            "Visual Difference Assessment (OpenCV) detected elevated visual changes. "
            "Uncertain/flagged regions routed for Fleet Manager verification before any charge."
        )
    elif requires_review:
        summary = (
            "Visual Difference Assessment (OpenCV) recommends manual Fleet Manager review "
            "(either moderate pixel variance, incomplete image bytes, or customer-reported damage)."
        )
    else:
        summary = (
            "Visual Difference Assessment (OpenCV) found low visual change across all 4 vehicle sides "
            "(subject to standard settlement check)."
        )

    report = AiComparisonReportResponse(
        report_id=f"AI-{uuid.uuid4().hex[:10].upper()}",
        booking_id=booking_id,
        vehicle_id=vehicle_id,
        overall_risk=overall_risk,
        overall_confidence=avg_conf,
        requires_manual_review=requires_review,
        mismatch_detected=mismatch_detected,
        mismatch_sides=mismatch_sides,
        summary=summary,
        sides=sides,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    return report


def _attach_fresh_photo_urls(
    ctx: AuthenticatedContext,
    report: AiComparisonReportResponse,
    pickup_photos: dict,
    return_photos: dict,
) -> AiComparisonReportResponse:
    """Attach fresh Supabase signed URLs for each side so Customer & Admin UI render real photos."""
    fresh_pickup = refresh_photo_references(ctx, pickup_photos)
    fresh_return = refresh_photo_references(ctx, return_photos)
    for side_res in report.sides:
        p_ref = fresh_pickup.get(side_res.side)
        r_ref = fresh_return.get(side_res.side)
        if isinstance(p_ref, dict):
            side_res.pickup_photo_url = p_ref.get("signed_url") or p_ref.get("path")
        if isinstance(r_ref, dict):
            side_res.return_photo_url = r_ref.get("signed_url") or r_ref.get("path")
    return report


def verify_single_return_photo_against_pickup(
    ctx: AuthenticatedContext,
    booking_id: str,
    side: str,
    return_bytes: bytes,
) -> SideComparisonResult:
    """Compare one newly uploaded return photo against the booking's saved pickup baseline."""
    booking = get_booking(ctx, booking_id)
    normalized_side = "rear" if side == "back" else side
    pickup_photos = (booking.pickup_inspection or {}).get("photos") or {}
    pickup_ref = pickup_photos.get(normalized_side)
    pickup_bytes = _download_photo_bytes(ctx, pickup_ref)
    if not pickup_bytes:
        return SideComparisonResult(
            side=normalized_side,
            opencv_executed=False,
            quality_ok=True,
            confidence=0.5,
            risk_level="unavailable",
            diagnostic="Pickup baseline photo unavailable for live side check.",
        )
    return _PROVIDER.compare_bytes(normalized_side, pickup_bytes, return_bytes)


def run_ai_inspection_orchestrator(
    ctx: AuthenticatedContext, booking_id: str
) -> AiComparisonReportResponse:
    """Coordinate image retrieval, OpenCV diffing, risk scoring, notifications, and audit logging."""
    booking = get_booking(ctx, booking_id)
    if not booking.pickup_inspection or not booking.return_inspection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both pickup and return inspections are required before running AI visual comparison.",
        )

    pickup_photos = booking.pickup_inspection.get("photos") or {}
    return_photos = booking.return_inspection.get("photos") or {}
    damage_reported = bool(booking.return_inspection.get("damage_reported"))

    pairs: dict[str, tuple[bytes, bytes]] = {}
    side_keys = ("front", "rear", "left", "right")
    with ThreadPoolExecutor(max_workers=8) as pool:
        pick_futs = {
            s: pool.submit(_download_photo_bytes, ctx, pickup_photos.get(s))
            for s in side_keys
        }
        ret_futs = {
            s: pool.submit(_download_photo_bytes, ctx, return_photos.get(s))
            for s in side_keys
        }
        for s in side_keys:
            b_pick = pick_futs[s].result()
            b_ret = ret_futs[s].result()
            if b_pick and b_ret:
                pairs[s] = (b_pick, b_ret)

    try:
        report = compare_raw_side_pairs(
            pairs,
            booking_id=booking.id,
            vehicle_id=booking.vehicle_id,
            damage_reported=damage_reported,
        )
        _attach_fresh_photo_urls(ctx, report, pickup_photos, return_photos)
    except Exception as exc:
        metrics_collector.record_domain_failure("inspection_ai", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"AI visual comparison failed: {type(exc).__name__}",
        ) from exc

    audit_entry = {
        "audit_id": str(uuid.uuid4()),
        "booking_id": booking.id,
        "report_id": report.report_id,
        "actor_type": "ai_orchestrator",
        "action": "visual_difference_assessment",
        "overall_risk": report.overall_risk,
        "overall_confidence": report.overall_confidence,
        "requires_manual_review": report.requires_manual_review,
        "timestamp": report.created_at,
    }
    report.persisted_to_mongodb = _persist_mongo_report(report, audit_entry)
    mongo_service.record_inspection_document({"stage": "ai_comparison", **report.model_dump()})

    with _REPORT_LOCK:
        _REPORTS_BY_BOOKING[booking.id] = report
        _AI_AUDIT_LOGS.appendleft(audit_entry)

    if report.overall_risk != "low" or any(s.anomaly_region_count > 0 for s in report.sides):
        event_service.publish(
            "damage.detected",
            {
                "booking_id": booking.id,
                "vehicle_id": booking.vehicle_id,
                "user_id": booking.user_id,
                "report_id": report.report_id,
                "overall_risk": report.overall_risk,
                "confidence": report.overall_confidence,
                "summary": report.summary,
            },
        )

    if report.requires_manual_review:
        event_service.publish(
            "DamageReviewRequired",
            {
                "booking_id": booking.id,
                "vehicle_id": booking.vehicle_id,
                "user_id": booking.user_id,
                "report_id": report.report_id,
                "overall_risk": report.overall_risk,
                "confidence": report.overall_confidence,
                "summary": report.summary,
            },
        )
    return report


def get_ai_report_for_booking(
    ctx: AuthenticatedContext, booking_id: str
) -> AiComparisonReportResponse:
    booking = get_booking(ctx, booking_id)
    pickup_photos = (booking.pickup_inspection or {}).get("photos") or {}
    return_photos = (booking.return_inspection or {}).get("photos") or {}
    with _REPORT_LOCK:
        existing = _REPORTS_BY_BOOKING.get(booking.id)
    if existing:
        return _attach_fresh_photo_urls(ctx, existing, pickup_photos, return_photos)

    mongo_doc = mongo_service.get_latest_ai_report(booking.id)
    if isinstance(mongo_doc, dict) and mongo_doc.get("report_id"):
        try:
            restored = AiComparisonReportResponse(**mongo_doc)
            _attach_fresh_photo_urls(ctx, restored, pickup_photos, return_photos)
            with _REPORT_LOCK:
                _REPORTS_BY_BOOKING[booking.id] = restored
            return restored
        except Exception:
            pass

    if booking.pickup_inspection and booking.return_inspection:
        return run_ai_inspection_orchestrator(ctx, booking.id)
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="AI comparison report not yet available for this booking.",
    )


def record_human_ai_decision(
    ctx: AuthenticatedContext, booking_id: str, payload: AiDecisionRequest
) -> AiComparisonReportResponse:
    """Fleet Manager / Admin records final human decision on AI assessment."""
    report = get_ai_report_for_booking(ctx, booking_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    with _REPORT_LOCK:
        report.human_decision = payload.decision
        report.human_reviewer = ctx.user.full_name
        report.human_notes = payload.notes
        report.requires_manual_review = payload.decision == "confirmed_damage"
        _REPORTS_BY_BOOKING[report.booking_id] = report

        audit_entry = {
            "audit_id": str(uuid.uuid4()),
            "booking_id": report.booking_id,
            "report_id": report.report_id,
            "actor_type": f"human:{ctx.user.role}",
            "reviewer": ctx.user.full_name,
            "decision": payload.decision,
            "notes": payload.notes,
            "timestamp": now_iso,
        }
        _AI_AUDIT_LOGS.appendleft(audit_entry)

    _persist_mongo_report(report, audit_entry)
    event_service.publish(
        "AiComparisonHumanReviewed",
        {
            "booking_id": report.booking_id,
            "report_id": report.report_id,
            "decision": payload.decision,
            "reviewer": ctx.user.full_name,
        },
    )
    return report


def list_ai_audit_logs(limit: int = 50) -> list[dict]:
    mongo_logs = mongo_service.list_ai_audit_logs(limit=limit)
    with _REPORT_LOCK:
        mem_logs = list(_AI_AUDIT_LOGS)
    seen_ids = {item.get("audit_id") for item in mem_logs if item.get("audit_id")}
    merged = mem_logs + [row for row in mongo_logs if row.get("audit_id") not in seen_ids]
    merged.sort(key=lambda r: str(r.get("timestamp") or ""), reverse=True)
    return merged[:limit]
