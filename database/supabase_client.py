"""Single, backend-only Supabase client factory."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

try:
    from supabase import create_client
except ImportError:  # pragma: no cover - handled as a deployment configuration error
    create_client = None

log = logging.getLogger("trailsense.supabase")
_lock = threading.Lock()
_client: Any | None = None


class SupabaseUnavailable(RuntimeError):
    pass


def configured() -> bool:
    return bool(os.getenv("SUPABASE_URL", "").strip() and os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip())


def client() -> Any:
    """Return the singleton service-role client; it is never imported by the frontend."""
    global _client
    if _client is not None:
        return _client
    if create_client is None:
        raise SupabaseUnavailable("The supabase package is not installed")
    url = os.getenv("SUPABASE_URL", "").strip()
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not service_key:
        raise SupabaseUnavailable("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured on the backend")
    with _lock:
        if _client is None:
            _client = create_client(url, service_key)
            log.info("Supabase client configured")
    return _client


def auth_client() -> Any:
    """Create an isolated public-key client for one user's Auth request."""
    if create_client is None:
        raise SupabaseUnavailable("The supabase package is not installed")
    url = os.getenv("SUPABASE_URL", "").strip()
    anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    key = (
        anon_key
        if anon_key.startswith("eyJ")
        else os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )
    if not url or not key:
        raise SupabaseUnavailable(
            "SUPABASE_URL and SUPABASE_ANON_KEY or SUPABASE_SERVICE_ROLE_KEY must be configured on the backend"
        )
    return create_client(url, key)


def reset_for_tests() -> None:
    global _client
    with _lock:
        _client = None
