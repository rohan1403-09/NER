import logging

import bcrypt
from fastapi import APIRouter, Depends
from pydantic import BaseModel

try:
    from .core import current_user, err, is_email, now_ms, one, rate_limit, run, sign_token
    from . import services
except ImportError:
    from core import current_user, err, is_email, now_ms, one, rate_limit, run, sign_token
    import services

router = APIRouter(prefix="/api/auth", tags=["auth"])
strict = rate_limit(10, 600)
log = logging.getLogger(__name__)


class Register(BaseModel):
    name: str = ""
    email: str = ""
    password: str = ""
    location: str = ""


class EmailIn(BaseModel):
    email: str = ""


class Verify(BaseModel):
    email: str = ""
    otp: str = ""
    name: str = ""


def _otp_response(email):
    try:
        result = services.send_otp(email)
    except RuntimeError as exc:
        log.error("Email OTP delivery failed: %s", exc)
        raise err(502, "Unable to send an email OTP right now. Please try again shortly.") from exc
    if not result["ok"]:
        raise err(429, f"Please wait {result['retry_after']}s before requesting another OTP")
    return {"otpSent": True, **({"devOtp": result["dev_otp"]} if result["dev_otp"] else {})}


@router.post("/register", dependencies=[strict])
def register(b: Register):
    if not is_email(b.email):
        raise err(400, "Enter a valid email")
    if len(b.password) < 8 or len(b.password) > 72:
        raise err(400, "Password must be 8-72 characters")
    if not b.location.strip() or len(b.location) > 200:
        raise err(400, "Enter your location")

    email = b.email.strip().lower()
    existing = one("SELECT 1 FROM users WHERE verified=1 AND email=?", (email,))
    if existing:
        raise err(409, "An account with this email already exists. Use Login.")

    lat = lon = None
    try:
        results = services.geocode(b.location)
        if results:
            lat, lon = results[0]["lat"], results[0]["lon"]
    except Exception:
        pass

    password_hash = bcrypt.hashpw(b.password.encode(), bcrypt.gensalt(12)).decode()
    run("DELETE FROM users WHERE verified=0 AND email=?", (email,))
    run(
        "INSERT INTO users(email,password_hash,name,phone,location,lat,lon,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (email, password_hash, b.name.strip()[:80] or None, "email:" + email, b.location.strip(), lat, lon, now_ms()),
    )
    return _otp_response(email)


@router.post("/login", dependencies=[strict])
def login(b: EmailIn):
    email = b.email.strip().lower()
    if not is_email(email):
        raise err(400, "Enter a valid email")
    if not one("SELECT 1 FROM users WHERE email=? AND verified=1", (email,)):
        return {"otpSent": True}
    return _otp_response(email)


@router.post("/otp/resend", dependencies=[strict])
def resend(b: EmailIn):
    email = b.email.strip().lower()
    if not is_email(email):
        raise err(400, "Enter a valid email")
    if not one("SELECT 1 FROM users WHERE email=?", (email,)):
        return {"otpSent": True}
    return _otp_response(email)


@router.post("/otp/verify", dependencies=[strict])
def verify(b: Verify):
    email = b.email.strip().lower()
    if not is_email(email) or not (b.otp.isdigit() and len(b.otp) == 6):
        raise err(400, "Enter the 6-digit OTP")
    ok, message = services.verify_otp(email, b.otp)
    if not ok:
        raise err(401, message)
    user = one("SELECT * FROM users WHERE email=?", (email,))
    if not user:
        raise err(401, "Invalid OTP. Please try again.")
    run("UPDATE users SET verified=1, name=COALESCE(?,name) WHERE id=?",
        (b.name.strip()[:80] or None, user["id"]))
    return {"token": sign_token(user)}


@router.get("/me")
def me(user=Depends(current_user)):
    result = one("SELECT id,name,email,location,lat,lon FROM users WHERE id=?", (user["id"],))
    if not result:
        raise err(404, "User not found")
    return result
