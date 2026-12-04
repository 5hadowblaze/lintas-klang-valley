"""Compute independent median R5 access from reporting-zone representative points.

The script uses the publisher's actual proxy Wednesday calendar. It regenerates
the feeder frequencies for the edited authority before building the scenario.
"""

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import tempfile
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--feed-dir", type=Path, default=ROOT / "sources/snapshots")
parser.add_argument("--target", default="kajang")
parser.add_argument("--multiplier", type=float, default=2.0)
args, extra = parser.parse_known_args()
os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / ".cache"))
os.environ.setdefault("XDG_CONFIG_HOME", str(ROOT / ".cache/config"))
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
if (ROOT / ".cache/r5/r5.jar").exists():
    sys.argv += ["--r5-classpath", str(ROOT / ".cache/r5/r5.jar")]
sys.argv += ["--max-memory", "4G"]
import geopandas as gpd
import r5py
from shapely.geometry import Point, shape

data = ROOT / "public/data"
result_path = ROOT / "public/diagnostics/r5-access.json"
directory = ROOT / ".cache/r5/feeds"
directory.mkdir(exist_ok=True, parents=True)
zones = json.loads((data / "zones.json").read_text())
geometry = json.loads((data / "authorities.geojson").read_text())
zone = next(
    f
    for f in geometry["features"]
    if args.target in (f["properties"].get("id"), f["properties"].get("zoneId"))
)
target_polygon = shape(zone["geometry"])
zone_points = gpd.GeoDataFrame(
    zones, geometry=[Point(z["lon"], z["lat"]) for z in zones], crs=4326
)
jobs = {z["id"]: z["jobs"] for z in zones}
facilities = json.loads((data / "facilities.json").read_text())
site_types = {"site-" + row["id"]: row["kind"] for row in facilities["rows"]}
destinations = gpd.GeoDataFrame(
    [{"id": z["id"], "geometry": Point(z["lon"], z["lat"])} for z in zones]
    + [
        {"id": "site-" + p["id"], "geometry": Point(p["lon"], p["lat"])}
        for p in facilities["rows"]
    ],
    crs=4326,
)


def read(archive, name):
    return list(
        csv.DictReader(
            io.TextIOWrapper(archive.open(name), encoding="utf-8-sig", newline="")
        )
    )


