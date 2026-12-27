import logging

import bcrypt
from fastapi import APIRouter, Depends
from pydantic import BaseModel

try:
    from .core import current_user, err, is_email, rate_limit, sign_token
    from .database import repositories as db
    from . import services
except ImportError:
    from core import current_user, err, is_email, rate_limit, sign_token
    from database import repositories as db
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
    existing = db.one("app_users", filters={"email": email, "verified": True})
    if existing:
        raise err(409, "An account with this email already exists. Use Login.")

    latitude = longitude = None
    try:
        results = services.geocode(b.location)
        if results:
            latitude, longitude = results[0]["lat"], results[0]["lon"]
    except Exception:
        pass

    password_hash = bcrypt.hashpw(b.password.encode(), bcrypt.gensalt(12)).decode()
    db.delete("app_users", filters={"email": email, "verified": False})
    db.insert("app_users", {"email": email, "password_hash": password_hash, "name": b.name.strip()[:80] or None,
                              "phone": "email:" + email, "location": b.location.strip(),
                              "latitude": latitude, "longitude": longitude})
    return _otp_response(email)


@router.post("/login", dependencies=[strict])
def login(b: EmailIn):
    email = b.email.strip().lower()
    if not is_email(email):
        raise err(400, "Enter a valid email")
    if not db.one("app_users", filters={"email": email, "verified": True}):
        return {"otpSent": True}
    return _otp_response(email)


@router.post("/otp/resend", dependencies=[strict])
def resend(b: EmailIn):
    email = b.email.strip().lower()
    if not is_email(email):
        raise err(400, "Enter a valid email")
    if not db.one("app_users", filters={"email": email}):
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
    user = db.one("app_users", filters={"email": email})
    if not user:
        raise err(401, "Invalid OTP. Please try again.")
    values = {"verified": True}
    if b.name.strip(): values["name"] = b.name.strip()[:80]
    db.update("app_users", values, filters={"id": user["id"]})
    return {"token": sign_token(user)}


@router.get("/me")
def me(user=Depends(current_user)):
    result = db.one("app_users", filters={"id": user["id"]}, columns="id,name,email,location,latitude,longitude")
    if not result:
        raise err(404, "User not found")
    return {**result, "lat": result.pop("latitude"), "lon": result.pop("longitude")}
