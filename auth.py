import logging

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel

try:
    from supabase_auth.errors import AuthError, AuthRetryableError
except ImportError:
    try:
        from gotrue.errors import AuthError, AuthRetryableError  # type: ignore
    except ImportError:
        AuthError = Exception  # type: ignore
        AuthRetryableError = Exception  # type: ignore

try:
    from .core import current_user, err, is_email, rate_limit
    from .database import repositories as db
    from .database.supabase_client import SupabaseUnavailable, auth_client
except ImportError:
    from core import current_user, err, is_email, rate_limit
    from database import repositories as db
    from database.supabase_client import SupabaseUnavailable, auth_client

router = APIRouter(prefix="/api/auth", tags=["auth"])
strict = rate_limit(10, 600)
log = logging.getLogger(__name__)


class Register(BaseModel):
    name: str = ""
    email: str = ""
    password: str = ""
    location: str = ""


class Login(BaseModel):
    email: str = ""
    password: str = ""


class EmailIn(BaseModel):
    email: str = ""


class Verify(BaseModel):
    email: str = ""
    otp: str = ""


class Logout(BaseModel):
    refresh_token: str = ""


def _auth_failure(exc: Exception, action: str):
    log.warning("Supabase Auth %s failed: %s", action, exc)
    if isinstance(exc, AuthRetryableError) and AuthRetryableError is not Exception:
        raise err(503, "Authentication service is unavailable. Try again shortly.") from exc
    return err(400, str(exc) or "Authentication request failed. Check your details and try again.")


def _user_token(response):
    session = response.session
    return (
        {
            "token": session.access_token,
            "refreshToken": session.refresh_token,
        }
        if session
        else None
    )


def _sync_profile(user, fallback_email: str = "", name: str = "", location: str = ""):
    meta = getattr(user, "user_metadata", None) or {}
    payload = {
        "email": (getattr(user, "email", None) or fallback_email).strip().lower(),
        "full_name": name or meta.get("name") or "",
        "location": location or meta.get("location") or "",
        "email_verified": True,
    }
    try:
        existing = db.one("user_profiles", filters={"id": user.id})
        if existing:
            db.update("user_profiles", {"email_verified": True}, filters={"id": user.id})
        else:
            db.insert("user_profiles", {"id": user.id, **payload})
    except Exception as exc:
        log.warning("Failed to sync user_profiles for %s: %s", user.id, exc)


@router.post("/register", dependencies=[strict])
def register(b: Register):
    email = b.email.strip().lower()
    name = b.name.strip()[:80]
    location = b.location.strip()[:200]
    if not is_email(email):
        raise err(400, "Enter a valid email")
    if len(b.password) < 8 or len(b.password) > 72:
        raise err(400, "Password must be 8-72 characters")
    if not location:
        raise err(400, "Enter your location")
    try:
        response = auth_client().auth.sign_up(
            {
                "email": email,
                "password": b.password,
                "options": {"data": {"name": name, "location": location}},
            }
        )
    except SupabaseUnavailable as exc:
        log.error("Supabase Auth is not configured: %s", exc)
        raise err(503, "Authentication service is unavailable") from exc
    except AuthError as exc:
        raise _auth_failure(exc, "sign-up")
    if not response.user:
        raise err(502, "Could not create the account. Try again shortly.")

    session = _user_token(response)
    if session:
        _sync_profile(response.user, fallback_email=email, name=name, location=location)
        return {"otpSent": False, **session}
    return {"otpSent": True}


@router.post("/login", dependencies=[strict])
def login(b: Login):
    email = b.email.strip().lower()
    if not is_email(email):
        raise err(400, "Enter a valid email")
    if not b.password:
        raise err(400, "Enter your password")
    try:
        response = auth_client().auth.sign_in_with_password(
            {"email": email, "password": b.password}
        )
    except SupabaseUnavailable as exc:
        log.error("Supabase Auth is not configured: %s", exc)
        raise err(503, "Authentication service is unavailable") from exc
    except AuthError as exc:
        log.warning("Supabase Auth sign-in failed: %s", exc)
        if isinstance(exc, AuthRetryableError) and AuthRetryableError is not Exception:
            raise err(503, "Authentication service is unavailable. Try again shortly.") from exc
        raise err(401, str(exc) or "Invalid email or password")
    session = _user_token(response)
    if not response.user or not session:
        raise err(401, "Invalid email or password")
    _sync_profile(response.user, fallback_email=email)
    return session


@router.post("/otp/resend", dependencies=[strict])
def resend(b: EmailIn):
    email = b.email.strip().lower()
    if not is_email(email):
        raise err(400, "Enter a valid email")
    try:
        auth_client().auth.resend({"type": "signup", "email": email})
    except SupabaseUnavailable as exc:
        log.error("Supabase Auth is not configured: %s", exc)
        raise err(503, "Authentication service is unavailable") from exc
    except AuthError as exc:
        raise _auth_failure(exc, "verification resend")
    return {"otpSent": True}


@router.post("/otp/verify", dependencies=[strict])
def verify(b: Verify):
    email = b.email.strip().lower()
    if not is_email(email) or not (b.otp.isdigit() and len(b.otp) == 6):
        raise err(400, "Enter the 6-digit OTP")
    try:
        response = auth_client().auth.verify_otp(
            {"email": email, "token": b.otp, "type": "signup"}
        )
    except SupabaseUnavailable as exc:
        log.error("Supabase Auth is not configured: %s", exc)
        raise err(503, "Authentication service is unavailable") from exc
    except AuthError as exc:
        log.warning("Supabase Auth verification failed: %s", exc)
        if isinstance(exc, AuthRetryableError) and AuthRetryableError is not Exception:
            raise err(503, "Authentication service is unavailable. Try again shortly.") from exc
        raise err(401, str(exc) or "Invalid or expired verification code")
    session = _user_token(response)
    if not response.user or not session:
        raise err(401, "Invalid or expired verification code")
    _sync_profile(response.user, fallback_email=email)
    return session


@router.post("/logout")
def logout(
    b: Logout,
    authorization: str = Header(None),
    user=Depends(current_user),
):
    if not b.refresh_token:
        raise err(400, "Session refresh token is required")
    token = authorization[7:]
    try:
        client = auth_client()
        client.auth.set_session(token, b.refresh_token)
        client.auth.sign_out()
    except SupabaseUnavailable as exc:
        log.error("Supabase Auth is not configured: %s", exc)
        raise err(503, "Authentication service is unavailable") from exc
    except AuthError as exc:
        raise _auth_failure(exc, "sign-out")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return {
        "id": user["id"],
        "name": user["full_name"],
        "email": user["email"],
        "location": user["location"],
        "lat": user["latitude"],
        "lon": user["longitude"],
        "role": user["role"],
        "district": user["district"],
        "state": user["state"],
    }

