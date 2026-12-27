"""Environmental aliases backed by the keyless weather provider."""

from fastapi import APIRouter, Query

try:
    from . import services
except ImportError:
    import services

router = APIRouter(prefix="/api/environment", tags=["environment"])
LAT = Query(..., ge=-90, le=90)
LON = Query(..., ge=-180, le=180)


@router.get("/soil-moisture")
def soil_moisture(lat: float = LAT, lon: float = LON):
    weather = services.conditions(lat, lon)
    return {"source": weather["source"], "soil_moisture_pct": weather["soil_moisture_pct"]}


@router.get("/rainfall")
def rainfall(lat: float = LAT, lon: float = LON, period_hours: int = Query(24, ge=1, le=168)):
    weather = services.conditions(lat, lon)
    hours = min(period_hours, 72)
    rainfall = weather["rain_24h"] if hours <= 24 else weather["rain_72h"]
    return {
        "source": weather["source"],
        "period_hours": hours,
        "rainfall_mm": rainfall,
        "rainfall_rate_mm_per_hr": weather["rainfall_mm_per_hr"],
    }


@router.get("/terrain")
def terrain(lat: float = LAT, lon: float = LON):
    return services.slope_at(lat, lon)
