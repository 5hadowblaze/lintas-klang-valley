"""Local, versioned scenario and observation API for Lintas."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from server import evidence
from server.road_views import with_road_views, metric
from server.map_windows import build_window_router
import os
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import shape

from model import default_scenario, journey, simulate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "public/data"
app = FastAPI(title="Lintas regional replay", version="1.0")
app.add_middleware(GZipMiddleware, minimum_size=4000)
workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="regional-run")
lock = threading.RLock()
jobs: dict[str, dict] = {}
results: dict[str, Any] = {}


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    type: Literal[
        "feeder_frequency",
        "bus_lane",
        "rail_frequency",
        "toll",
        "parking",
        "new_station",
        "crossing",
        "step_free",
        "cycle_route",
        "taxi_pickup",
        "close_road",
        "rezoning",
        "feeder_route",
        "rail_extension",
    ]
    zoneId: str
    value: float
    geometry: dict | None = None
    linkId: str | None = None
    effectiveYear: int | None = Field(None, ge=2025, le=2035)


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    version: Literal[1] = 1
    id: str = Field(min_length=1, max_length=120)
    seed: Literal[2025] = 2025
    serviceDate: Literal["2025-10-15"] = "2025-10-15"
    year: Literal[2025, 2030, 2035] = 2025
    edits: list[Edit] = Field(default_factory=list, max_length=100)
    odOverrides: list[dict] | None = Field(None, max_length=100000)
    parameters: dict[str, float] | None = None
    evidenceIds: list[str] | None = Field(None, max_length=30)
    taxiByZonePeriod: list[dict] | None = Field(None, max_length=300)
    assumption: Literal["low", "central", "high"] | None = None
    micromobilityRoutes: list[dict] | None = Field(None, max_length=300)


@lru_cache(maxsize=24)
def load_file(path):
    return json.loads(path.read_text())


def read_data(name, default=None):
    path = DATA / name
    return load_file(path) if path.is_file() else default


def checked(spec: Scenario):
    doc = spec.model_dump(exclude_none=True)
    zone_ids = {z["id"] for z in read_data("zones.json", [])}
    bounds = {
        "toll": (-5, 10),
        "parking": (-5, 15),
        "rail_frequency": (0.25, 6),
        "feeder_frequency": (0.25, 6),
    }
    for edit in doc["edits"]:
        if zone_ids and edit["zoneId"] not in zone_ids:
            raise HTTPException(422, "Unknown local authority")
        lo, hi = bounds.get(edit["type"], (0, 1))
        if not lo <= edit["value"] <= hi:
            raise HTTPException(422, f"Intervention value outside {lo}–{hi}")
        if edit["type"] == "close_road" and not edit.get("linkId"):
            raise HTTPException(422, "Select a directed link")
        if edit.get("geometry"):
            try:
                geom = shape(edit["geometry"])
                expected = "Polygon" if edit["type"] == "rezoning" else "LineString"
                if geom.geom_type != expected or not geom.is_valid or geom.is_empty:
                    raise ValueError("Invalid drawn geometry")
                area = read_data("boundary.geojson")
                if area:
                    shapes = (
                        [shape(f["geometry"]) for f in area["features"]]
                        if area["type"] == "FeatureCollection"
                        else [shape(area.get("geometry", area))]
                    )
                    if not any(geom.intersects(s) for s in shapes):
                        raise ValueError("Draw the intervention within the study area")
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
        elif edit["type"] in ("feeder_route", "rail_extension"):
            raise HTTPException(422, "Draw the route on the map first")
    return doc


def persist(folder, key, payload):
    directory = ROOT / "runtime" / folder
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as out:
        json.dump(payload, out, separators=(",", ":"), allow_nan=False)
        path = out.name
    os.replace(path, directory / (key + ".json"))


def cache_result(result):
    persist("runs", result["runId"], result)
    with lock:
        results[result["runId"]] = result


def execute(doc, key):
    with lock:
        jobs[key]["status"] = "running"
    try:
        datasets = evidence.resolve(doc.get("evidenceIds", []))
        from server.horizons import build_pair

        result, reference = build_pair(doc, evidence.model_input(doc, datasets))
        result = with_road_views(result)
        result["comparisonRunId"] = reference["runId"]
        if reference["runId"] != baseline_once()["runId"]:
            cache_result(with_road_views(reference))
        if datasets:
            result["importedEvidence"] = evidence.compare(result, datasets)
        cache_result(result)
        with lock:
            jobs[key].update(status="complete", runId=result["runId"])
            persist("jobs", key, jobs[key])
    except Exception as exc:
        with lock:
            jobs[key].update(status="failed", error=str(exc))


@app.get("/api/v1/baseline")
def baseline():
    result = baseline_once()
    return result


@lru_cache(maxsize=1)
def baseline_once():
    result = with_road_views(simulate())
    cache_result(result)
    return result


@app.post("/api/v1/runs", status_code=202)
def submit(spec: Scenario):
    doc = checked(spec)
    key = hashlib.sha256(
        (baseline_once()["runId"] + json.dumps(doc, sort_keys=True)).encode()
    ).hexdigest()[:20]
    with lock:
        stored = ROOT / "runtime/jobs" / (key + ".json")
        if key not in jobs and stored.is_file():
            jobs[key] = json.loads(stored.read_text())
        if key not in jobs or jobs[key]["status"] == "failed":
            jobs[key] = {"jobId": key, "status": "queued"}
            workers.submit(execute, doc, key)
        return dict(jobs[key])


@app.get("/api/v1/jobs/{key}")
def status(key: str):
    with lock:
        if not re.fullmatch("[a-f0-9]{20}", key):
            raise HTTPException(404, "Unknown job")
        stored = ROOT / "runtime/jobs" / (key + ".json")
        if key not in jobs and stored.is_file():
            jobs[key] = json.loads(stored.read_text())
        if key not in jobs:
            raise HTTPException(404, "Job unavailable")
        return dict(jobs[key])


def effective_inputs(run):
    if "effectiveScenario" in run:
        return run["effectiveScenario"]
    doc = run["scenario"]
    return evidence.model_input(doc, evidence.resolve(doc.get("evidenceIds", [])))


def lookup(run_id):
    if not re.fullmatch(r"KV-[A-Z0-9-]{8,64}", run_id):
        raise HTTPException(404, "Unknown run")
    if run_id not in results:
        file = ROOT / "runtime/runs" / (run_id + ".json")
        if file.is_file():
            results[run_id] = json.loads(file.read_text())
        elif run_id == baseline_once()["runId"]:
            return baseline_once()
        else:
            raise HTTPException(404, "Unknown run in this installation")
    return results[run_id]


app.include_router(build_window_router(lookup))


@app.post("/api/v1/runs/{run_id}/native", status_code=202)
def native_run(run_id: str, rate: float = Query(0.0005, ge=0.0005, le=0.002)):
    from model.native import run_job, runtime_info

    if rate not in (0.0005, 0.002):
        raise HTTPException(
            422, "Choose the regional or higher-resolution sampling rate"
        )
    parent = lookup(run_id)
    version = hashlib.sha256()
    for file in (
        "model/native.py",
        "scripts/model_matsim.py",
        "scripts/model_native_transit.py",
        "scripts/model_recover.py",
    ):
        version.update((ROOT / file).read_bytes())
    key = hashlib.sha256(
        f"{run_id}:MATSim2025:{rate:.6f}:{version.hexdigest()}".encode()
    ).hexdigest()[:20]
    directory = ROOT / "runtime/native"
    directory.mkdir(parents=True, exist_ok=True)

    def compute():
        try:
            with lock:
                jobs[key]["status"] = "running"
            output = (
                Path(tempfile.mkdtemp(prefix=key + "-", dir=directory)) / "simulation"
            )
            spec = effective_inputs(parent)
            preferred = Path(
                "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java"
            )
            product = run_job(
                spec,
                output,
                rate=rate,
                java=str(preferred)
                if preferred.is_file() and not os.environ.get("KV_JAVA")
                else None,
            )
            result = {
                **parent,
                "runId": run_id.split("-N")[0] + "-N" + key[:8].upper(),
                "parentRunId": run_id,
                "engineProducts": {
                    **parent.get("engineProducts", {}),
                    "matsim": product,
                },
            }
            result = with_road_views(result)
            result["examples"] = [
                {**item, "runId": result["runId"]} for item in result["examples"]
            ]
            cache_result(result)
            with lock:
                jobs[key].update(status="complete", runId=result["runId"])
        except Exception as exc:
            with lock:
                jobs[key].update(status="failed", error=str(exc))
        with lock:
            persist("jobs", key, jobs[key])

    with lock:
        stored = ROOT / "runtime/jobs" / (key + ".json")
        if key not in jobs and stored.is_file():
            jobs[key] = json.loads(stored.read_text())
        if key not in jobs or jobs[key]["status"] == "failed":
            jobs[key] = {
                "jobId": key,
                "status": "queued",
                "parentRunId": run_id,
                "engine": "MATSim",
                "sampleRate": rate,
            }
            workers.submit(compute)
        return dict(jobs[key])


@app.post("/api/v1/runs/{run_id}/housing", status_code=202)
def housing_run(run_id: str):
    from engines.silo.run import experiment

    parent = lookup(run_id)
    source = ROOT / "engines/silo"
    code = hashlib.sha256(
        (source / "run.py").read_bytes() + (source / "KlangHousing.java").read_bytes()
    ).hexdigest()
    key = hashlib.sha256(f"{run_id}:housing:{code}".encode()).hexdigest()[:20]
    product = ROOT / "runtime/housing" / (key + ".json")
    url = f"/api/v1/housing/{key}"

    def compute():
        with lock:
            jobs[key]["status"] = "running"
        try:
            spec = parent["scenario"]
            inputs = evidence.model_input(
                spec, evidence.resolve(spec.get("evidenceIds", []))
            )
            data = experiment(inputs, project=ROOT)
            data["transportRunId"] = run_id
            persist("housing", key, data)
            outcome = dict(status="complete", resultUrl=url, housingRunId=data["runId"])
        except Exception as exc:
            outcome = dict(status="failed", error=str(exc))
        with lock:
            jobs[key].update(outcome)
            persist("jobs", key, jobs[key])

    with lock:
        if product.is_file():
            return dict(jobId=key, status="complete", resultUrl=url)
        if key not in jobs or jobs[key]["status"] == "failed":
            jobs[key] = dict(
                jobId=key, status="queued", engine="SILO", parentRunId=run_id
            )
            workers.submit(compute)
        return dict(jobs[key])


@app.get("/api/v1/housing/{key}")
def housing_result(key: str):
    if not re.fullmatch("[0-9a-f]{20}", key):
        raise HTTPException(404, "Unknown housing run")
    path = ROOT / "runtime/housing" / (key + ".json")
    if not path.is_file():
        raise HTTPException(404, "Housing run unavailable")
    return load_file(path)


@app.get("/api/v1/runs/{run_id}")
def run(run_id: str):
    return lookup(run_id)


@app.get("/api/v1/runs/{run_id}/summary")
def summary(run_id: str):
    r = lookup(run_id)
    return {k: r[k] for k in ("runId", "summary", "periods", "provenance")}


@app.get("/api/v1/runs/{run_id}/od")
def od_query(
    run_id: str,
    origin: str | None = None,
    destination: str | None = None,
    mode: str | None = None,
    period: str | None = None,
):
    filters = {k: v for k, v in locals().copy().items() if k != "run_id" and v}
    r = lookup(run_id)
    return {
        "runId": run_id,
        "units": "weighted person journeys",
        "rows": [
            row for row in r["od"] if all(row.get(k) == v for k, v in filters.items())
        ],
    }


@app.get("/api/v1/runs/{run_id}/links")
def links(
    run_id: str,
    period: Literal["am", "pm", "offpeak"] = "am",
    link: str | None = None,
    engine: Literal["assignment", "matsim"] = "assignment",
):
    r = lookup(run_id)
    if engine == "matsim" and not r.get("nativeRoadMetrics"):
        raise HTTPException(422, "No matched native road product")
    return {
        "runId": run_id,
        "period": period,
        "units": "vehicles/hour, km/hour",
        "crs": "EPSG:4326",
        "sourceType": "modelled",
        "engine": engine,
        "rows": [
            {"id": l["id"], "name": l["name"], **metric(l, r, period, engine)}
            for l in r["links"]
            if not link or l["id"] == link
        ],
    }


@app.get("/api/v1/runs/{run_id}/links.csv")
def link_csv(run_id: str, engine: Literal["assignment", "matsim"] = "assignment"):
    r = lookup(run_id)
    if engine == "matsim" and not r.get("nativeRoadMetrics"):
        raise HTTPException(422, "No matched native road product")
    output = io.StringIO()
    reference_run = lookup(r["comparisonRunId"]) if r.get("comparisonRunId") else (
        r if r.get("scenario", {}).get("id") == "baseline" else baseline_once()
    )
    baseline_by_id = {l["id"]: l for l in reference_run["links"]}
    keys = [
        "runId",
        "engine",
        "linkId",
        "name",
        "period",
        "vehiclesPerHour",
        "baselineVehiclesPerHour",
        "changeVehiclesPerHour",
        "speedKph",
        "sourceType",
        "spatialResolution",
        "sampleEntries",
        "vehiclesPerSampleEntry",
    ]
    writer = csv.DictWriter(output, keys)
    writer.writeheader()
    for link in r["links"]:
        for period in link["periods"]:
            values = metric(link, r, period, engine)
            reference = metric(
                baseline_by_id[link["id"]], reference_run, period, engine
            )["vehiclesPerHour"]
            writer.writerow(
                dict(
                    runId=run_id,
                    engine=engine,
                    linkId=link["id"],
                    name=link["name"],
                    period=period,
                    vehiclesPerHour=values["vehiclesPerHour"],
                    baselineVehiclesPerHour=reference,
                    changeVehiclesPerHour=round(
                        values["vehiclesPerHour"] - reference, 4
                    ),
                    speedKph=values["speedKph"],
                    sourceType="modelled",
                    spatialResolution="representative regional corridor",
                    sampleEntries=values.get("sampleCount"),
                    vehiclesPerSampleEntry=r["engineProducts"]["matsim"]["weight"]
                    if engine == "matsim" else None,
                )
            )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{run_id}-link-flows.csv"'
        },
    )


@app.get("/api/v1/runs/{run_id}/population.zip")
def population_sample(run_id: str):
    from engines.population import export_people
    from fastapi.responses import FileResponse

    r = lookup(run_id)
    edition = hashlib.sha256((ROOT / "engines/population.py").read_bytes()).hexdigest()[
        :10
    ]
    path = ROOT / "runtime/population" / (run_id + "-" + edition + ".zip")
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        data = export_people(effective_inputs(r), run_id)
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as f:
            f.write(data)
            temp = f.name
        os.replace(temp, path)
    return FileResponse(path, filename=run_id + "-resident-tours.zip")


@app.get("/api/v1/runs/{run_id}/segments")
def segments(run_id: str):
    r = lookup(run_id)
    return {
        "runId": run_id,
        "units": "local service minutes, WGS84 degrees",
        "sourceType": "modelled itinerary sample",
        "crs": "EPSG:4326",
        "examples": r["examples"],
    }


@app.get("/api/v1/runs/{run_id}/journey")
def trace(
    run_id: str,
    origin: str,
    destination: str,
    mode: str = "transit",
    period: Literal["am", "pm", "offpeak"] = "am",
    step_free: bool = False,
):
    r = lookup(run_id)
    try:
        return journey(
            origin, destination, mode, period, effective_inputs(r), step_free
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/tiles")
def tile_manifest():
    return {
        "version": 1,
        "crs": "EPSG:3857",
        "sources": [
            {"url": "/city/" + p.name, "bytes": p.stat().st_size}
            for p in sorted((ROOT / "public/city").glob("*.pmtiles"))
        ],
    }


@app.get("/api/v1/diagnostics")
def diagnostics():
    items = {}
    for file in sorted((ROOT / "public/diagnostics").glob("*.json")):
        d = load_file(file)
        if file.stem == "r5-access":
            items["R5 accessibility"] = {
                k: v for k, v in d.items() if k not in ("baseline", "scenario")
            }
            items["R5 accessibility"]["OD rows per case"] = len(d["baseline"]["od"])
        else:

            def outline(value):
                if isinstance(value, list) and len(value) > 8:
                    return {"rowCount": len(value), "firstRow": value[0]}
                if isinstance(value, dict):
                    return {k: outline(v) for k, v in value.items()}
                return value

            items[file.stem] = outline(d)
    return items


@app.get("/api/v1/observations/buses")
def buses(online: bool = False):
    from sources.realtime import latest_positions

    return {
        "sourceType": "observed GPS",
        "feeds": [
            latest_positions(
                feed, online=online, cache_directory=ROOT / "runtime/feeds"
            )
            for feed in ("bus", "feeder")
        ],
    }


@app.get("/api/v1/observations")
def observations():
    feeds = buses()["feeds"]
    return {
        "sourceType": "observation",
        "observedUsage": read_data("observations.json", {}),
        "roadCounts": read_data("road-counts.json", []),
        "feed": {
            "message": "Archived Prasarana bus positions retain their own timestamps.",
            "snapshots": [
                {
                    k: f.get(k)
                    for k in (
                        "feed",
                        "feedTimestamp",
                        "status",
                        "lastError",
                        "ageSeconds",
                    )
                }
                for f in feeds
            ],
        },
    }


@app.get("/api/v1/stations/{station_id}/departures")
def departures(station_id: str, minute: int = Query(480, ge=0, le=1799)):
    stations = read_data("stations.geojson", {"features": []})["features"]
    station = next(
        (f for f in stations if str(f["properties"].get("id")) == station_id), None
    )
    if not station:
        raise HTTPException(404, "Station not in the prepared inventory")
    tables = read_data("departures.json", {})
    patterns = tables.get(station_id, {})
    after = minute * 60
    rows = []
    dates = set()
    for pattern_id, pattern in patterns.items():
        dates.add(pattern["serviceDate"])
        base = {
            "route": pattern["routeId"],
            "headsign": pattern["headsign"],
            "patternId": pattern_id,
        }
        for t in pattern["starts"]:
            if t >= after:
                rows.append({**base, "minute": t / 60, "precision": "timetabled"})
        for window in pattern["frequencies"]:
            if after >= window["end"] or window["headway"] <= 0:
                continue
            earliest = max(window["start"], after)
            if window.get("exact"):
                t = (
                    window["start"]
                    + math.ceil((earliest - window["start"]) / window["headway"])
                    * window["headway"]
                )
                if t < window["end"]:
                    rows.append({**base, "minute": t / 60, "precision": "timetabled"})
            else:
                headway = window["headway"] / 60
                rows.append(
                    {
                        **base,
                        "minute": earliest / 60,
                        "precision": "frequency window",
                        "label": f"Every {headway:g} min",
                        "start": window["start"],
                        "end": window["end"],
                    }
                )
    rows.sort(key=lambda item: item["minute"])
    props = station["properties"]
    usage = read_data("observations.json", {})
    observed = None

    def normalized_code(value):
        return re.sub(r"^([A-Z]+)0+(\d)", r"\1\2", value.split(":")[0].strip().upper())

    if props["feed"] in ("rkl", "ktmb"):
        rapid = props["feed"] == "rkl"
        dataset = usage.get("rapidod" if rapid else "komuterod", {})
        wanted = (
            normalized_code(props["stopId"])
            if rapid
            else props["name"].strip().casefold()
        )
        for key, value in dataset.get("byOrigin", {}).items():
            match = normalized_code(key) if rapid else key.strip().casefold()
            if match == wanted:
                observed = {
                    "entries": value,
                    "date": dataset["date"],
                    "unit": "origin gate trips per day",
                    "publisher": dataset["source"],
                }
                break
    return {
        "station": props,
        "observedUsage": observed,
        "sourceType": "scheduled weekday proxy",
        "serviceDate": ", ".join(sorted(dates)) or None,
        "replayDate": "2025-10-15",
        "observationTime": None,
        "rows": rows[:15],
        "status": "scheduled" if rows else "no matched departure times",
    }


@app.get("/api/v1/import/{kind}/template")
def template(kind: str):
    if kind not in evidence.FIELDS:
        raise HTTPException(404, "Unknown import kind")
    return Response(
        (ROOT / "sources/templates" / f"{kind}.csv").read_bytes(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{kind}-example.csv"'},
    )


@app.post("/api/v1/import/{kind}")
async def ingest(kind: str, request: Request, filename: str = "input.csv"):
    raw = await request.body()
    if len(raw) > 12_000_000:
        raise HTTPException(413, "Maximum file size is 12 MB")
    try:
        return evidence.store(kind, raw, filename)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc


if (ROOT / "evidence").is_dir():
    app.mount(
        "/review",
        StaticFiles(directory=ROOT / "evidence", html=True),
        name="recordings",
    )

if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="app")
