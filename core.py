"""Config, database, helpers, auth dependencies."""
import hmac, math, os, threading, time
from collections import defaultdict, deque
from pathlib import Path

import httpx, jwt
from dotenv import load_dotenv
from fastapi import Depends, Header, HTTPException, Request
try:
    from .database.supabase_client import SupabaseUnavailable, configured as supabase_configured
except ImportError:
    from database.supabase_client import SupabaseUnavailable, configured as supabase_configured

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "")
if len(JWT_SECRET) < 32:
    raise RuntimeError("Set JWT_SECRET (32+ chars) in .env")
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
PRODUCTION = os.getenv("ENV", "development") == "production"

BASE = Path(__file__).resolve().parent.parent
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", BASE / "uploads")); UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

def require_supabase():
    """Fail fast when the required Supabase backend has not been configured."""
    if not supabase_configured():
        raise SupabaseUnavailable("Configure Supabase before starting Trail Sense; see database/schema.sql")

now_ms = lambda: int(time.time() * 1000)
now_iso = lambda: __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()

# ---------------- helpers ----------------
class UpstreamError(Exception):
    pass

_cache, _cache_lock = {}, threading.Lock()

def fetch_json(url, headers=None, ttl=0):
    """GET JSON from a third-party API with timeout and optional in-memory cache (ttl seconds)."""
    if ttl:
        with _cache_lock:
            hit = _cache.get(url)
            if hit and hit[0] > time.time():
                return hit[1]
    try:
        r = httpx.get(url, headers=headers, timeout=9.0, follow_redirects=True)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise UpstreamError(str(e)) from e
    if ttl:
        with _cache_lock:
            _cache[url] = (time.time() + ttl, data)
    return data

def haversine_km(lat1, lon1, lat2, lon2):
    r = math.pi / 180
    a = math.sin((lat2 - lat1) * r / 2) ** 2 + math.cos(lat1 * r) * math.cos(lat2 * r) * math.sin((lon2 - lon1) * r / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))

import re
def is_phone(p): return bool(re.fullmatch(r"[6-9]\d{9}", str(p or "")))          # Indian mobile
def is_email(e): return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", str(e or ""))) and len(e) <= 254
def valid_coords(lat, lon):
    return lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180

def err(status, message):
    return HTTPException(status_code=status, detail=message)

# ---------------- rate limiting (in-memory, per IP + path; use Redis if you run several workers) ----------------
_hits = defaultdict(deque)
def rate_limit(limit, window_s):
    def dep(request: Request):
        key = (request.client.host if request.client else "?", request.url.path)
        dq, t = _hits[key], time.time()
        while dq and dq[0] < t - window_s:
            dq.popleft()
        if len(dq) >= limit:
            raise err(429, "Too many requests. Try again later.")
        dq.append(t)
    return Depends(dep)

# ---------------- auth ----------------
def sign_token(user):
    return jwt.encode({"sub": str(user["id"]), "phone": user["phone"], "exp": int(time.time()) + 7 * 86400}, JWT_SECRET, algorithm="HS256")

def current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise err(401, "Login required")
    try:
        data = jwt.decode(authorization[7:], JWT_SECRET, algorithms=["HS256"])
        return {"id": data["sub"], "phone": data["phone"]}
    except (jwt.PyJWTError, KeyError, ValueError):
        raise err(401, "Invalid or expired token")

def require_admin(x_admin_key: str = Header(None)):
    if not ADMIN_API_KEY or not hmac.compare_digest((x_admin_key or "").encode(), ADMIN_API_KEY.encode()):
        raise err(403, "Admin only")
