"""Supabase Storage service for inspection-photos bucket management, uploads, and metadata."""

from datetime import datetime, timezone
import logging
from pathlib import Path
from threading import Lock
import uuid

from fastapi import HTTPException, status
import numpy as np
import cv2

from app.core.config import get_settings
from app.core.observability import metrics_collector
from app.core.security import AuthenticatedContext
from app.services.mongo_service import mongo_service

logger = logging.getLogger("fleetpass.storage")

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
EXTENSION_MIME_FALLBACK = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "png" if False else "image/png",
    ".webp": "image/webp",
}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PHOTO_BYTES = 10 * 1024 * 1024  # 10 MB
_BUCKET_VERIFIED = False

_DRAFT_LOCK = Lock()
# Tracks uploaded photo metadata keyed by (booking_id, stage) -> {side: ref_dict}
_UPLOADED_DRAFTS: dict[tuple[str, str], dict[str, dict[str, str]]] = {}


def ensure_inspection_bucket(ctx: AuthenticatedContext) -> bool:
    """Check whether `inspection-photos` bucket exists; attempt creation if absent."""
    bucket_name = get_settings().supabase_storage_bucket
    try:
        buckets = ctx.supabase.storage.list_buckets()
        existing_names = {
            getattr(b, "name", b.get("name") if isinstance(b, dict) else None)
            for b in (buckets or [])
        }
        if bucket_name in existing_names:
            return True
    except Exception as exc:
        logger.info("Bucket list check skipped: %s", type(exc).__name__)

    try:
        ctx.supabase.storage.create_bucket(
            bucket_name,
            options={"public": False},
        )
        return True
    except Exception as exc:
        logger.info("Bucket auto-create note (%s): %s", bucket_name, type(exc).__name__)
        return False


def _record_vehicle_photo_mongo(metadata: dict[str, str]) -> None:
    mongo_service.record_vehicle_photo(metadata)


def _create_signed_url(ctx: AuthenticatedContext, bucket_name: str, object_path: str) -> str | None:
    try:
        signed_res = ctx.supabase.storage.from_(bucket_name).create_signed_url(
            object_path, 60 * 60 * 24 * 7
        )
        raw_url = None
        if isinstance(signed_res, dict):
            raw_url = (
                signed_res.get("signedURL")
                or signed_res.get("signedUrl")
                or signed_res.get("signed_url")
            )
        if isinstance(raw_url, str) and raw_url:
            if raw_url.startswith("/"):
                base = get_settings().supabase_url.rstrip("/")
                return f"{base}/storage/v1{raw_url}"
            return raw_url
    except Exception:
        return None
    return None


def refresh_photo_references(
    ctx: AuthenticatedContext, photos_map: dict[str, dict] | None
) -> dict[str, dict]:
    """Refresh signed URLs for persisted photo references without modifying DB records."""
    if not isinstance(photos_map, dict):
        return {}
    default_bucket = get_settings().supabase_storage_bucket
    refreshed: dict[str, dict] = {}
    for side_key, raw_ref in photos_map.items():
        if not isinstance(raw_ref, dict):
            continue
        item = dict(raw_ref)
        path = item.get("path")
        bucket = item.get("bucket") or default_bucket
        if isinstance(path, str) and path and hasattr(ctx.supabase, "storage"):
            fresh = _create_signed_url(ctx, bucket, path)
            if fresh:
                item["signed_url"] = fresh
        refreshed[side_key] = item
    return refreshed


