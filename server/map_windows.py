"""Spatial/time windows for the immutable regional replay.

Tile payloads are independently cacheable. A link that intersects multiple
tiles keeps its directional ID and its complete original geometry. Clients
union links and event segments by ID before displaying them.
"""
from functools import lru_cache
import math
from fastapi import APIRouter, HTTPException, Response
from shapely.geometry import LineString, box
from .map_streets import public_graph

BUCKET_MINUTES = 15

def tile_bounds(z, x, y):
    if not 6 <= z <= 12:
        raise ValueError("Unsupported XYZ zoom")
    n = 2 ** z
    if not 0 <= x < n or not 0 <= y < n:
        raise ValueError("Invalid Web Mercator tile")
    def latitude(v):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * v / n))))
    return [x / n * 360 - 180, latitude(y + 1), (x + 1) / n * 360 - 180, latitude(y)]

def build_window_router(lookup):
    router = APIRouter()

    @router.post("/api/v1/drawing/street-route")
    def street_route(waypoints: list[list[float]]):
        try:
            return public_graph().via(waypoints)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(503, "The prepared street graph is missing.") from exc

    @router.get("/api/v1/map-window-manifest")
    def manifest():
        return {"version": 1, "crs": "EPSG:4326", "index": "Web Mercator XYZ",
                "bucketMinutes": BUCKET_MINUTES, "minZoom": 6, "maxZoom": 12,
                "timezone": "Asia/Kuala_Lumpur",
                "template": "/api/v1/runs/{runId}/map-tiles/{z}/{x}/{y}/{bucket}?period={period}"}

    @lru_cache(maxsize=1024)
    def spatial_links(run_id, z, x, y):
        region = box(*tile_bounds(z, x, y))
        return tuple(l["id"] for l in lookup(run_id)["links"] if len(l["coordinates"]) >= 2 and
                     region.intersects(LineString(l["coordinates"])))

    @router.get("/api/v1/runs/{run_id}/map-tiles/{z}/{x}/{y}/{bucket}")
    def window(run_id: str, z: int, x: int, y: int, bucket: int, response: Response,
               period: str = "am"):
        if period not in {"am", "pm", "offpeak"} or not 0 <= bucket < 120:
            raise HTTPException(422, "Invalid period or 15-minute service-day window")
        try:
            bounds = tile_bounds(z, x, y)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        # Only known runs can use or populate the cache.
        run = lookup(run_id)
        ids = set(spatial_links(run_id, z, x, y))
        metrics = [{"id": l["id"], "vehiclesPerHour": l["periods"][period]["vehiclesPerHour"],
                    "speedKph": l["periods"][period]["speedKph"], "byClass": l["periods"][period]["byClass"],
                    "geometrySource": l["geometrySource"]} for l in run["links"] if l["id"] in ids]
        lo = bucket * BUCKET_MINUTES
        hi = lo + BUCKET_MINUTES
        native = (run.get("engineProducts") or {}).get("matsim") or {}
        vehicles = []
        for v in native.get("vehicleSegments", []):
            segments = [s for s in v["segments"] if s["linkId"] in ids and
                        s["endMinute"] > lo and s["startMinute"] < hi]
            if segments:
                vehicles.append({**v, "segments": segments})
        response.headers["Cache-Control"] = "private, max-age=86400, immutable"
        return {"version": 1, "runId": run_id, "crs": "EPSG:4326", "bbox": bounds,
                "serviceDate": run["scenario"]["serviceDate"], "timezone": "Asia/Kuala_Lumpur",
                "period": period, "startMinute": lo, "endMinuteExclusive": hi,
                "units": {"flow": "vehicles/hour", "speed": "km/hour", "clock": "service-day minutes"},
                "sourceType": "modelled", "metrics": metrics,
                "native": {"source": "MATSim QSim", "weight": native.get("weight"),
                           "available": bool(native.get("vehicleSegments")), "vehicleSegments": vehicles}}
    return router
