"""Authentication and profile endpoints."""

from fastapi import APIRouter, Depends, status

from app.core.security import AuthenticatedContext, get_current_user, require_admin
from app.schemas.auth import (
    AuthSessionResponse,
    AuthUser,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)
from app.services.auth_service import (
    login_user,
    logout_user,
    register_user,
    update_current_profile,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: RegisterRequest) -> AuthSessionResponse:
    """Register a new customer account via Supabase Auth."""
    return register_user(payload)


@router.post("/login", response_model=AuthSessionResponse)
def login(payload: LoginRequest) -> AuthSessionResponse:
    """Sign in via Supabase Auth and return access token + verified profile."""
    return login_user(payload)


@router.post("/logout")
def logout(ctx: AuthenticatedContext = Depends(get_current_user)) -> dict[str, str]:
    """Revoke the caller's Supabase Auth session."""
    return logout_user(ctx.access_token)


@router.get("/me", response_model=AuthUser)
def read_current_user(
    ctx: AuthenticatedContext = Depends(get_current_user),
) -> AuthUser:
    """Return the verified profile for the caller's JWT token."""
    return ctx.user


@router.patch("/me", response_model=AuthUser)
def patch_current_user(
    payload: ProfileUpdateRequest,
    ctx: AuthenticatedContext = Depends(get_current_user),
) -> AuthUser:
    """Update the authenticated user's profile fields."""
    return update_current_profile(ctx, payload)


@router.get("/admin-check")
def admin_access_check(
    ctx: AuthenticatedContext = Depends(require_admin),
) -> dict[str, str]:
    """Verify admin RBAC enforcement."""
    return {"status": "authorized", "admin_id": ctx.user.id}
