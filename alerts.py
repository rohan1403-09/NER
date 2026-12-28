import asyncio, json
from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

try:
    from .core import current_user, err, haversine_km, is_phone, require_admin, valid_coords
    from .database import repositories as db
    from . import services
except ImportError:
    from core import current_user, err, haversine_km, is_phone, require_admin, valid_coords
    from database import repositories as db
    import services

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
LEVELS = ["info", "low", "moderate", "high", "critical"]

class AlertIn(BaseModel):
    level: str = ""; title: str = ""; body: str = ""
    lat: Optional[float] = None; lon: Optional[float] = None; radius_km: Optional[float] = None
class SmsIn(BaseModel):
    phone: str = ""; text: str = ""

@router.get("")
def list_alerts(lat: Optional[float] = None, lon: Optional[float] = None, user=Depends(current_user)):
    filters = None if user["role"] == "admin" else {"status": "active"}
    rows = db.rows("alerts", filters=filters, order="created_at", limit=100)
    for row in rows:
        row.update({"level": row.pop("severity"), "title": row.pop("alert_type"), "body": row.pop("message"),
                    "lat": row.pop("latitude"), "lon": row.pop("longitude")})
    if valid_coords(lat, lon):
        rows = [a for a in rows if a["lat"] is None or haversine_km(lat, lon, a["lat"], a["lon"]) <= (a["radius_km"] or 25)]
    return rows

@router.get("/stream", dependencies=[Depends(require_admin)])
async def stream():
    """Server-Sent Events: new alerts arrive here in real time."""
    q = services.subscribe()
    async def gen():
        try:
            yield "retry: 5000\n\n"
            while True:
                try:
                    alert = await asyncio.wait_for(q.get(), timeout=25)
                    yield f"data: {json.dumps(alert)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            services.unsubscribe(q)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@router.post("", status_code=201, dependencies=[Depends(require_admin)])
def publish(b: AlertIn):
    if b.level not in LEVELS: raise err(400, "level must be one of " + ", ".join(LEVELS))
    if not b.title.strip() or len(b.title) > 140: raise err(400, "title required (max 140 chars)")
    if b.lat is not None and (not valid_coords(b.lat, b.lon) or not (b.radius_km and 0 < b.radius_km <= 500)):
        raise err(400, "lat, lon and radius_km (1-500) must be valid")
    return services.create_alert(b.level, b.title.strip(), b.body[:500], b.lat, b.lon, b.radius_km)

@router.post("/message", dependencies=[Depends(require_admin)])
def one_off(b: SmsIn):
    if not is_phone(b.phone) or not b.text.strip(): raise err(400, "phone and text required")
    services.send_sms(b.phone, b.text[:300]); return {"sent": True}

@router.get("/inbox", dependencies=[Depends(require_admin)])
def inbox(user=Depends(current_user)):
    return db.rows("messages", filters={"user_id": user["id"]}, columns="id,alert_id,title,body,channel,status,is_read,created_at", order="created_at", limit=100)

@router.post("/inbox/{msg_id}/read", dependencies=[Depends(require_admin)])
def mark_read(msg_id: str, user=Depends(current_user)):
    db.update("messages", {"is_read": True}, filters={"id": msg_id, "user_id": user["id"]}); return {"ok": True}
