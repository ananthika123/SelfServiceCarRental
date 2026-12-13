"""JWT verification and role-based access dependencies using Supabase Auth."""

import logging
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client

from app.db.supabase import get_authenticated_supabase_client, get_supabase_client
from app.schemas.auth import AuthUser

logger = logging.getLogger("fleetpass.security")
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedContext:
    """Verified caller identity paired with an RLS-scoped Supabase client."""

    user: AuthUser
    access_token: str
    supabase: Client


def _extract_auth_user_from_supabase(
    auth_user_obj, profile_row: dict | None
) -> AuthUser:
    metadata = getattr(auth_user_obj, "user_metadata", None) or {}
    email = getattr(auth_user_obj, "email", None) or (
        profile_row.get("email") if profile_row else ""
    )
    # Role is strictly sourced from verified `profiles` row; never trust user_metadata
    raw_role = (profile_row.get("role") if profile_row else "customer") or "customer"
    if raw_role == "admin":
        role = "admin"
    elif raw_role == "fleet_manager":
        role = "fleet_manager"
    else:
        role = "customer"
    full_name = (
        (profile_row.get("full_name") if profile_row else None)
        or metadata.get("full_name")
        or (email.split("@")[0] if email else "FleetPass Driver")
    )
    tier = (
        (profile_row.get("tier") if profile_row else None)
        or ("Fleet Operations" if role == "admin" else "FleetPass Member")
    )
    return AuthUser(
        id=str(auth_user_obj.id),
        email=email or "",
        full_name=full_name,
        role=role,
        tier=tier,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedContext:
    """Verify Supabase JWT token via Supabase Auth and load the caller's profile."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        base_client = get_supabase_client()
        user_resp = base_client.auth.get_user(token)
        auth_user_obj = getattr(user_resp, "user", None)
    except Exception as exc:
        logger.info("Token verification failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not auth_user_obj or not getattr(auth_user_obj, "id", None):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scoped_client = get_authenticated_supabase_client(token)
    profile_row = None
    try:
        res = (
            scoped_client.table("profiles")
            .select("*")
            .eq("id", str(auth_user_obj.id))
            .limit(1)
            .execute()
        )
        if res.data:
            profile_row = res.data[0]
    except Exception as exc:
        logger.warning("Profile lookup skipped/failed: %s", type(exc).__name__)

    verified_user = _extract_auth_user_from_supabase(auth_user_obj, profile_row)
    return AuthenticatedContext(
        user=verified_user,
        access_token=token,
        supabase=scoped_client,
    )


def require_customer(
    ctx: AuthenticatedContext = Depends(get_current_user),
) -> AuthenticatedContext:
    """Allow any authenticated customer or admin."""
    return ctx


def require_admin(
    ctx: AuthenticatedContext = Depends(get_current_user),
) -> AuthenticatedContext:
    """Enforce admin role strictly from verified profile data."""
    if ctx.user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges are required for this operation.",
        )
    return ctx


def require_fleet_manager(
    ctx: AuthenticatedContext = Depends(get_current_user),
) -> AuthenticatedContext:
    """Allow Fleet Manager or Administrator roles verified from profiles table."""
    if ctx.user.role not in {"admin", "fleet_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Fleet Manager or Admin privileges are required for this operation.",
        )
    return ctx
