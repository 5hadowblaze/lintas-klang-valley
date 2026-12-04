"""Versioned scenario and model input contract. All clock values are KL service minutes."""
import json
import math
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARAMS = json.loads((ROOT / "model/parameters.json").read_text())
PERIODS = {"am": (3, .22, 480), "pm": (3, .24, 1020), "offpeak": (18, .54, 780)}
MODES = ("walk", "wheelchair", "cycle", "bike_transit", "bus", "transit", "motorcycle", "car", "taxi", "micromobility")
BOUNDS = {
    "feeder_frequency": (.25, 8), "rail_frequency": (.25, 8),
    "bus_lane": (0, 1), "crossing": (0, 1), "step_free": (0, 1),
    "cycle_route": (0, 1), "taxi_pickup": (0, 1), "new_station": (0, 1),
    "feeder_route": (0, 1), "rail_extension": (0, 1), "rezoning": (0, 3),
    "close_road": (0, 1), "toll": (-10, 50), "parking": (-10, 50)
}
PARAM_BOUNDS = {"destinationDecayKm": (4,40), "tripsPerResident": (.1, 6), "carOccupancy": (1, 5),
                "motorcycleOccupancy": (1, 2), "taxiEmptyRatio": (0, 2),
                "taxiWaitMinutes": (0, 60), "carAvailability": (0, 1),
                "motorcycleAvailability": (0, 1), "feederHeadway": (1, 120),
                "railHeadway": (1, 120), "freightTonnesPerResident": (0, 1),
                "annualPopulationGrowth": (0, .04), "annualJobGrowth": (0, .04)}

def default_scenario():
    return {"version": 1, "id": "baseline", "seed": 2025, "serviceDate": "2025-10-15", "year": 2025, "edits": []}

def number(x, low, high, name):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not low <= x <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return x

def validate(supplied, zone_ids, link_ids):
    if supplied is not None and not isinstance(supplied, dict):
        raise ValueError("Scenario must be a JSON object")
    s = {**default_scenario(), **(supplied or {})}
    if s["version"] != 1:
        raise ValueError("Unsupported scenario version")
    date.fromisoformat(s["serviceDate"])
    number(s["year"], 2025, 2035, "year")
    number(s["seed"], 0, 2**32-1, "seed")
    if not isinstance(s["year"],int) or not isinstance(s["seed"],int):raise ValueError("Year and seed must be integers")
    if s.get("assumption","central") not in ("low","central","high"):raise ValueError("Unknown response assumption")
    if not isinstance(s["edits"], list) or len(s["edits"]) > 250:
        raise ValueError("edits must be a list of at most 250 entries")
    for e in s["edits"]:
        if not isinstance(e, dict) or e.get("type") not in BOUNDS:
            raise ValueError("Unknown edit type")
        if e.get("zoneId", "all") not in {*zone_ids, "all"}:
            raise ValueError("Unknown zoneId")
        number(e.get("value", 1), *BOUNDS[e["type"]], e["type"])
        if e["type"] == "close_road" and e.get("linkId") not in link_ids:
            raise ValueError("close_road requires a valid directed linkId")
        if "effectiveYear" in e:
            number(e["effectiveYear"], 2025, 2035, "effectiveYear")
        if "geometry" in e:
            g = e["geometry"]
            if not isinstance(g,dict) or g.get("type") not in ("Point","LineString","Polygon"):
                raise ValueError("Expected GeoJSON Point, LineString or Polygon")
            coords = g.get("coordinates")
            if not isinstance(coords,list) or not coords:
                raise ValueError("Empty geometry")
            lines = [[coords]] if g["type"] == "Point" else ([coords] if g["type"] == "LineString" else coords)
            for line in lines:
                if not isinstance(line,list) or not line or len(line)>10000: raise ValueError("Invalid coordinate list")
                for pt in line:
                    if not isinstance(pt,list) or len(pt)!=2: raise ValueError("Expected [longitude,latitude]")
                    number(pt[0], 100, 103, "longitude")
                    number(pt[1], 2, 4, "latitude")
            if g["type"] == "LineString" and len(coords)<2: raise ValueError("A route needs two points")
            if g["type"] == "Polygon" and any(len(r)<4 or r[0]!=r[-1] for r in coords):
                raise ValueError("A polygon needs a closed ring")
    for name, value in s.get("parameters", {}).items():
        if name not in PARAM_BOUNDS: raise ValueError(f"Unknown model parameter: {name}")
        number(value, *PARAM_BOUNDS[name], name)
    for row in s.get("odModeFactors",[]):
        if row.get("origin") not in zone_ids or row.get("destination") not in zone_ids or row.get("period") not in PERIODS or row.get("mode") not in MODES:raise ValueError("Unknown calibrated model cell")
        number(row.get("factor"),2/3,1.5,"local mode odds")
    if controls:=s.get("landUseControls"):
        if not isinstance(controls,dict) or controls.get("year")!=s["year"] or not controls.get("runId") or not controls.get("source"):
            raise ValueError("Land-use controls require a source, upstream run ID and matching year")
        rows=controls.get("zones",[])
        if not isinstance(rows,list) or len(rows)!=len(zone_ids) or {r.get("zone") for r in rows}!=set(zone_ids):
            raise ValueError("Land-use controls require exactly one row per regional zone")
        for row in rows:
            for k in ("population","jobs","households"):number(row.get(k),0,100000000,k)
        if sum(r["population"] for r in rows)<=0 or sum(r["jobs"] for r in rows)<=0:raise ValueError("Empty regional controls")
    from .micromobility import checked as check_micro
    check_micro(s.get("micromobilityRoutes",[]),zone_ids)
    seen=set()
    for row in s.get("taxiByZonePeriod",[]):
        if not isinstance(row,dict) or row.get("zone") not in zone_ids or row.get("period") not in PERIODS:
            raise ValueError("Taxi observations require a valid zone and period")
        key=row["zone"],row["period"]
        if key in seen:raise ValueError("Duplicate taxi observation for zone and period")
        seen.add(key)
        if not ("taxiWaitMinutes" in row or "taxiEmptyRatio" in row):raise ValueError("Specify wait minutes or an empty-km ratio")
        for name in ("taxiWaitMinutes","taxiEmptyRatio"):
            if name in row:number(row[name],*PARAM_BOUNDS[name],name)
    for row in s.get("odOverrides", []):
        if not isinstance(row, dict) or row.get("origin") not in zone_ids or row.get("destination") not in zone_ids:
            raise ValueError("OD overrides must identify valid origin and destination")
        if row.get("period") not in PERIODS or row.get("mode") not in MODES:
            raise ValueError("Invalid OD mode or period")
        if row.get("units")!="person_journeys" or not row.get("source") or not row.get("purpose"):
            raise ValueError("OD overrides require person_journeys, purpose and source")
        date.fromisoformat(row["date"])
        number(row.get("trips"), 0, 1e8, "trips")
    return s
