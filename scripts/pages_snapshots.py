"""Prepare reproducible public offline API responses for a static Lintas deployment."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from pages_publication import aggregate_bus_analysis
from model import simulate
from server import app as api
from server.horizons import build_pair
from server.road_views import with_road_views

DATA = PROJECT / "public/data"
REFERENCES = PROJECT / "sources/pages-reference"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def archived_gps():
    feeds = []
    for feed in ("bus", "feeder"):
        snapshot = load(DATA / f"observed-{feed}.json")
        rows = []
        for row in snapshot["observations"]:
            # The immutable source contains pseudonymised public service vehicles only.
            assert row["id"].startswith(feed + "-") and "license_plate" not in row
            rows.append({**row, "positionStatus": "archived", "ageSeconds": None})
        feeds.append({**snapshot, "observations": rows, "status": "archived",
                      "ageSeconds": None, "checkedAt": snapshot["retrievedAt"],
                      "nextCheck": None, "staleAfterSeconds": 120, "lastError": None})
    return {"sourceType": "observed GPS", "feeds": feeds}


def station_usage():
    result = {}
    for f in load(DATA / "stations.geojson")["features"]:
        props = f["properties"]
        if props["feed"] in ("rkl", "ktmb"):
            # Delegate code normalization and official gate/dataset matching to the API.
            usage = api.departures(props["id"], minute=480)["observedUsage"]
            if usage is not None:
                result[props["id"]] = usage
    return result


def public_diagnostics():
    data = api.diagnostics()
    if "bus-holdout" in data:
        aggregate_bus_analysis(data["bus-holdout"])
    return data


def generate(out):
    baseline = with_road_views(simulate())
    doc = api.checked(api.Scenario(**load(PROJECT / "scenarios/kajang-feeder.json")))
    response, comparison = build_pair(doc, doc)
    kajang = with_road_views(response)
    if comparison["runId"] != baseline["runId"]:
        raise ValueError("The packaged Kajang scenario must use the published baseline.")
    kajang["comparisonRunId"] = baseline["runId"]
    native = load(REFERENCES / "native-baseline.json")
    checks = load(PROJECT / "model/derived/native-checks.json")
    if native["parentRunId"] != baseline["runId"] or not any(
        check["runId"] == baseline["runId"] and
        check["eventsSHA256"] == native["matsim"]["eventsSHA256"] for check in checks
    ):
        raise ValueError("The frozen native rerun no longer matches the baseline and event audit.")
    native_response = with_road_views({
        **baseline, "runId": native["runId"], "parentRunId": native["parentRunId"],
        "engineProducts": {**baseline["engineProducts"], "matsim": native["matsim"]},
        "examples": [{**x, "runId": native["runId"]} for x in baseline["examples"]]
    })
    gps = archived_gps()
    observations = {
        "sourceType": "observation", "observedUsage": load(DATA / "observations.json"),
        "roadCounts": load(DATA / "road-counts.json"),
        "feed": {"message": "Archived Prasarana bus positions retain their own timestamps.",
                 "snapshots": [{key: feed[key] for key in ("feed", "feedTimestamp", "status",
                                                             "lastError", "ageSeconds")}
                               for feed in gps["feeds"]]}
    }
    products = {
        "baseline.json": baseline, "kajang.json": kajang, "native.json": native_response,
        "native-checks.json": checks, "observations.json": observations, "buses.json": gps,
        "diagnostics.json": public_diagnostics(), "station-usage.json": station_usage()
    }
    def descriptor(name, data):
        return {"path": name, "runId": data["runId"], "scenario": data["scenario"]}
    runs = {name: descriptor(name + ".json", run) for name, run in (
        ("baseline", baseline), ("kajang", kajang), ("native", native_response))}
    runs["native"].update(parentRunId=baseline["runId"], samplingRate=native["matsim"]["samplingRate"],
                          eventSHA256=native["matsim"]["eventsSHA256"])
    housing = {}
    for key, filename, source in (
        ("baseline", "housing-baseline.json", REFERENCES / "housing-baseline.json"),
        ("kajang", "housing-kajang.json", REFERENCES / "housing-kajang.json"),
        ("reference", "housing.json", PROJECT / "public/diagnostics/silo-growth.json")
    ):
        case = load(source)
        linked = simulate(case["scenario"])["runId"]
        expected = {"baseline": baseline["runId"], "kajang": kajang["runId"]}.get(key, linked)
        if case.get("transportRunId", linked) != linked or linked != expected:
            raise ValueError("Stale or mismatched SILO snapshot: " + filename)
        products[filename] = {**case, "transportRunId": linked}
        housing[key] = {**descriptor(filename, case), "transportRunId": linked,
                        "assumptions": list(case["sensitivity"]), "sensitivity": case["sensitivity"],
                        "cases": sorted({r["case"] for r in case["annual"]}), "baseYear": case["baseYear"],
                        "years": case["years"]}
    manifest = {
        "version": 1, "serviceDate": baseline["scenario"]["serviceDate"], "timeZone": "Asia/Kuala_Lumpur",
        "baselineRunId": baseline["runId"], "kajangRunId": kajang["runId"],
        "runs": runs, "housing": housing, "files": {},
        "timetable": {"departures": "../data/departures.json", "stations": "../data/stations.geojson",
                      "usage": "station-usage.json", "serviceDate": "2026-12-09",
                      "unit": "seconds after local midnight", "source": "scheduled weekday proxy"}
    }
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        staging = Path(tmp)
        for filename, product in sorted(products.items()):
            raw = encoded(product)
            if any(secret in raw for secret in (b"/Users/", b"/private/tmp/", b"file:///", b"license_plate")):
                raise ValueError("Local path or raw plate found in " + filename)
            (staging / filename).write_bytes(raw)
            manifest["files"][filename] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        (staging / "manifest.json").write_bytes(encoded(manifest))
        for filename in [*manifest["files"], "manifest.json"]:
            os.replace(staging / filename, out / filename)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Output directory, normally public/pages-data")
    args = parser.parse_args()
    result = generate(args.output)
    print(f"{len(result['files'])} public snapshots: {result['baselineRunId']} / {result['kajangRunId']}")
