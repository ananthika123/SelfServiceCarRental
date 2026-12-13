"""Driving licence upload and extensible simulated verification service."""

from abc import ABC, abstractmethod
from datetime import date, datetime, timezone
import logging
from threading import Lock

from fastapi import HTTPException, UploadFile, status

from app.core.security import AuthenticatedContext
from app.schemas.licence import (
    LicenceResponse,
    LicenceReviewRequest,
    LicenceSubmitRequest,
)
from app.services.event_service import event_service
from app.services.storage_service import upload_inspection_photo

logger = logging.getLogger("fleetpass.licence")

_LICENCE_FALLBACK_LOCK = Lock()
_LICENCE_FALLBACK_STORE: dict[str, dict] = {}


def mask_licence_number(raw_number: str) -> str:
    """Mask personal licence numbers so full PII is never stored in plain logs or echoed unnecessarily."""
    cleaned = "".join(ch for ch in raw_number.strip() if ch.isalnum())
    if len(cleaned) <= 4:
        return "****"
    return ("*" * (len(cleaned) - 4)) + cleaned[-4:]


class LicenceVerificationProvider(ABC):
    """Extensible interface for authorised real driving-licence verification APIs."""

    mode: str = "simulated"

    @abstractmethod
    def verify(self, *, licence_number: str, expiry_date: date, issuing_country: str) -> tuple[str, str]:
        """Return (verification_status, notes)."""


class SimulatedLicenceVerifier(LicenceVerificationProvider):
    """Mock provider for hackathon demonstrations."""

    mode = "simulated"

    def verify(self, *, licence_number: str, expiry_date: date, issuing_country: str) -> tuple[str, str]:
        if expiry_date < date.today():
            return "rejected", "Simulated check: driving licence expiry date is in the past."
        if len(licence_number.strip()) < 6:
            return "pending", "Simulated check queued: short licence format flagged for manual review."
        return (
            "verified_simulated",
            f"Simulated verification passed for {issuing_country.upper()} licence (hackathon demo mode).",
        )


_VERIFIER = SimulatedLicenceVerifier()


def _to_response(row: dict, persisted_to: str = "supabase") -> LicenceResponse:
    return LicenceResponse(
        user_id=str(row["user_id"]),
        masked_number=str(row.get("masked_number") or "****"),
        issuing_country=str(row.get("issuing_country") or "US"),
        expiry_date=str(row["expiry_date"]),
        front_photo_path=row.get("front_photo_path"),
        back_photo_path=row.get("back_photo_path"),
        verification_status=str(row.get("verification_status") or "pending"),
        verification_mode=str(row.get("verification_mode") or "simulated"),
        notes=row.get("notes"),
        verified_at=str(row["verified_at"]) if row.get("verified_at") else None,
        persisted_to=persisted_to,
    )


def submit_licence(
    ctx: AuthenticatedContext, payload: LicenceSubmitRequest
) -> LicenceResponse:
    """Validate and submit driving licence metadata for simulated or manual review."""
    if payload.expiry_date < date.today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Driving licence expiry date cannot be in the past.",
        )

    masked = mask_licence_number(payload.licence_number)
    if payload.simulate_instant_verify:
        v_status, v_notes = _VERIFIER.verify(
            licence_number=payload.licence_number,
            expiry_date=payload.expiry_date,
            issuing_country=payload.issuing_country,
        )
    else:
        v_status, v_notes = "pending", "Submitted for administrator review."

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "user_id": ctx.user.id,
        "masked_number": masked,
        "issuing_country": payload.issuing_country.upper(),
        "expiry_date": payload.expiry_date.isoformat(),
        "front_photo_path": payload.front_photo_path,
        "back_photo_path": payload.back_photo_path,
        "verification_status": v_status,
        "verification_mode": _VERIFIER.mode,
        "notes": v_notes,
        "verified_at": now_iso if v_status.startswith("verified") else None,
    }

    persisted_to = "supabase"
    try:
        existing = (
            ctx.supabase.table("driving_licences")
            .select("*")
            .eq("user_id", ctx.user.id)
            .limit(1)
            .execute()
        )
        if existing.data:
            res = (
                ctx.supabase.table("driving_licences")
                .update(record)
                .eq("user_id", ctx.user.id)
                .execute()
            )
        else:
            res = ctx.supabase.table("driving_licences").insert(record).execute()
        saved = res.data[0] if res.data else record
    except Exception:
        persisted_to = "session-fallback"
        with _LICENCE_FALLBACK_LOCK:
            _LICENCE_FALLBACK_STORE[ctx.user.id] = record
        saved = record

    logger.info("Licence submission user=%s status=%s mode=%s", ctx.user.id, v_status, _VERIFIER.mode)
    event_service.publish(
        "LicenceVerified" if v_status.startswith("verified") else "LicenceSubmitted",
        {
            "user_id": ctx.user.id,
            "verification_status": v_status,
            "verification_mode": _VERIFIER.mode,
            "summary": v_notes,
        },
    )
    return _to_response(saved, persisted_to=persisted_to)


