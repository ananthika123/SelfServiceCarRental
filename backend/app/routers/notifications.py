"""Notification endpoints for Customer, Fleet Manager, and Admin alerts."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.security import AuthenticatedContext, require_customer
from app.services.notification_service import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
def get_notifications(ctx: AuthenticatedContext = Depends(require_customer)) -> dict:
    """List alerts relevant to caller role and user ID."""
    items = notification_service.list_for_user(user_id=ctx.user.id, role=ctx.user.role)
    unread = sum(1 for item in items if not item["is_read"])
    return {"items": items, "total": len(items), "unread": unread}


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    ctx: AuthenticatedContext = Depends(require_customer),
) -> dict:
    """Mark a notification as read."""
    item = notification_service.mark_read(
        notification_id, user_id=ctx.user.id, role=ctx.user.role
    )
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found."
        )
    return item
