import csv
import io
import json
import zipfile
from pathlib import Path
from fastapi.testclient import TestClient
from server.app import app
from server import evidence
from model import default_scenario

client = TestClient(app)

def test_population_export_handles_unavailable_detailed_paths():
    baseline = client.get("/api/v1/baseline").json()
    response = client.get("/api/v1/runs/" + baseline["runId"] + "/population.zip")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert abs(manifest["expanded"]["residents"] - baseline["validation"]["population"]) < 0.01
        journeys = list(csv.DictReader(io.StringIO(archive.read("journeys.csv").decode())))
        assert len(journeys) == manifest["counts"]["journeys"]
        assert all(j["primaryMode"] or j["routingStatus"] == "unrouted demand" for j in journeys)


def test_baseline_and_export_agree_for_both_engines():
    r = client.get("/api/v1/baseline").json()
    for engine in ("matsim", "assignment"):
        detail = client.get(
            f"/api/v1/runs/{r['runId']}/links",
            params={"period": "am", "engine": engine},
        ).json()
        csvfile = client.get(
            f"/api/v1/runs/{r['runId']}/links.csv", params={"engine": engine}
        )
        rows = {
            (row["linkId"], row["period"]): row
            for row in csv.DictReader(io.StringIO(csvfile.text))
        }
        assert detail["rows"]
        for link in detail["rows"]:
            exported = rows[link["id"], "am"]
            assert float(exported["vehiclesPerHour"]) == link["vehiclesPerHour"]
            assert float(exported["changeVehiclesPerHour"]) == 0


def test_departures_use_operator_calendar_and_keep_frequency_windows():
    r = client.get("/api/v1/stations/rkl:AG18/departures?minute=480")
    assert r.status_code == 200 and r.json()["serviceDate"] == "2026-12-09"
    assert r.json()["rows"] and any(
        x["precision"] == "frequency window" for x in r.json()["rows"]
    )
    assert r.json()["observationTime"] is None


def test_bad_geometry_and_unknown_zones_rejected():
    for edit in (
        {"type": "crossing", "zoneId": "outside", "value": 1},
        {"type": "feeder_route", "zoneId": "kajang", "value": 1},
        {
            "type": "rezoning",
            "zoneId": "kajang",
            "value": 0.2,
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]],
            },
        },
    ):
        assert (
            client.post(
                "/api/v1/runs", json={**default_scenario(), "edits": [edit]}
            ).status_code
            == 422
        )


def test_imported_diaries_and_taxi_units(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "LOCAL", tmp_path)
    source = Path(__file__).resolve().parents[1] / "sources/templates"
    ids = []
    for kind in ("diary", "taxi_summary"):
        resp = client.post(
            "/api/v1/import/" + kind, content=(source / (kind + ".csv")).read_bytes()
        )
        assert resp.status_code == 200
        ids.append(resp.json()["id"])
    docs = evidence.resolve(ids)
    data = evidence.model_input(default_scenario(), docs)
    assert data["odOverrides"][0]["trips"] == 20
    assert "person_id" not in docs[0]["rows"][0]
    assert data["taxiByZonePeriod"][0]["zone"] == "petaling-jaya"
    assert abs(data["taxiByZonePeriod"][0]["taxiEmptyRatio"] - 110 / 362) < 1e-7
    assert (
        client.post("/api/v1/import/road_count", content=b"bad\n1").status_code == 422
    )


def test_archive_has_bus_timestamps():
    d = client.get("/api/v1/observations/buses").json()
    assert len(d["feeds"]) == 2 and all(
        f["status"] in ("archived", "outage") for f in d["feeds"]
    )
    assert all(row["timestamp"] for f in d["feeds"] for row in f["observations"])
