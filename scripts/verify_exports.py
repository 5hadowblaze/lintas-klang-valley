"""Verify the displayed corridor data and linked population through the running HTTP API."""

import argparse
import csv
import io
import json
import time
import urllib.request
import zipfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--base", default="http://127.0.0.1:8765/api/v1")
parser.add_argument("--output", type=Path, default=Path("evidence/checks"))
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)


def fetch(path, payload=None, raw=False):
    req = urllib.request.Request(args.base + path)
    if payload is not None:
        req.data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=120) as response:
        data = response.read()
    return data if raw else json.loads(data)


def finished(job):
    until = time.monotonic() + 720
    while job["status"] in ("queued", "running") and time.monotonic() < until:
        time.sleep(0.4)
        job = fetch("/jobs/" + job["jobId"])
    if job["status"] != "complete":
        raise RuntimeError(job)
    return fetch("/runs/" + job["runId"])


def save(name, data):
    (args.output / name).write_text(json.dumps(data, indent=2) + "\n")


baseline = fetch("/baseline")
baseline_id = baseline["runId"]
scenario = finished(fetch("/runs", {
    **baseline["scenario"], "id": "Feeder frequency · Kajang",
    "edits": [{"type": "feeder_frequency", "zoneId": "kajang", "value": 2}],
}))
rows_checked = 0
for run in (baseline, scenario):
    for engine in ("matsim", "assignment"):
        data = fetch(f"/runs/{run['runId']}/links.csv?engine={engine}", raw=True)
        origin = baseline["nativeRoadMetrics"] if engine == "matsim" else {
            link["id"]: link["periods"] for link in baseline["links"]
        }
        target = run["nativeRoadMetrics"] if engine == "matsim" else {
            link["id"]: link["periods"] for link in run["links"]
        }
        rows = list(csv.DictReader(io.StringIO(data.decode())))
        assert len(rows) == len(target) * 3
        for row in rows:
            key, period = row["linkId"], row["period"]
            current = target[key][period]["vehiclesPerHour"]
            reference = origin[key][period]["vehiclesPerHour"]
            assert abs(float(row["vehiclesPerHour"]) - current) < 1e-4
            assert abs(float(row["baselineVehiclesPerHour"]) - reference) < 1e-4
            assert abs(float(row["changeVehiclesPerHour"]) - (current - reference)) < 1e-4
            assert row["spatialResolution"] == "representative regional corridor"
            if engine == "matsim":
                assert int(row["sampleEntries"]) == target[key][period]["sampleCount"]
            rows_checked += 1
save("corridor-exports.json", {"baseline": baseline_id, "scenario": scenario["runId"],
     "linksPerRun": len(baseline["links"]), "rowsChecked": rows_checked,
     "checks": ["period", "reference and scenario levels", "signed delta", "native event count", "geographic resolution"]})

archive = zipfile.ZipFile(io.BytesIO(fetch(f"/runs/{baseline_id}/population.zip", raw=True)))
manifest = json.loads(archive.read("manifest.json"))
def table(name):
    return list(csv.DictReader(io.StringIO(archive.read(name + ".csv").decode())))
households = {r["householdId"] for r in table("households")}
people = {r["personId"] for r in table("persons") if r["householdId"] in households}
tours = {r["tourId"] for r in table("tours") if r["personId"] in people}
journeys = {r["journeyId"] for r in table("journeys") if r["tourId"] in tours}
legs = table("legs")
assert len(households) == manifest["counts"]["households"]
assert len(people) == manifest["counts"]["persons"]
assert len(tours) == manifest["counts"]["tours"]
assert len(journeys) == manifest["counts"]["journeys"]
assert all(r["journeyId"] in journeys for r in legs)
assert abs(manifest["expanded"]["residents"] - baseline["validation"]["population"]) < 0.01
save("population-audit.json", {**manifest, "allToursLinked": True})

native = finished(fetch(f"/runs/{baseline_id}/native", {}))
product = native["engineProducts"]["matsim"]
assert product["arrivals"] == product["inputPlans"]
assert product["transit"]["completedPassengerPlans"] + product["transit"]["deferredPassengerPlans"] == product["transit"]["passengerPlans"]
save("native-job.json", {"runId": native["runId"], "parentRunId": baseline_id,
     "engine": product["engine"], "sample": product["samplingRate"], "roadPlans": product["inputPlans"],
     "roadArrivals": product["arrivals"], "transit": product["transit"], "eventHash": product["eventsSHA256"]})
print(baseline_id, scenario["runId"], rows_checked, "corridor export rows and native sample verified")
