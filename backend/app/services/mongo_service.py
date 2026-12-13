"""MongoDB NoSQL service for inspection documents, photo metadata references, and AI results."""

from datetime import datetime, timezone
import logging
from typing import Any

from pymongo import MongoClient
from pymongo.errors import OperationFailure

from app.core.config import get_settings

logger = logging.getLogger("fleetpass.mongodb")


class MongoService:
    """Pooled MongoDB client persisting inspection metadata and AI reports (never binaries)."""

    def __init__(self) -> None:
        self._client: MongoClient | None = None
        self._indexes_ensured = False

    def _get_db(self):
        settings = get_settings()
        if not settings.is_mongodb_configured:
            return None
        if self._client is None:
            self._client = MongoClient(
                settings.mongodb_uri,
                maxPoolSize=10,
                serverSelectionTimeoutMS=4000,
                connectTimeoutMS=4000,
                socketTimeoutMS=5000,
            )
        db = self._client[settings.mongodb_db]
        if not self._indexes_ensured:
            try:
                db["inspection_reports"].create_index([("booking_id", 1), ("recorded_at", -1)])
                db["damage_comparisons"].create_index([("booking_id", 1), ("created_at", -1)])
                db["inspection_audit_logs"].create_index([("booking_id", 1), ("timestamp", -1)])
                db["vehicle_photos"].create_index([("booking_id", 1), ("uploaded_at", -1)])
                self._indexes_ensured = True
            except Exception:
                pass
        return db

    def ping(self) -> dict[str, Any]:
        settings = get_settings()
        if not settings.is_mongodb_configured:
            return {"configured": False, "persisted": False, "status": "unconfigured"}
        try:
            db = self._get_db()
            db.command("ping")
            return {
                "configured": True,
                "persisted": True,
                "status": "connected",
                "database": settings.mongodb_db,
            }
        except OperationFailure:
            logger.warning("MongoDB authentication failed (OperationFailure). Check Atlas user/password.")
            return {
                "configured": True,
                "persisted": False,
                "status": "auth_failed",
                "database": settings.mongodb_db,
                "error": "OperationFailure",
            }
        except Exception as exc:
            logger.warning("MongoDB ping failed: %s", type(exc).__name__)
            return {
                "configured": True,
                "persisted": False,
                "status": "unreachable",
                "database": settings.mongodb_db,
                "error": type(exc).__name__,
            }

    def record_inspection_document(self, document: dict[str, Any]) -> dict[str, Any]:
        """Persist a flexible inspection payload in MongoDB; never fake persistence."""
        db = self._get_db()
        if db is None:
            return {
                "persisted": False,
                "reason": "MONGODB_URI not configured",
            }
        try:
            enriched = {
                **document,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
            res = db["inspection_reports"].insert_one(enriched)
            return {
                "persisted": True,
                "collection": "inspection_reports",
                "inserted_id": str(res.inserted_id),
            }
        except Exception as exc:
            logger.warning("MongoDB insert failed: %s", type(exc).__name__)
            return {
                "persisted": False,
                "reason": f"MongoDB error: {type(exc).__name__}",
            }

    def record_vehicle_photo(self, metadata: dict[str, Any]) -> dict[str, Any]:
        """Store Supabase Storage photo path/signed URL metadata in MongoDB (no binaries)."""
        db = self._get_db()
        if db is None:
            return {"persisted": False, "reason": "MONGODB_URI not configured"}
        try:
            res = db["vehicle_photos"].insert_one(dict(metadata))
            return {
                "persisted": True,
                "collection": "vehicle_photos",
                "inserted_id": str(res.inserted_id),
            }
        except Exception as exc:
            logger.warning("MongoDB vehicle_photos insert failed: %s", type(exc).__name__)
            return {"persisted": False, "reason": f"MongoDB error: {type(exc).__name__}"}

    def record_ai_comparison_bundle(
        self, report_doc: dict[str, Any], audit_entry: dict[str, Any]
    ) -> bool:
        """Persist AI comparison report and audit entry using pooled MongoDB client."""
        db = self._get_db()
        if db is None:
            return False
        try:
            doc = dict(report_doc)
            comp_col = db["damage_comparisons"]
            if doc.get("report_id") and hasattr(comp_col, "update_one"):
                comp_col.update_one(
                    {"report_id": doc["report_id"]},
                    {"$set": doc},
                    upsert=True,
                )
            else:
                comp_col.insert_one(doc)
            db["inspection_audit_logs"].insert_one(dict(audit_entry))
            return True
        except Exception as exc:
            logger.warning("MongoDB AI report persist failed: %s", type(exc).__name__)
            return False

    def get_latest_ai_report(self, booking_id: str) -> dict[str, Any] | None:
        """Fetch the most recent AI comparison report for a booking from MongoDB."""
        db = self._get_db()
        if db is None:
            return None
        try:
            return db["damage_comparisons"].find_one(
                {"booking_id": booking_id},
                {"_id": 0},
                sort=[("created_at", -1)],
            )
        except Exception as exc:
            logger.warning("MongoDB AI report lookup failed: %s", type(exc).__name__)
            return None

    def list_ai_audit_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        """List recent AI comparison and human review audit logs from MongoDB."""
        db = self._get_db()
        if db is None:
            return []
        try:
            return list(
                db["inspection_audit_logs"]
                .find({}, {"_id": 0})
                .sort("timestamp", -1)
                .limit(limit)
            )
        except Exception as exc:
            logger.warning("MongoDB AI audit query failed: %s", type(exc).__name__)
            return []

    def list_recent_inspections(self, limit: int = 20) -> list[dict[str, Any]]:
        db = self._get_db()
        if db is None:
            return []
        try:
            docs = list(
                db["inspection_reports"]
                .find({}, {"_id": 0})
                .sort("recorded_at", -1)
                .limit(limit)
            )
            return docs
        except Exception as exc:
            logger.warning("MongoDB query failed: %s", type(exc).__name__)
            return []


mongo_service = MongoService()