def textcsv(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def feed_file(name):
    direct = args.feed_dir / name
    if direct.is_file():
        return direct
    return next(iter(sorted(args.feed_dir.glob(name + "-*.zip"))))


def service_seconds(value):
    h, m, s = map(int, value.split(":"))
    return h * 3600 + m * 60 + s


def clock_text(value):
    return f"{value // 3600:02}:{value // 60 % 60:02}:{value % 60:02}"


excluded_missing_calls = {}


def fixed_frequency_tables(feed, archive, tables):
    """Use identical seeded phases for both scenarios. Exact scheduled trips pass through."""
    from collections import defaultdict

    def current(name):
        return (
            list(csv.DictReader(io.StringIO(tables[name])))
            if name in tables
            else read(archive, name)
        )

    freq = current("frequencies.txt")
    windows = defaultdict(list)
    for row in freq:
        windows[row["trip_id"]].append(row)
    stops = defaultdict(list)
    for row in current("stop_times.txt"):
        stops[row["trip_id"]].append(row)
    trips_out = []
    stops_out = []
    for trip in current("trips.txt"):
        trip_id = trip["trip_id"]
        calls = sorted(stops[trip_id], key=lambda r: int(r["stop_sequence"]))
        if len(calls) < 2:
            excluded_missing_calls.setdefault(feed, set()).add(trip_id)
            continue
        if trip_id not in windows:
            trips_out.append(trip)
            stops_out.extend(calls)
            continue
        first = service_seconds(calls[0]["departure_time"])
        for window in windows[trip_id]:
            start = service_seconds(window["start_time"])
            end = service_seconds(window["end_time"])
            headway = int(window["headway_secs"])
            token = f"2025:{feed}:{trip_id}:{start}".encode()
            phase = (
                0
                if window.get("exact_times") == "1"
                else int.from_bytes(hashlib.sha256(token).digest()[:4], "big") % headway
            )
            for at in range(start + phase, end, headway):
                ident = f"{trip_id}-fixed-{at}"
                trips_out.append({**trip, "trip_id": ident})
                for call in calls:
                    changed = {**call, "trip_id": ident}
                    for field in ("arrival_time", "departure_time"):
                        if call[field]:
                            changed[field] = clock_text(
                                service_seconds(call[field]) - first + at
                            )
                    stops_out.append(changed)
    tables["trips.txt"] = textcsv(trips_out)
    tables["stop_times.txt"] = textcsv(stops_out)


def prepare(feed, scenario):
    src = feed_file(feed)
    path = directory / (
        feed + ("-edit" if scenario and feed == "feeder" else "-base") + ".zip"
    )
    with (
        zipfile.ZipFile(src) as z,
        zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out,
    ):
        tables = {}
        if feed == "feeder" and scenario:
            local = {
                r["stop_id"]
                for r in read(z, "stops.txt")
                if target_polygon.covers(
                    Point(float(r["stop_lon"]), float(r["stop_lat"]))
                )
            }
            trips = {
                r["trip_id"] for r in read(z, "stop_times.txt") if r["stop_id"] in local
            }
            if "frequencies.txt" in z.namelist():
                rows = read(z, "frequencies.txt")
                for r in rows:
                    if r["trip_id"] in trips:
                        r["headway_secs"] = str(
                            max(30, round(int(r["headway_secs"]) / args.multiplier))
                        )
                tables["frequencies.txt"] = textcsv(rows)
            else:
                if (
                    args.multiplier != int(args.multiplier)
                    or not 1 <= args.multiplier <= 6
                ):
                    raise ValueError(
                        "Exact timetable interpolation supports integer multipliers 1 to 6"
                    )
                from collections import defaultdict

                timetable = read(z, "stop_times.txt")
                templates = read(z, "trips.txt")
                times = defaultdict(list)
                for row in timetable:
                    times[row["trip_id"]].append(row)

                def seconds(hms):
                    h, m, s = map(int, hms.split(":"))
                    return h * 3600 + m * 60 + s

                def stamp(n):
                    return f"{n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}"

                groups = defaultdict(list)
                for row in templates:
                    trip_id = row["trip_id"]
                    if trip_id not in trips:
                        continue
                    calls = sorted(
                        times[trip_id], key=lambda x: int(x["stop_sequence"])
                    )
                    group = (
                        row["route_id"],
                        row["service_id"],
                        tuple(c["stop_id"] for c in calls),
                    )
                    groups[group].append(
                        (seconds(calls[0]["departure_time"]), row, calls)
                    )
                for group in groups.values():
                    ordered = sorted(group, key=lambda item: item[0])
                    for (start, trip, calls), (end, *_) in zip(ordered, ordered[1:]):
                        for tick in range(1, int(args.multiplier)):
                            offset = round((end - start) * tick / args.multiplier)
                            if offset <= 0:
                                continue
                            ident = trip["trip_id"] + "-extra-" + str(tick)
                            templates.append({**trip, "trip_id": ident})
                            for call in calls:
                                timetable.append(
                                    {
                                        **call,
                                        "trip_id": ident,
                                        **{
                                            k: stamp(seconds(call[k]) + offset)
                                            for k in ["arrival_time", "departure_time"]
                                        },
                                    }
                                )
                tables["trips.txt"] = textcsv(templates)
                tables["stop_times.txt"] = textcsv(timetable)
        if feed == "rkl":
            routes = [
                r
                for r in read(z, "routes.txt")
                if r["route_id"] != "SA" and r["route_type"] != "3"
            ]
            allowed = {r["route_id"] for r in routes}
            trips = [r for r in read(z, "trips.txt") if r["route_id"] in allowed]
            trip_ids = {r["trip_id"] for r in trips}
            tables.update({"routes.txt": textcsv(routes), "trips.txt": textcsv(trips)})
            for name in ("stop_times.txt", "frequencies.txt"):
                if name in z.namelist():
                    tables[name] = textcsv(
                        [r for r in read(z, name) if r["trip_id"] in trip_ids]
                    )
        if "frequencies.txt" in z.namelist():
            fixed_frequency_tables(feed, z, tables)
        for name in z.namelist():
            if "/" in name or name.startswith(".") or name == "frequencies.txt":
                continue
            if not name.endswith("/"):
                out.writestr(
                    z.getinfo(name),
                    tables.get(name, z.read(name)),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
    return path


def calculate(scenario):
    paths = [prepare(f, scenario) for f in ["bus", "feeder", "rkl", "ktmb"]]
    network = r5py.TransportNetwork(data / "network-20250101.osm.pbf", paths)
    output = []
    site_counts = {}
    for label, modes in [
        ("walking", ["WALK"]),
        ("cycling", ["BICYCLE"]),
        ("public transport", ["TRANSIT", "WALK"]),
    ]:
        matrix = r5py.TravelTimeMatrix(
            network,
            origins=zone_points[["id", "geometry"]],
            destinations=destinations,
            snap_to_network=1000,
            transport_modes=[r5py.TransportMode[m] for m in modes],
            departure=dt.datetime(2026, 12, 9, 8, 0),
            departure_time_window=dt.timedelta(minutes=30),
            max_time=dt.timedelta(minutes=120),
            percentiles=[10, 50, 90],
        )
        for record in matrix.to_dict("records"):
            item = {
                "origin": record["from_id"],
                "destination": record["to_id"],
                "mode": label,
            }
            for k, v in record.items():
                if k.startswith("travel_time"):
                    item[k] = None if v is None or str(v) in ("nan", "<NA>") else int(v)
            if item["destination"] in jobs:
                output.append(item)
            else:
                value = item.get("travel_time_p50")
                kind = site_types[item["destination"]]
                for cutoff in (30, 45, 60):
                    if value is not None and value <= cutoff:
                        key = (item["origin"], label, kind, cutoff)
                        site_counts[key] = site_counts.get(key, 0) + 1
    access = []
    for origin in jobs:
        for mode in ["walking", "cycling", "public transport"]:
            rows = [r for r in output if r["origin"] == origin and r["mode"] == mode]
            access.append(
                {
                    "origin": origin,
                    "mode": mode,
                    **{
                        f"jobs{n}": sum(
                            jobs[r["destination"]]
                            for r in rows
                            if r.get("travel_time_p50") is not None
                            and r["travel_time_p50"] <= n
                        )
                        for n in (30, 45, 60)
                    },
                }
            )
    for row in access:
        for kind in ["school", "hospital", "clinic"]:
            for cutoff in (30, 45, 60):
                row[kind + str(cutoff)] = site_counts.get(
                    (row["origin"], row["mode"], kind, cutoff), 0
                )
    return {
        "od": output,
        "access": access,
        "gtfsSha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
        },
    }


result = {
    "engine": "Conveyal R5 v7.5.1-r5py / r5py 1.1.7",
    "sourceType": "independent accessibility model",
    "serviceDate": "2026-12-09",
    "replayDate": "2025-10-15",
    "clock": "08:00–08:30 Asia/Kuala_Lumpur",
    "limits": "One representative point per zone, whole-zone jobs lumped at each point. Centroid self-travel is zero. Indicative access is highly sensitive to zoning. Rail SA omitted; current feed used as weekday proxy.",
    "facilities": {k: v for k, v in facilities.items() if k != "rows"},
    "mappedSiteCount": len(facilities["rows"]),
    "frequencyAssumption": "One reproducible timetable realization for GTFS frequency windows. Each non-exact window has a phase derived from seed 2025, operator, trip and window start. Baseline and scenario share that phase. Percentiles describe departure-time variability within that realization.",
    "edit": {
        "type": "feeder_frequency",
        "zoneId": args.target,
        "value": args.multiplier,
    },
}
for case in ("baseline", "scenario"):
    print("Computing", case, flush=True)
    result[case] = calculate(case == "scenario")
result["excludedTemplatesWithFewerThanTwoStops"] = {
    feed: len(trips) for feed, trips in excluded_missing_calls.items()
}
with tempfile.NamedTemporaryFile("w", dir=result_path.parent, delete=False) as f:
    json.dump(result, f, separators=(",", ":"), allow_nan=False)
    tmp = f.name
os.replace(tmp, result_path)
