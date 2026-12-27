"""Supabase persistence layer for Trail Sense."""

from .supabase_client import SupabaseUnavailable, client, configured

__all__ = ["SupabaseUnavailable", "client", "configured"]
