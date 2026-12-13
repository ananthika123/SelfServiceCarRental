"""Backward-compatible re-export for Supabase client creation."""

from app.db.supabase import get_authenticated_supabase_client, get_supabase_client

__all__ = ["get_supabase_client", "get_authenticated_supabase_client"]
