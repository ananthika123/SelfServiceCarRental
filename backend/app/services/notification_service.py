"""In-app notification feed for Customer, Fleet Manager, and Admin workflows."""

from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any
import uuid


class NotificationService:
    """Thread-safe notification feed backed cleanly by local ring buffer + event hooks."""

    def __init__(self, maxlen: int = 100) -> None:
        self._items: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._lock = Lock()

    def push(
        self,
        *,
        target_role: str,
        event_type: str,
        title: str,
        message: str,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        item = {
            "id": str(uuid.uuid4()),
            "target_role": target_role,
            "user_id": user_id,
            "event_type": event_type,
            "title": title,
            "message": message,
            "is_read": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            self._items.appendleft(item)
        return item

    def list_for_user(self, *, user_id: str, role: str) -> list[dict[str, Any]]:
        with self._lock:
            out = []
            for item in self._items:
                if role == "admin":
                    out.append(item)
                elif role == "fleet_manager" and (
                    item["target_role"] in {"fleet_manager", "admin"}
                    or item["user_id"] == user_id
                ):
                    out.append(item)
                elif item["user_id"] == user_id or item["target_role"] == "all":
                    out.append(item)
            return out

    def mark_read(self, notification_id: str, *, user_id: str, role: str) -> dict[str, Any] | None:
        with self._lock:
            for item in self._items:
                if item["id"] == notification_id:
                    if role in {"admin", "fleet_manager"} or item["user_id"] == user_id:
                        item["is_read"] = True
                        return item
            return None


notification_service = NotificationService()