def upload_inspection_photo(
    ctx: AuthenticatedContext,
    *,
    booking_id: str,
    stage: str,
    side: str,
    file_bytes: bytes,
    filename: str,
    content_type: str,
    vehicle_id: str | None = None,
    customer_id: str | None = None,
) -> dict[str, str]:
    """Validate and upload a vehicle inspection photo to Supabase Storage."""
    normalized_side = "rear" if side == "back" else side
    if normalized_side not in {"front", "rear", "left", "right"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="side must be one of front, rear (or back), left, right.",
        )

    if stage not in {"pickup", "return"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="stage must be pickup or return.",
        )

    ext_from_name = Path(filename or "").suffix.lower()
    clean_mime = (content_type or "").split(";")[0].strip().lower()
    if clean_mime not in ALLOWED_IMAGE_TYPES and ext_from_name in EXTENSION_MIME_FALLBACK:
        clean_mime = EXTENSION_MIME_FALLBACK[ext_from_name]

    if clean_mime not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported image format. Only PNG, JPG, JPEG, and WEBP images are allowed.",
        )

    if ext_from_name and ext_from_name not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file extension. Use .png, .jpg, .jpeg, or .webp.",
        )

    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )

    if len(file_bytes) > MAX_PHOTO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Image exceeds the 10 MB maximum file size.",
        )

    decoded_img = cv2.imdecode(np.frombuffer(file_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if decoded_img is None or decoded_img.size == 0:
        metrics_collector.record_domain_failure("photo_upload", "InvalidImageBytes")
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Uploaded file is not a valid readable PNG, JPG, JPEG, or WEBP image.",
        )

    bucket_name = get_settings().supabase_storage_bucket
    global _BUCKET_VERIFIED
    if not _BUCKET_VERIFIED:
        _BUCKET_VERIFIED = ensure_inspection_bucket(ctx) or True

    ext = ALLOWED_IMAGE_TYPES[clean_mime]
    # First segment MUST remain `{ctx.user.id}` to satisfy Supabase Storage RLS policies
    # `((storage.foldername(name))[1] = auth.uid()::text OR public.is_admin())`.
    object_path = (
        f"{ctx.user.id}/vehicle-inspections/{booking_id}/{stage}/"
        f"{normalized_side}-{uuid.uuid4().hex[:10]}.{ext}"
    )

    try:
        ctx.supabase.storage.from_(bucket_name).upload(
            path=object_path,
            file=file_bytes,
            file_options={"content-type": clean_mime, "upsert": "true"},
        )
    except Exception as exc:
        err_msg = str(exc)
        metrics_collector.record_domain_failure("photo_upload", f"{type(exc).__name__}: {err_msg}")
        logger.error("Supabase Storage upload failed: %s: %s", type(exc).__name__, err_msg)
        if "403" in err_msg or "unauthorized" in err_msg.lower() or "policy" in err_msg.lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Storage permission denied for bucket '{bucket_name}': {err_msg}. "
                    "Verify storage.objects RLS policies from backend/sql/001_initial_schema_alignment.sql."
                ),
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Supabase Storage upload failed ({err_msg}). Ensure bucket '{bucket_name}' "
                "exists in Supabase Storage."
            ),
        ) from exc

    signed_url = _create_signed_url(ctx, bucket_name, object_path)
    metadata: dict[str, str] = {
        "side": normalized_side,
        "bucket": bucket_name,
        "path": object_path,
        "signed_url": signed_url or object_path,
        "filename": filename or f"{normalized_side}.{ext}",
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "booking_id": booking_id,
        "vehicle_id": vehicle_id or "",
        "customer_id": customer_id or ctx.user.id,
        "inspection_type": stage,
        "upload_status": "uploaded",
    }

    with _DRAFT_LOCK:
        stage_map = _UPLOADED_DRAFTS.setdefault((booking_id, stage), {})
        stage_map[normalized_side] = metadata

    _record_vehicle_photo_mongo(metadata)
    mongo_service.record_inspection_document({"stage": f"{stage}_photo_upload", **metadata})
    return metadata


