"""Supabase authentication and profile persistence service."""

import logging

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.security import AuthenticatedContext
from app.db.supabase import get_authenticated_supabase_client, get_supabase_client
from app.schemas.auth import (
    AuthSessionResponse,
    AuthUser,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)

logger = logging.getLogger("fleetpass.auth")


def _upsert_own_profile(access_token: str, user_id: str, email: str, full_name: str) -> dict | None:
    try:
        scoped = get_authenticated_supabase_client(access_token)
        payload = {
            "id": user_id,
            "email": email,
            "full_name": full_name,
        }
        res = scoped.table("profiles").upsert(payload, on_conflict="id").execute()
        return res.data[0] if res.data else None
    except Exception as exc:
        logger.warning("Profile upsert failed (RLS/schema): %s", type(exc).__name__)
        return None


def register_user(payload: RegisterRequest) -> AuthSessionResponse:
    """Register a new customer using Supabase Auth."""
    client = get_supabase_client()
    try:
        auth_res = client.auth.sign_up(
            {
                "email": payload.email,
                "password": payload.password,
                "options": {
                    "data": {
                        "full_name": payload.full_name,
                        "role": "customer",
                    }
                },
            }
        )
    except Exception as exc:
        logger.info("Registration error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Registration failed: {exc}",
        ) from exc

    sb_user = getattr(auth_res, "user", None)
    sb_session = getattr(auth_res, "session", None)
    if not sb_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to register user with Supabase Auth.",
        )

    user_id = str(sb_user.id)
    email = getattr(sb_user, "email", None) or payload.email

    if sb_session and getattr(sb_session, "access_token", None):
        profile = _upsert_own_profile(
            sb_session.access_token, user_id, email, payload.full_name
        )
        role = (profile or {}).get("role", "customer")
        auth_user = AuthUser(
            id=user_id,
            email=email,
            full_name=(profile or {}).get("full_name", payload.full_name),
            role="admin" if role == "admin" else "customer",
            tier=(profile or {}).get("tier", "FleetPass Member"),
        )
        return AuthSessionResponse(
            access_token=sb_session.access_token,
            refresh_token=getattr(sb_session, "refresh_token", None),
            expires_in=getattr(sb_session, "expires_in", None),
            email_confirmation_required=False,
            message="Registration successful.",
            user=auth_user,
        )

    return AuthSessionResponse(
        email_confirmation_required=True,
        message="Account created. Please verify your email before signing in.",
        user=AuthUser(
            id=user_id,
            email=email,
            full_name=payload.full_name,
            role="customer",
            tier="FleetPass Member",
        ),
    )


def login_user(payload: LoginRequest) -> AuthSessionResponse:
    """Authenticate an existing user with Supabase Auth."""
    client = get_supabase_client()
    try:
        auth_res = client.auth.sign_in_with_password(
            {"email": payload.email, "password": payload.password}
        )
    except Exception as exc:
        logger.info("Login rejected: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password (or email not yet confirmed).",
        ) from exc

    sb_user = getattr(auth_res, "user", None)
    sb_session = getattr(auth_res, "session", None)
    if not sb_user or not sb_session or not getattr(sb_session, "access_token", None):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication did not return an active session.",
        )

    metadata = getattr(sb_user, "user_metadata", None) or {}
    user_id = str(sb_user.id)
    email = getattr(sb_user, "email", None) or payload.email
    fallback_name = metadata.get("full_name") or email.split("@")[0]

    scoped = get_authenticated_supabase_client(sb_session.access_token)
    profile = None
    try:
        res = scoped.table("profiles").select("*").eq("id", user_id).limit(1).execute()
        if res.data:
            profile = res.data[0]
        else:
            profile = _upsert_own_profile(
                sb_session.access_token, user_id, email, fallback_name
            )
    except Exception as exc:
        logger.warning("Profile sync on login failed: %s", type(exc).__name__)

    raw_role = (profile or {}).get("role") or "customer"
    role = "admin" if raw_role == "admin" else "customer"
    auth_user = AuthUser(
        id=user_id,
        email=email,
        full_name=(profile or {}).get("full_name") or fallback_name,
        role=role,
        tier=(profile or {}).get("tier")
        or ("Fleet Operations" if role == "admin" else "FleetPass Member"),
    )

    return AuthSessionResponse(
        access_token=sb_session.access_token,
        refresh_token=getattr(sb_session, "refresh_token", None),
        expires_in=getattr(sb_session, "expires_in", None),
        email_confirmation_required=False,
        message="Login successful.",
        user=auth_user,
    )


def logout_user(access_token: str) -> dict[str, str]:
    """Revoke the active Supabase session for the current user token."""
    settings = get_settings()
    try:
        httpx.post(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/logout",
            headers={
                "apikey": settings.supabase_key,
                "Authorization": f"Bearer {access_token}",
            },
            timeout=5.0,
        )
    except Exception as exc:
        logger.info("Supabase logout request note: %s", type(exc).__name__)
    return {"message": "Logged out successfully."}


def update_current_profile(
    ctx: AuthenticatedContext, payload: ProfileUpdateRequest
) -> AuthUser:
    """Update the authenticated user's own profile in Supabase."""
    updates: dict[str, str] = {}
    if payload.full_name is not None:
        updates["full_name"] = payload.full_name.strip()
    if payload.tier is not None:
        updates["tier"] = payload.tier.strip()

    if not updates:
        return ctx.user

    try:
        res = (
            ctx.supabase.table("profiles")
            .upsert(
                {
                    "id": ctx.user.id,
                    "email": ctx.user.email,
                    "full_name": updates.get("full_name", ctx.user.full_name),
                    "tier": updates.get("tier", ctx.user.tier),
                },
                on_conflict="id",
            )
            .execute()
        )
        row = res.data[0] if res.data else {}
        return AuthUser(
            id=ctx.user.id,
            email=ctx.user.email,
            full_name=row.get("full_name", updates.get("full_name", ctx.user.full_name)),
            role=ctx.user.role,
            tier=row.get("tier", updates.get("tier", ctx.user.tier)),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to update profile: {exc}",
        ) from exc
