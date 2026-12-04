"""Resolve locally imported evidence into bounded model inputs and validation rows."""

import collections
import json
import os
import re
import tempfile
from pathlib import Path
from sources.imports import normalize_import, FIELDS

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "runtime/imports"


def store(kind, payload, filename):
    data = normalize_import(kind, payload, filename)
    if data["kind"] == "diary":
        # The model needs weighted cell totals; individual diary labels are local identifiers.
        for r in data["rows"]:
            r.pop("person_id", None)
    LOCAL.mkdir(parents=True, exist_ok=True)
    target = LOCAL / (data["metadata"]["id"] + ".json")
    with tempfile.NamedTemporaryFile("w", dir=LOCAL, delete=False) as f:
        json.dump(data, f, separators=(",", ":"))
        tmp = f.name
    os.replace(tmp, target)
    return {"kind": kind, **data["metadata"]}


def resolve(ids):
    datasets = []
    for identifier in ids:
        if not re.fullmatch(
            r"(od|diary|road_count|walking_count|transit_gate|taxi_summary)-[0-9a-f]{16}",
            identifier,
        ):
            raise ValueError("Invalid local evidence identifier")
        path = LOCAL / (identifier + ".json")
        if not path.is_file():
            raise ValueError(
                "Local source unavailable. Reimport its CSV or Parquet file."
            )
        datasets.append(json.loads(path.read_text()))
    return datasets


def raw_inputs(doc, datasets):
    output = dict(doc)
    overrides = {}
    for r in doc.get("odOverrides", []):
        overrides[
            (r["origin"], r["destination"], r["period"], r["mode"], r["purpose"])
        ] = r
    taxi = {}
    for source in datasets:
        rows = source["rows"]
        kind = source["kind"]
        if kind in ("od", "diary"):
            cells = {}
            for r in rows:
                group = tuple(
                    r[k] for k in ("origin", "destination", "period", "mode", "purpose")
                )
                if group not in cells:
                    cells[group] = {k: v for k, v in r.items() if k in FIELDS["od"]}
                    cells[group]["trips"] = 0
                cells[group]["trips"] += r["trips"] * r.get("weight", 1)
            overrides.update(cells)
        elif kind == "taxi_summary":
            groups = collections.defaultdict(list)
            for row in rows:
                groups[(row["zone"], row["period"])].append(row)
            for (zone, period), sample in groups.items():
                pickups = sum(r["pickups"] for r in sample)
                occupied = sum(r["occupied_km"] for r in sample)
                if not pickups or not occupied:
                    raise ValueError(
                        "A taxi wait/empty ratio requires positive pickups and occupied km in its zone and period"
                    )
                wait = (
                    sum(r["pickups"] * r["mean_wait_minutes"] for r in sample) / pickups
                )
                ratio = sum(r["empty_km"] for r in sample) / occupied
                taxi[zone, period] = {
                    "zone": zone,
                    "period": period,
                    "taxiWaitMinutes": wait,
                    "taxiEmptyRatio": ratio,
                }
    if overrides:
        output["odOverrides"] = list(overrides.values())
    if taxi:
        output["taxiByZonePeriod"] = [*doc.get("taxiByZonePeriod", []), *taxi.values()]
    return output


def model_input(doc, datasets):
    from model.observations import apply_counts

    return apply_counts(raw_inputs(doc, datasets), datasets)[0]


def compare(result, datasets):
    from model.observations import apply_counts

    _, auds = apply_counts(raw_inputs(result["scenario"], datasets), datasets)
    evidence = []
    links = {l["id"]: l for l in result["links"]}
    for ds in datasets:
        typ = ds["kind"]
        meta = ds["metadata"]
        entry = {**meta, "kind": typ}
        if typ in ("od", "diary", "taxi_summary"):
            entry["use"] = (
                "Applied to matching model cells. Diary sampling weight and taxi pickup weights are applied once."
            )
        elif typ == "road_count":
            checks = []
            for r in ds["rows"]:
                link = links.get(r.get("link_id"))
                p = r["period"]
                valid = (
                    link
                    and p in link["periods"]
                    and r["units"] == "vehicles_per_hour"
                    and r["date"] == result["provenance"]["serviceDate"]
                )
                if valid and r.get("direction") in (
                    link["id"],
                    f"{link['origin']}->{link['destination']}",
                    f"{link['origin']} → {link['destination']}",
                ):
                    sample = link["periods"][p]
                    v = (
                        sample["vehiclesPerHour"]
                        if r["vehicle_class"] == "all"
                        else sample["byClass"].get(r["vehicle_class"])
                    )
                    if v is not None:
                        checks.append(
                            {
                                "site": r["site"],
                                "linkId": link["id"],
                                "period": p,
                                "observed": r["count"],
                                "modelled": v,
                                "residual": v - r["count"],
                                "unit": r["units"],
                            }
                        )
                        continue
                checks.append(
                    {
                        "site": r["site"],
                        "status": "Unmatched date, aggregation, directed link, interval or class",
                    }
                )
            entry.update(use="Held-out validation only", checks=checks)
        else:
            rows = [row for row in auds if row.get("dataset") == meta["id"]]
            entry.update(
                use="Local odds updated from matched training data"
                if any(row["updated"] for row in rows)
                else "Validation and crosswalk evidence",
                checks=rows,
            )
        evidence.append(entry)
    return evidence