def list_uploaded_photos_for_stage(
    ctx: AuthenticatedContext,
    *,
    booking_id: str,
    owner_id: str,
    vehicle_id: str,
    stage: str,
) -> dict[str, dict[str, str]]:
    """Return uploaded photos for (booking_id, stage) from draft cache and Supabase Storage."""
    bucket_name = get_settings().supabase_storage_bucket
    with _DRAFT_LOCK:
        cached = {
            k: dict(v)
            for k, v in _UPLOADED_DRAFTS.get((booking_id, stage), {}).items()
        }

    # Refresh signed URLs on any cached entries
    for _side_key, existing in cached.items():
        if existing.get("path"):
            fresh = _create_signed_url(ctx, bucket_name, existing["path"])
            if fresh:
                existing["signed_url"] = fresh

    if hasattr(ctx.supabase, "storage") and hasattr(ctx.supabase.storage, "from_"):
        prefixes = [
            f"{owner_id}/vehicle-inspections/{booking_id}/{stage}",
            f"{owner_id}/{booking_id}/{stage}",
        ]
        latest_by_side: dict[str, tuple[str, str, dict]] = {}
        for folder_prefix in prefixes:
            try:
                objects = ctx.supabase.storage.from_(bucket_name).list(folder_prefix) or []
            except Exception as exc:
                logger.info("Storage folder list skipped (%s): %s", folder_prefix, type(exc).__name__)
                continue

            for obj in objects:
                name = obj.get("name") if isinstance(obj, dict) else getattr(obj, "name", None)
                if not name or name.startswith("."):
                    continue
                side_prefix = name.split("-", 1)[0].split(".", 1)[0]
                if side_prefix not in {"front", "rear", "left", "right"}:
                    continue
                updated = (
                    (obj.get("updated_at") or obj.get("created_at") or "")
                    if isinstance(obj, dict)
                    else ""
                )
                prev = latest_by_side.get(side_prefix)
                if not prev or str(updated) >= prev[0]:
                    latest_by_side[side_prefix] = (
                        str(updated),
                        folder_prefix,
                        {"name": name, "updated_at": updated},
                    )

        for side_key, (_ts, folder_prefix, info) in latest_by_side.items():
            object_path = f"{folder_prefix}/{info['name']}"
            signed_url = _create_signed_url(ctx, bucket_name, object_path)
            existing = cached.get(side_key)
            if existing and existing.get("path") == object_path:
                if signed_url:
                    existing["signed_url"] = signed_url
            else:
                cached[side_key] = {
                    "side": side_key,
                    "bucket": bucket_name,
                    "path": object_path,
                    "signed_url": signed_url or object_path,
                    "filename": info["name"],
                    "uploaded_at": info["updated_at"] or datetime.now(timezone.utc).isoformat(),
                    "booking_id": booking_id,
                    "vehicle_id": vehicle_id,
                    "customer_id": owner_id,
                    "inspection_type": stage,
                    "upload_status": "uploaded",
                }

    return cached


def remove_uploaded_photo_for_stage(
    ctx: AuthenticatedContext,
    *,
    booking_id: str,
    stage: str,
    side: str,
    owner_id: str | None = None,
) -> bool:
    """Remove a draft photo from cache and Supabase Storage (works even after refresh/restart)."""
    normalized_side = "rear" if side == "back" else side
    bucket_name = get_settings().supabase_storage_bucket
    with _DRAFT_LOCK:
        stage_map = _UPLOADED_DRAFTS.get((booking_id, stage), {})
        removed = stage_map.pop(normalized_side, None)

    paths_to_remove: set[str] = set()
    if removed and removed.get("path"):
        paths_to_remove.add(removed["path"])

    target_owner = owner_id or ctx.user.id
    if hasattr(ctx.supabase, "storage") and hasattr(ctx.supabase.storage, "from_"):
        for folder_prefix in (
            f"{target_owner}/vehicle-inspections/{booking_id}/{stage}",
            f"{target_owner}/{booking_id}/{stage}",
        ):
            try:
                objects = ctx.supabase.storage.from_(bucket_name).list(folder_prefix) or []
                for obj in objects:
                    name = obj.get("name") if isinstance(obj, dict) else getattr(obj, "name", None)
                    if not name:
                        continue
                    side_prefix = name.split("-", 1)[0].split(".", 1)[0]
                    if side_prefix == normalized_side:
                        paths_to_remove.add(f"{folder_prefix}/{name}")
            except Exception:
                continue

        if paths_to_remove:
            try:
                ctx.supabase.storage.from_(bucket_name).remove(sorted(paths_to_remove))
            except Exception as exc:
                logger.info("Storage delete skipped: %s", type(exc).__name__)
    return True


def has_pickup_photos_started(
    ctx: AuthenticatedContext | None,
    booking_id: str,
    owner_id: str | None = None,
    *,
    check_remote: bool = False,
) -> bool:
    """Return True if any pickup inspection photo draft exists in memory or storage."""
    if not booking_id:
        return False
    with _DRAFT_LOCK:
        draft_map = _UPLOADED_DRAFTS.get((booking_id, "pickup")) or {}
        if len(draft_map) > 0:
            return True

    if check_remote and ctx is not None and hasattr(ctx.supabase, "storage") and hasattr(ctx.supabase.storage, "from_"):
        bucket_name = get_settings().supabase_storage_bucket
        target_owner = owner_id or ctx.user.id
        for folder_prefix in (
            f"{target_owner}/vehicle-inspections/{booking_id}/pickup",
            f"{target_owner}/{booking_id}/pickup",
        ):
            try:
                objects = ctx.supabase.storage.from_(bucket_name).list(folder_prefix) or []
                for obj in objects:
                    name = obj.get("name") if isinstance(obj, dict) else getattr(obj, "name", None)
                    if name and not str(name).startswith("."):
                        return True
            except Exception:
                continue
    return False
