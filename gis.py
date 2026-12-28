from typing import Optional

from fastapi import APIRouter, Depends, Query

try:
    from .core import current_user, err, haversine_km, rate_limit, require_admin, valid_coords
    from .database import repositories as db
    from .database.landslide_data import build_history_geojson
    from . import services
except ImportError:
    from core import current_user, err, haversine_km, rate_limit, require_admin, valid_coords
    from database import repositories as db
    from database.landslide_data import build_history_geojson
    import services

router = APIRouter(prefix="/api/gis", tags=["gis"])
LAT = Query(..., ge=-90, le=90); LON = Query(..., ge=-180, le=180)

@router.get("/geocode")
def geocode(q: str = Query(..., min_length=2, max_length=200)): return services.geocode(q)

@router.get("/reverse")
def reverse(lat: float = LAT, lon: float = LON): return services.reverse(lat, lon)

@router.get("/terrain")
def terrain(lat: float = LAT, lon: float = LON): return services.slope_at(lat, lon)

@router.get("/risk", dependencies=[Depends(require_admin)])
def risk(lat: float = LAT, lon: float = LON): return services.assess(lat, lon)

# GeoJSON layers for any web map (Leaflet, Mapbox, OpenLayers, Google Maps data layer)
def _nearby(rows, lat, lon, radius_km):
    if lat is None and lon is None:
        return rows
    if not valid_coords(lat, lon):
        raise err(400, "Provide both lat and lon to filter nearby map features")
    return [row for row in rows if haversine_km(lat, lon, row["lat"], row["lon"]) <= radius_km]

@router.get("/geojson/reports")
def geo_reports(
    lat: Optional[float] = Query(None, ge=-90, le=90),
    lon: Optional[float] = Query(None, ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=500),
    user=Depends(current_user),
):
    admin = user["role"] == "admin"
    filters = None if admin else {"status": "verified"}
    rows = db.rows("reports", filters=filters, order="created_at", limit=500)
    rows = [
        {**r, "lat": r["latitude"], "lon": r["longitude"]}
        for r in rows
        if r["status"] in (("pending", "verified") if admin else ("verified",))
    ]
    rows = _nearby(rows, lat, lon, radius_km)
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
         "properties": {k: r[k] for k in ("id", "category", "description", "location", "status", "created_at")}} for r in rows]}

@router.get("/geojson/alerts")
def geo_alerts(
    lat: Optional[float] = Query(None, ge=-90, le=90),
    lon: Optional[float] = Query(None, ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=500),
    user=Depends(current_user),
):
    filters = None if user["role"] == "admin" else {"status": "active"}
    rows = db.rows("alerts", filters=filters, order="created_at", limit=500)
    rows = [{**r, "lat": r["latitude"], "lon": r["longitude"], "level": r["severity"], "title": r["alert_type"]}
            for r in rows if r.get("latitude") is not None]
    if lat is None and lon is None:
        nearby = rows
    else:
        if not valid_coords(lat, lon):
            raise err(400, "Provide both lat and lon to filter nearby map features")
        nearby = [
            row for row in rows
            if haversine_km(lat, lon, row["lat"], row["lon"]) <= radius_km + (row["radius_km"] or 0)
        ]
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [a["lon"], a["lat"]]},
         "properties": {k: a[k] for k in ("id", "level", "title", "radius_km")}} for a in nearby]}

@router.get("/geojson/history", dependencies=[Depends(current_user)])
def geo_historical_landslide_data():
    rows = db.rows(
        "landslide_reference_records",
        columns="source_file,data,state,latitude,longitude,location_precision",
        limit=1000,
        descending=False,
    )
    return build_history_geojson(rows)

@router.get("/geojson/places", dependencies=[rate_limit(10, 60)])
def geo_places(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=50),
):
    places = services.nearby_places(lat, lon, radius_km)
    return {"type": "FeatureCollection", "features": [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [place["lon"], place["lat"]]},
            "properties": {
                key: place[key] for key in ("id", "category", "name", "address", "distance_km")
            },
        }
        for place in places
    ]}