async def upload_licence_image(
    ctx: AuthenticatedContext, side: str, file: UploadFile
) -> dict:
    """Reuse secure image validation + storage pipeline under `{user_id}/licence/...`."""
    clean_side = "front" if side == "front" else "rear"
    file_bytes = await file.read()
    photo_ref = upload_inspection_photo(
        ctx=ctx,
        booking_id="licence",
        stage="pickup",
        side=clean_side,
        file_bytes=file_bytes,
        filename=file.filename or f"licence-{clean_side}.jpg",
        content_type=file.content_type or "application/octet-stream",
    )
    return {
        "side": side,
        "path": photo_ref["path"],
        "signed_url": photo_ref["signed_url"],
    }


def get_my_licence(ctx: AuthenticatedContext) -> LicenceResponse | None:
    try:
        res = (
            ctx.supabase.table("driving_licences")
            .select("*")
            .eq("user_id", ctx.user.id)
            .limit(1)
            .execute()
        )
        if res.data:
            return _to_response(res.data[0], persisted_to="supabase")
    except Exception:
        pass

    with _LICENCE_FALLBACK_LOCK:
        row = _LICENCE_FALLBACK_STORE.get(ctx.user.id)
        if row:
            return _to_response(row, persisted_to="session-fallback")
    return None


def list_all_licences(ctx: AuthenticatedContext) -> list[LicenceResponse]:
    rows: list[LicenceResponse] = []
    try:
        res = ctx.supabase.table("driving_licences").select("*").execute()
        for item in res.data or []:
            rows.append(_to_response(item, persisted_to="supabase"))
    except Exception:
        pass

    seen_users = {r.user_id for r in rows}
    with _LICENCE_FALLBACK_LOCK:
        for uid, item in _LICENCE_FALLBACK_STORE.items():
            if uid not in seen_users:
                rows.append(_to_response(item, persisted_to="session-fallback"))
    return rows


def review_licence(
    ctx: AuthenticatedContext, user_id: str, payload: LicenceReviewRequest
) -> LicenceResponse:
    now_iso = datetime.now(timezone.utc).isoformat()
    patch = {
        "verification_status": payload.verification_status,
        "verification_mode": "manual_admin",
        "notes": payload.notes or f"Reviewed by {ctx.user.full_name}",
        "verified_at": now_iso if payload.verification_status == "verified" else None,
    }
    try:
        res = (
            ctx.supabase.table("driving_licences")
            .update(patch)
            .eq("user_id", user_id)
            .execute()
        )
        if res.data:
            return _to_response(res.data[0], persisted_to="supabase")
    except Exception:
        pass

    with _LICENCE_FALLBACK_LOCK:
        existing = _LICENCE_FALLBACK_STORE.get(user_id)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Driving licence record not found for user.",
            )
        existing.update(patch)
        return _to_response(existing, persisted_to="session-fallback")
