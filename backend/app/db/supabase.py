"""Supabase client helpers honoring RLS and user JWT tokens."""

from supabase import Client, ClientOptions, create_client

from app.core.config import get_settings


def get_supabase_client() -> Client:
    """Create a base Supabase client using configured project URL and anon/key."""
    settings = get_settings()
    if not settings.is_supabase_configured:
        raise RuntimeError("SUPABASE_URL or SUPABASE_KEY is missing from .env")
    return create_client(settings.supabase_url, settings.supabase_key)


def get_authenticated_supabase_client(access_token: str) -> Client:
    """Create a Supabase client scoped to the caller's JWT for PostgREST and Storage RLS."""
    settings = get_settings()
    if not settings.is_supabase_configured:
        raise RuntimeError("SUPABASE_URL or SUPABASE_KEY is missing from .env")
    if not access_token:
        return get_supabase_client()

    options = ClientOptions(
        headers={"Authorization": f"Bearer {access_token}"}
    )
    client = create_client(
        settings.supabase_url, settings.supabase_key, options=options
    )
    client.postgrest.auth(access_token)
    return client
