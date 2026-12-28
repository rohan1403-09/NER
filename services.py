"""Email/SMS OTP, GIS, keyless weather, risk model, alert dispatch and monitor."""
import asyncio, hashlib, hmac, logging, math, os, secrets, smtplib, threading, time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

try:
    from .core import (JWT_SECRET, PRODUCTION, UpstreamError, fetch_json, haversine_km, now_ms)
    from .database import repositories as db
except ImportError:
    from core import (JWT_SECRET, PRODUCTION, UpstreamError, fetch_json, haversine_km, now_ms)
    from database import repositories as db

log = logging.getLogger("trailsense")

# =============================== SMS ===============================
def send_sms(phone10: str, text: str, kind: str = "alert"):
    provider = os.getenv("SMS_PROVIDER", "console")
    to = "+91" + phone10
    try:
        if provider == "console":
            log.warning("[SMS:console] to %s: %s", to, text)
        elif provider == "twilio":
            sid, token = os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN")
            r = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", auth=(sid, token),
                           data={"To": to, "From": os.getenv("TWILIO_FROM"), "Body": text}, timeout=9)
            r.raise_for_status()
        elif provider == "msg91":
            # India needs DLT-registered templates; the template must define a variable named VAR1.
            tpl = os.getenv("MSG91_OTP_TEMPLATE_ID" if kind == "otp" else "MSG91_ALERT_TEMPLATE_ID")
            r = httpx.post("https://control.msg91.com/api/v5/flow/", headers={"authkey": os.getenv("MSG91_AUTH_KEY", "")},
                           json={"template_id": tpl, "recipients": [{"mobiles": "91" + phone10, "VAR1": text}]}, timeout=9)
            r.raise_for_status()
        else:
            raise ValueError("Unknown SMS_PROVIDER " + provider)
    except httpx.HTTPError as e:
        raise RuntimeError("SMS provider error: " + str(e)) from e

# =============================== OTP ===============================
OTP_TTL_MS, OTP_COOLDOWN_MS, OTP_MAX_ATTEMPTS = 5 * 60_000, 30_000, 5

def _email_provider():
    provider = os.getenv("EMAIL_MODE") or os.getenv("EMAIL_PROVIDER")
    if provider:
        return provider.strip().lower()
    if os.getenv("EMAIL_HOST") or os.getenv("SMTP_HOST") or os.getenv("SMTP_SERVER"):
        return "smtp"
    return "console"

