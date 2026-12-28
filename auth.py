import base64
import hashlib
import hmac
import json
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken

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
    from .core import JWT_SECRET, current_user, err, is_email, rate_limit
    from .database import repositories as db
    from .database.supabase_client import SupabaseUnavailable, auth_client
    from . import services
except ImportError:
    from core import JWT_SECRET, current_user, err, is_email, rate_limit
    from database import repositories as db
    from database.supabase_client import SupabaseUnavailable, auth_client
    import services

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


class LoginOtpVerify(BaseModel):
    challenge_id: str = ""
    otp: str = ""


class LoginOtpResend(BaseModel):
    challenge_id: str = ""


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


def _login_otp_hash(challenge_id: str, email: str, code: str) -> str:
    value = f"login:{challenge_id}:{email}:{code}".encode()
    return hmac.new(JWT_SECRET.encode(), value, hashlib.sha256).hexdigest()


def _session_fernet() -> Fernet:
    key_material = b"trailsense-login-session:" + JWT_SECRET.encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(key_material).digest())
    return Fernet(key)


def _send_login_otp(email: str, code: str) -> None:
    if services._email_provider() == "console":
        raise RuntimeError("A real email provider must be configured for email verification")
    services.send_email(
        email,
        "Your Trail Sense verification code",
        f"Your verification code is {code}. It expires in 5 minutes. Do not share it.",
    )


def _create_login_challenge(user, email: str, session) -> str:
    email = (getattr(user, "email", None) or email).strip().lower()
    challenge_id = str(uuid.uuid4())
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = datetime.now(timezone.utc)
    encrypted_session = _session_fernet().encrypt(
        json.dumps(
            {
                "token": session.access_token,
                "refreshToken": session.refresh_token or "",
            },
            separators=(",", ":"),
        ).encode()
    ).decode("ascii")
    db.upsert(
        "login_otp_challenges",
        {
            "user_id": user.id,
            "challenge_id": challenge_id,
            "email": email,
            "code_hash": _login_otp_hash(challenge_id, email, code),
            "session_ciphertext": encrypted_session,
            "attempts": 0,
            "expires_at": (now + timedelta(milliseconds=services.OTP_TTL_MS)).isoformat(),
            "last_sent": now.isoformat(),
        },
        on_conflict="user_id",
    )
    try:
        _send_login_otp(email, code)
    except RuntimeError as exc:
        db.delete("login_otp_challenges", filters={"user_id": user.id})
        log.error("Email verification code could not be sent: %s", exc)
        raise err(503, "Could not send an email verification code. Try again shortly.") from exc
    return challenge_id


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

    session = getattr(response, "session", None)
    if session:
        challenge_id = _create_login_challenge(response.user, email, session)
        _sync_profile(response.user, fallback_email=email, name=name, location=location)
        return {"otpSent": True, "otpFlow": "session", "challengeId": challenge_id}
    return {"otpSent": True, "otpFlow": "signup"}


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
    session = getattr(response, "session", None)
    if not response.user or not session:
        raise err(401, "Invalid email or password")
    _sync_profile(response.user, fallback_email=email)
    return {
        "otpSent": True,
        "challengeId": _create_login_challenge(response.user, email, session),
    }


@router.post("/login/otp/verify", dependencies=[rate_limit(10, 600)])
def verify_login_otp(b: LoginOtpVerify):
    if not b.challenge_id or not (b.otp.isdigit() and len(b.otp) == 6):
        raise err(400, "Enter the 6-digit login verification code")
    challenge = db.one("login_otp_challenges", filters={"challenge_id": b.challenge_id})
    if not challenge:
        raise err(401, "Login verification expired. Sign in again.")

    user_id = challenge["user_id"]
    now = datetime.now(timezone.utc)
    expires_at = datetime.fromisoformat(challenge["expires_at"].replace("Z", "+00:00"))
    if now >= expires_at:
        db.delete("login_otp_challenges", filters={"user_id": user_id})
        raise err(401, "Login verification expired. Sign in again.")
    if challenge["attempts"] >= services.OTP_MAX_ATTEMPTS:
        db.delete("login_otp_challenges", filters={"user_id": user_id})
        raise err(429, "Too many incorrect codes. Sign in again to request a new code.")

    db.update(
        "login_otp_challenges",
        {"attempts": challenge["attempts"] + 1},
        filters={"user_id": user_id},
    )
    expected_hash = _login_otp_hash(
        challenge["challenge_id"], challenge["email"], b.otp
    )
    if not hmac.compare_digest(expected_hash, challenge["code_hash"]):
        raise err(401, "Invalid login verification code")

    try:
        session = json.loads(
            _session_fernet().decrypt(challenge["session_ciphertext"].encode()).decode()
        )
        if not session.get("token"):
            raise ValueError("Login session payload is incomplete")
    except (InvalidToken, UnicodeDecodeError, ValueError, AttributeError) as exc:
        db.delete("login_otp_challenges", filters={"user_id": user_id})
        log.error("Pending login session could not be decrypted")
        raise err(401, "Login verification expired. Sign in again.") from exc

    db.delete("login_otp_challenges", filters={"user_id": user_id})
    return session


@router.post("/login/otp/resend", dependencies=[rate_limit(5, 600)])
def resend_login_otp(b: LoginOtpResend):
    if not b.challenge_id:
        raise err(400, "Sign in again to request a new login verification code")
    challenge = db.one("login_otp_challenges", filters={"challenge_id": b.challenge_id})
    if not challenge:
        raise err(401, "Login verification expired. Sign in again.")

    now = datetime.now(timezone.utc)
    expires_at = datetime.fromisoformat(challenge["expires_at"].replace("Z", "+00:00"))
    if now >= expires_at:
        db.delete("login_otp_challenges", filters={"user_id": challenge["user_id"]})
        raise err(401, "Login verification expired. Sign in again.")
    last_sent = datetime.fromisoformat(challenge["last_sent"].replace("Z", "+00:00"))
    elapsed_ms = (now - last_sent).total_seconds() * 1000
    if elapsed_ms < services.OTP_COOLDOWN_MS:
        retry_after = int((services.OTP_COOLDOWN_MS - elapsed_ms + 999) // 1000)
        raise err(429, f"Wait {retry_after} seconds before requesting another code")

    code = f"{secrets.randbelow(1_000_000):06d}"
    db.update(
        "login_otp_challenges",
        {
            "code_hash": _login_otp_hash(challenge["challenge_id"], challenge["email"], code),
            "attempts": 0,
            "expires_at": (now + timedelta(milliseconds=services.OTP_TTL_MS)).isoformat(),
            "last_sent": now.isoformat(),
        },
        filters={"user_id": challenge["user_id"]},
    )
    try:
        _send_login_otp(challenge["email"], code)
    except RuntimeError as exc:
        db.delete("login_otp_challenges", filters={"user_id": challenge["user_id"]})
        log.error("Email verification code could not be resent: %s", exc)
        raise err(503, "Could not send an email verification code. Try again shortly.") from exc
    return {"otpSent": True}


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

