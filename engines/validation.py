"""Held-out Rapid Rail gate-pair diagnostic and sensitivity of regional totals.

A conditional gate allocation is fitted only to training gate-pair records.
Errors remain gate trips; this diagnostic does not infer household OD from gates.
"""

import collections
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
import optuna
import pyarrow.parquet as pq
from SALib.sample import morris as sample_morris
from SALib.analyze import morris
from shapely.geometry import shape, Point
from model import default_scenario, simulate

data = ROOT / "public/data"
result = simulate()
polygons = [
    (f["properties"]["id"], shape(f["geometry"]))
    for f in json.loads((data / "authorities.geojson").read_text())["features"]
]


def code(value):
    s = value.split(":")[0].strip()
    import re

    return re.sub(r"^([A-Z]+)0+(\d)", r"\1\2", s)


station_zone = {}
for f in json.loads((data / "stations.geojson").read_text())["features"]:
    p = f["properties"]
    if p["feed"] != "rkl":
        continue
    coord = Point(f["geometry"]["coordinates"])
    for z, polygon in polygons:
        if polygon.covers(coord):
            station_zone[code(p["stopId"])] = z
            break
raw = pq.read_table(data / "rapidod-20251015.parquet").to_pylist()
od = collections.Counter()
for row in result["od"]:
    if row["mode"] in ("transit", "bike_transit"):
        od[(row["origin"], row["destination"])] += row["journeys"]
training_out = collections.Counter()
training_in = collections.Counter()
train = []
test = []
for r in raw:
    o, d = code(r["origin"]), code(r["destination"])
    if o not in station_zone or d not in station_zone:
        continue
    record = (o, d, r["ridership"])
    if r["fold"] == "training":
        training_out[o] += r["ridership"]
        training_in[d] += r["ridership"]
        train.append(record)
    else:
        test.append(record)


def predictions(weight, subset):
    outs = {s: (1 + training_out[s]) ** weight for s in station_zone}
    ins = {s: (1 + training_in[s]) ** weight for s in station_zone}
    o_tot = collections.Counter()
    d_tot = collections.Counter()
    for s, z in station_zone.items():
        o_tot[z] += outs[s]
        d_tot[z] += ins[s]
    return np.array(
        [
            od[station_zone[o], station_zone[d]]
            * outs[o]
            * ins[d]
            / (o_tot[station_zone[o]] * d_tot[station_zone[d]])
            for o, d, _ in subset
        ]
    )


def score(trial):
    pred = predictions(trial.suggest_float("stationPopularityExponent", 0, 1.3), train)
    return float(np.abs(pred - np.array([r[2] for r in train])).mean())


optuna.logging.set_verbosity(optuna.logging.WARNING)
study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=2025))
study.optimize(score, n_trials=32)
exponent = study.best_params["stationPopularityExponent"]


def residuals(rows, pred):
    obs = np.array([r[2] for r in rows])
    return {
        "rows": len(rows),
        "observedGateTrips": int(obs.sum()),
        "modelled": round(float(pred.sum()), 2),
        "meanAbsoluteError": round(float(np.abs(pred - obs).mean()), 3),
        "meanBias": round(float(np.mean(pred - obs)), 3),
        "rmse": round(float(np.sqrt(np.square(pred - obs).mean())), 3),
    }


pred = predictions(exponent, test)
by_zone = {}
for z, _ in polygons:
    take = [i for i, r in enumerate(test) if station_zone[r[0]] == z]
    if take:
        by_zone[z] = residuals([test[i] for i in take], pred[take])
problem = {
    "num_vars": 3,
    "names": ["tripsPerResident", "carOccupancy", "taxiWaitMinutes"],
    "bounds": [[1.8, 2.5], [1.2, 1.7], [4, 12]],
}
X = sample_morris.sample(problem, 8, num_levels=4, seed=2025)
Y = []
for row in X:
    spec = {
        **default_scenario(),
        "id": "sensitivity",
        "parameters": dict(zip(problem["names"], row.astype(float))),
    }
    Y.append(simulate(spec)["summary"]["vehicleKm"])
eff = morris.analyze(problem, X, np.array(Y), num_levels=4, seed=2025)
out = {
    "engine": "Optuna 5.1.0 holdout diagnostic; SALib 1.6.0 Morris screening",
    "runId": result["runId"],
    "units": "daily Rapid Rail gate trips per station pair, 2025-10-15",
    "method": "Rail-primary and bike-to-transit zonal demand allocated by training-only station usage in the same zone. Crosswalk by normalized operator code and 2025 boundary; partial rail network. This conditional gate allocation is independent of the route-choice display.",
    "totalPublishedRows": len(raw),
    "unmatchedRows": len(raw) - len(train) - len(test),
    "train": residuals(train, predictions(exponent, train)),
    "holdout": residuals(test, pred),
    "heldoutByOriginAuthority": by_zone,
    "trainingTrials": 32,
    "fittedExponent": exponent,
    "interpretation": "A positive bias means overprediction. A coarse zonal rail estimate and historical feed mismatch contribute to residuals. No car-driver or local walking OD is validated by these gate pairs.",
    "sensitivity": {
        "outcome": "regional vehicle-km / weekday",
        "design": "Morris 8 trajectories, 4 levels; common seed 2025",
        "inputs": {
            key: {"range": bound, "meanAbsoluteElementaryEffect": round(float(mu), 1)}
            for key, bound, mu in zip(
                problem["names"], problem["bounds"], eff["mu_star"]
            )
        },
    },
    "roadCoverage": "MOT publishes all-vehicle annual ADT at named sites. Unknown direction and exact count locations prevent a like-for-like comparison to bundled directional corridor rates.",
    "busCoverage": "KRI movement-only speeds exclude dwell. They cannot validate whole passenger door-to-door travel times. Import matching run endpoints, time intervals and observed running times for period residuals.",
}
(ROOT / "public/diagnostics/validation.json").write_text(
    json.dumps(out, indent=2, allow_nan=False)
)