def send_email(recipient, subject, text):
    provider = _email_provider()
    if provider == "console":
        log.warning("[EMAIL:console] to %s | %s\n%s", recipient, subject, text)
        return
    if provider == "brevo_api":
        api_key = os.getenv("BREVO_API_KEY")
        sender = os.getenv("EMAIL_FROM")
        if not api_key or not sender:
            raise RuntimeError("BREVO_API_KEY and EMAIL_FROM are required for Brevo API email")

        try:
            response = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": api_key, "accept": "application/json"},
                json={
                    "sender": {"email": sender},
                    "to": [{"email": recipient}],
                    "subject": subject,
                    "textContent": text,
                },
                timeout=12,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            status = exc.response.status_code if exc.response else None
            message = f"Brevo API request failed with status {status}" if status else "Brevo API request failed"
            raise RuntimeError(message) from exc
        return
    if provider != "smtp":
        raise RuntimeError("Unknown email provider " + provider)

    host = os.getenv("EMAIL_HOST") or os.getenv("SMTP_HOST") or os.getenv("SMTP_SERVER")
    username = os.getenv("EMAIL_USERNAME") or os.getenv("SMTP_USER") or os.getenv("SMTP_USERNAME")
    password = os.getenv("EMAIL_PASSWORD") or os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("EMAIL_FROM") or os.getenv("SMTP_FROM") or os.getenv("SENDER_EMAIL")
    if not host or not username or not password or not sender:
        raise RuntimeError("EMAIL_HOST, EMAIL_USERNAME, EMAIL_PASSWORD and EMAIL_FROM are required for SMTP email")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text)

    try:
        port = int(os.getenv("EMAIL_PORT") or os.getenv("SMTP_PORT", "587"))
        smtp_class = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
        with smtp_class(host, port, timeout=12) as smtp:
            if port != 465:
                smtp.starttls()
            smtp.login(username, password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        raise RuntimeError("Email provider error: " + str(exc)) from exc

def _hash(email, code):
    return hmac.new(JWT_SECRET.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()

def send_otp(email):
    now = datetime.now(timezone.utc)
    row = db.one("otps", filters={"email": email})
    if row:
        last = datetime.fromisoformat(row["last_sent"].replace("Z", "+00:00"))
        elapsed = (now - last).total_seconds() * 1000
        if elapsed < OTP_COOLDOWN_MS:
            return {"ok": False, "retry_after": math.ceil((OTP_COOLDOWN_MS - elapsed) / 1000)}
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.upsert("otps", {"email": email, "code_hash": _hash(email, code),
                         "expires_at": (now + timedelta(milliseconds=OTP_TTL_MS)).isoformat(),
                         "attempts": 0, "last_sent": now.isoformat()}, on_conflict="email")
    try:
        send_email(email, "Your Trail Sense verification code",
                   f"Your Trail Sense OTP is {code}. It is valid for 5 minutes. Do not share it.")
    except Exception:
        db.delete("otps", filters={"email": email})
        raise
    dev = (not PRODUCTION) and _email_provider() == "console"
    return {"ok": True, "dev_otp": code if dev else None}

def verify_otp(email, code):
    row = db.one("otps", filters={"email": email})
    if not row:
        return False, "No OTP requested for this email"
    if datetime.now(timezone.utc) > datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")):
        db.delete("otps", filters={"email": email})
        return False, "OTP expired. Request a new one."
    if row["attempts"] >= OTP_MAX_ATTEMPTS:
        db.delete("otps", filters={"email": email})
        return False, "Too many attempts. Request a new OTP."
    db.update("otps", {"attempts": row["attempts"] + 1}, filters={"email": email})
    if not hmac.compare_digest(_hash(email, code), row["code_hash"]):
        return False, "Invalid OTP. Please try again."
    db.delete("otps", filters={"email": email})
    return True, None

# =============================== GIS ===============================
def _ua():
    return {"User-Agent": os.getenv("GEOCODER_USER_AGENT", "TrailSense/1.0"), "Accept-Language": "en"}

def _photon_geocode(q):
    url = "https://photon.komoot.io/api/?" + urlencode({"q": q, "limit": 5})
    try:
        data = fetch_json(url, _ua(), ttl=600)
    except UpstreamError:
        return []

    matches = []
    for feature in data.get("features", []):
        properties = feature.get("properties") or {}
        coordinates = (feature.get("geometry") or {}).get("coordinates", [])
        if len(coordinates) < 2:
            continue
        locality = next((properties[key] for key in ("city", "town", "village", "municipality") if properties.get(key)), None)
        name = properties.get("name") or locality
        if not name:
            continue
        parts = []
        for part in (name, locality, properties.get("district"), properties.get("state"), properties.get("country")):
            if part and part not in parts:
                parts.append(part)
        matches.append((bool(locality), {
            "name": ", ".join(parts),
            "lat": float(coordinates[1]),
            "lon": float(coordinates[0]),
            "type": properties.get("type") or properties.get("osm_value"),
        }))
    matches.sort(key=lambda match: not match[0])
    return [match for _, match in matches]

def geocode(q):
    """Search worldwide with a typo-tolerant fallback and a final Open-Meteo lookup."""
    qs = urlencode({"format": "jsonv2", "limit": 5, "q": q})
    try:
        rows = fetch_json("https://nominatim.openstreetmap.org/search?" + qs, _ua(), ttl=600)
    except UpstreamError:
        rows = []
    if rows:
        return [{"name": r["display_name"], "lat": float(r["lat"]), "lon": float(r["lon"]), "type": r.get("type")} for r in rows]

    rows = _photon_geocode(q)
    if rows:
        return rows

    fallback_qs = urlencode({"name": q, "count": 5, "language": "en", "format": "json"})
    fallback = fetch_json("https://geocoding-api.open-meteo.com/v1/search?" + fallback_qs, ttl=600)
    return [{
        "name": ", ".join(filter(None, (r.get("name"), r.get("admin1"), r.get("country")))),
        "lat": float(r["latitude"]),
        "lon": float(r["longitude"]),
        "type": r.get("feature_code")
    } for r in fallback.get("results", [])]

def nearby_places(lat, lon, radius_km=25):
    places, seen = [], set()
    for category in ("hospital", "fire_station"):
        params = urlencode({
            "q": category.replace("_", " "),
            "lat": f"{lat:.5f}",
            "lon": f"{lon:.5f}",
            "limit": 50,
            "osm_tag": "amenity:" + category,
        })
        data = fetch_json("https://photon.komoot.io/api/?" + params, _ua(), ttl=600)
        for feature in data.get("features", []):
            properties = feature.get("properties") or {}
            coordinates = (feature.get("geometry") or {}).get("coordinates", [])
            if len(coordinates) < 2 or properties.get("osm_value") != category:
                continue
            place_lat, place_lon = float(coordinates[1]), float(coordinates[0])
            distance = haversine_km(lat, lon, place_lat, place_lon)
            if distance > radius_km:
                continue
            key = (category, properties.get("osm_id"), round(place_lat, 5), round(place_lon, 5))
            if key in seen:
                continue
            seen.add(key)
            default_name = "Hospital" if category == "hospital" else "Fire station"
            street = " ".join(filter(None, (properties.get("housenumber"), properties.get("street"))))
            address = ", ".join(filter(None, (
                street, properties.get("city"), properties.get("state"), properties.get("postcode")
            )))
            places.append({
                "id": f"{properties.get('osm_type')}/{properties.get('osm_id')}",
                "category": category,
                "name": properties.get("name") or properties.get("name:en") or default_name,
                "address": address,
                "lat": place_lat,
                "lon": place_lon,
                "distance_km": round(distance, 1),
            })
    places.sort(key=lambda place: place["distance_km"])
    return places

def reverse(lat, lon):
    r = fetch_json(f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat={lat}&lon={lon}", _ua(), ttl=600)
    return {"name": r.get("display_name"), "address": r.get("address", {})}

def elevations(points):
    """Open-Meteo elevation API (Copernicus DEM, ~90 m grid), no key needed."""
    lats = ",".join(f"{p[0]:.5f}" for p in points)
    lons = ",".join(f"{p[1]:.5f}" for p in points)
    return fetch_json(f"https://api.open-meteo.com/v1/elevation?latitude={lats}&longitude={lons}", ttl=86400)["elevation"]

def slope_at(lat, lon, d=250):
    """Slope (degrees) from central differences over a 250 m offset."""
    dlat = d / 111320
    dlon = d / (111320 * math.cos(math.radians(lat)))
    c, n, s, e, w = elevations([(lat, lon), (lat + dlat, lon), (lat - dlat, lon), (lat, lon + dlon), (lat, lon - dlon)])
    dzdy, dzdx = (n - s) / (2 * d), (e - w) / (2 * d)
    return {"elevation": c, "slope_deg": round(math.degrees(math.atan(math.hypot(dzdx, dzdy))), 1)}

# =============================== IMD + weather ===============================
def imd_city(city_id=None):
    """IMD has no single stable public API. This calls the city-weather endpoint from .env;
    verify it on mausam.imd.gov.in. For official district warnings / gridded data, request access via
    IMD's data supply portal and add that URL here."""
    base = os.getenv("IMD_CITY_URL")
    if not base:
        return None
    try:
        return fetch_json(base + str(city_id or os.getenv("IMD_DEFAULT_CITY_ID", "")), ttl=900)
    except Exception as e:
        return {"error": str(e)}

def conditions(lat, lon):
    """Rainfall and soil moisture from Open-Meteo (keyless); feeds the dashboard and the risk model."""
    d = fetch_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
                   "&current=temperature_2m,precipitation&hourly=precipitation,soil_moisture_3_to_9cm"
                   "&past_days=3&forecast_days=2&timezone=auto" % (lat, lon), ttl=600)
    hourly = d.get("hourly", {})
    times = hourly.get("time", [])
    rain = hourly.get("precipitation", [])
    soil = hourly.get("soil_moisture_3_to_9cm", [])
    if not times or not rain:
        raise UpstreamError("Open-Meteo returned no hourly weather data")
    key = d["current"]["time"][:13] + ":00"
    i = times.index(key) if key in times else min(71, len(times) - 1)
    total = lambda a, b: round(sum(v or 0 for v in rain[max(a, 0):b]), 1)
    sm = soil[i] if i < len(soil) else None
    return {
        "temperature_c": d["current"].get("temperature_2m"),
        "observed_at": d["current"].get("time"),
        "rainfall_mm_per_hr": d["current"].get("precipitation") or rain[i] or 0,
        "rain_24h": total(i - 23, i + 1), "rain_72h": total(i - 71, i + 1), "rain_next_24h": total(i + 1, i + 25),
        "soil_moisture_pct": None if sm is None else round(min(100, sm / 0.45 * 100)),
        "source": "open-meteo",
    }

# =============================== keyless weather history ===============================
def gibs_layers(date=None):
    """NASA GIBS tile templates (keyless) for map overlays in Leaflet/OpenLayers/Mapbox."""
    day = date or (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    t = lambda layer, ext: f"https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{layer}/default/{day}/GoogleMapsCompatible_Level6/{{z}}/{{y}}/{{x}}.{ext}"
    return {"date": day, "layers": [
        {"id": "imerg_rain", "name": "GPM IMERG precipitation rate", "tiles": t("IMERG_Precipitation_Rate", "png")},
        {"id": "true_color", "name": "VIIRS true colour", "tiles": t("VIIRS_SNPP_CorrectedReflectance_TrueColor", "jpg")}]}

def imerg_daily(lat, lon, days=14):
    """NASA POWER daily point data: GPM IMERG satellite rainfall (mm/day). Usually lags a few days."""
    f = lambda dt: dt.strftime("%Y%m%d")
    end = datetime.now(timezone.utc); start = end - timedelta(days=days)
    d = fetch_json("https://power.larc.nasa.gov/api/temporal/daily/point?parameters=IMERG_PRECTOT&community=AG"
                   f"&longitude={lon}&latitude={lat}&start={f(start)}&end={f(end)}&format=JSON", ttl=3 * 3600)
    raw = d["properties"]["parameter"].get("IMERG_PRECTOT", {})
    return [{"date": f"{k[:4]}-{k[4:6]}-{k[6:]}", "mm": v} for k, v in raw.items() if v > -900]   # -999 = missing

# =============================== risk model ===============================
def _tier(v, tiers):
    for lo, pts in tiers:
        if v >= lo:
            return pts
    return 0

def assess(lat, lon):
    """Return a heuristic score on a 0-50 scale, preserving the existing risk tiers."""
    w = conditions(lat, lon)
    try:
        terrain = slope_at(lat, lon)
    except Exception:
        terrain = None
    nearby = sum(1 for r in db.rows("reports", filters={"status": "verified"}, limit=500)
                 if haversine_km(lat, lon, r["latitude"], r["longitude"]) <= 10)
    factors = {
        "rain_24h": _tier(w["rain_24h"], [(100, 35), (50, 26), (25, 16), (10, 8)]),
        "rain_72h": _tier(w["rain_72h"], [(200, 20), (100, 12), (50, 6)]),
        "soil": _tier(w["soil_moisture_pct"] or 0, [(85, 20), (70, 12), (55, 6)]),
        "slope": _tier(terrain["slope_deg"], [(30, 20), (20, 12), (10, 5)]) if terrain else 0,
        "reports": min(15, nearby * 5),
    }
    raw_score = min(100, sum(factors.values()))
    score = (raw_score + 1) // 2
    level = "critical" if raw_score >= 75 else "high" if raw_score >= 50 else "moderate" if raw_score >= 25 else "low"
    return {"level": level, "score": score, "factors": factors, "inputs": {**w, **(terrain or {}), "verified_reports_nearby": nearby}}

# =============================== alerts ===============================
SMS_LEVELS = {"high", "critical"}
_subscribers: set = set()
_loop = None

def set_loop(loop):
    global _loop
    _loop = loop

def subscribe():
    q = asyncio.Queue(maxsize=100); _subscribers.add(q); return q

def unsubscribe(q):
    _subscribers.discard(q)

def _publish(alert):
    if _loop:
        for q in list(_subscribers):
            _loop.call_soon_threadsafe(lambda q=q: q.put_nowait(alert) if not q.full() else None)

def publish_map_update(kind):
    _publish({"type": "map_update", "kind": kind, "created_at": now_ms()})

def create_alert(level, title, body="", lat=None, lon=None, radius_km=None, source="admin"):
    saved = db.insert("alerts", {"alert_type": title, "severity": level, "message": body,
                                  "latitude": lat, "longitude": lon, "radius_km": radius_km, "source": source})
    alert = dict(id=saved["id"], level=level, title=title, body=body, lat=lat, lon=lon, radius_km=radius_km, source=source, created_at=saved["created_at"])

    users = [u for u in db.rows("user_profiles", filters={"email_verified": True}, columns="id,phone,latitude,longitude")
             if lat is None or radius_km is None or (u["latitude"] is not None and haversine_km(lat, lon, u["latitude"], u["longitude"]) <= radius_km)]
    for u in users:
        status = "in-app"
        if level in SMS_LEVELS:
            try:
                send_sms(u["phone"], f"[Trail Sense {level.upper()}] {title}. {body}"[:300]); status = "sms-sent"
            except Exception as e:
                log.error("SMS failed for user %s: %s", u["id"], e); status = "sms-failed"
        db.insert("messages", {"user_id": u["id"], "alert_id": saved["id"], "title": title, "body": body,
                               "channel": "sms+app" if level in SMS_LEVELS else "app", "status": status})
    _publish(alert)
    return {"alert": alert, "recipients": len(users)}

# =============================== background monitor ===============================
def _monitor_once():
    cells, seen = [], set()
    for user in db.rows("user_profiles", filters={"email_verified": True}, columns="latitude,longitude", limit=500):
        if user["latitude"] is None: continue
        cell = (round(user["latitude"], 1), round(user["longitude"], 1))
        if cell not in seen: seen.add(cell); cells.append({"la": cell[0], "lo": cell[1]})
    for c in cells:
        try:
            r = assess(c["la"], c["lo"])
            if r["level"] not in ("high", "critical"):
                continue
            recent = db.rows("alerts", filters={"source": "auto"}, columns="latitude,longitude", limit=100)
            if any(a["latitude"] is not None and haversine_km(a["latitude"], a["longitude"], c["la"], c["lo"]) < 15 for a in recent):
                continue
            i = r["inputs"]
            create_alert(r["level"], f"Landslide risk {r['level'].upper()} in your area",
                         f"Rain 24h: {i['rain_24h']} mm, soil moisture: {i['soil_moisture_pct']}%. Avoid steep slopes and check road status.",
                         c["la"], c["lo"], 15, "auto")
        except Exception as e:
            log.error("Monitor cell %s failed: %s", c, e)
        time.sleep(1.5)       # be polite to free upstream APIs

def start_monitor():
    if os.getenv("MONITOR_ENABLED", "true") == "false":
        return
    every = max(5, int(os.getenv("MONITOR_INTERVAL_MIN", "30"))) * 60
    def loop():
        while True:
            time.sleep(every)
            try: _monitor_once()
            except Exception as e: log.error("Monitor error: %s", e)
    threading.Thread(target=loop, daemon=True).start()
    log.warning("Risk monitor running every %s min", every // 60)
