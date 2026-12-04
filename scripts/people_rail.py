"""Build the baseline's observed station-to-station journeys from locked operator sources."""
import argparse
import csv
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from math import asin, cos, radians, sin, sqrt
from xml.etree import ElementTree
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import pyarrow.parquet as parquet
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parents[1]
DATE = "2025-10-15"
KTMB_ALIASES = {
    "Bandar Tasek Selatan": "BDR TASEK SELATAN",
    "Batu Kentonmen": "BATU KENTOMENN",
    "Jalan Kastam": "JLN KASTAM",
    "Kampung Dato Harun": "KG DATO HARUN",
    "Kampung Raja Uda": "KG RAJA UDA",
    "Midvalley": "PERHENTIAN MIDVALLEY",
    "Pelabuhan Klang Selatan": "PEL KLANG SEL",
}
RAPID_ALIASES = {"KG18: Bukit Bintang": "KG18A"}
FEEDS = {"hourly": ("komuterod", "ktmb"), "daily": ("rapidod", "rkl")}


def text_key(label):
    name = unicodedata.normalize("NFKD", label).upper()
    return re.sub(r"[^A-Z0-9]", "", name)


def gate_code(label):
    code = label.split(":", 1)[0].strip().upper()
    match = re.fullmatch(r"([A-Z]+)0*(\d+)([A-Z]*)", code)
    if not match:
        return code
    line, number, suffix = match.groups()
    return f"{'PY' if line == 'PYL' else line}{int(number)}{suffix}"


def is_margin(label):
    return label.split(":", 1)[0].strip().upper() == "A0" or text_key(label) == "ALLSTATIONS"


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metres(a, b):
    lon1, lat1, lon2, lat2 = map(radians, (*a, *b))
    haversine = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return round(12742000 * asin(sqrt(haversine)))


def railway_evidence(root):
    xml = ElementTree.parse(root / "sources/people_rail_stops.osm").getroot()
    nodes = {int(row.get("id")): row for row in xml.findall("node")}
    stops = {}
    for relation in xml.findall("relation"):
        relation_name = relation.find("tag[@k='name']").get("v")
        if relation.find("tag[@k='public_transport']").get("v") != "stop_area":
            raise ValueError(f"Unexpected OSM relation type for {relation_name}")
        points = []
        for member in relation.findall("member[@role='stop']"):
            node = nodes[int(member.get("ref"))]
            tags = {tag.get("k"): tag.get("v") for tag in node.findall("tag")}
            if (tags.get("name") != relation_name or tags.get("public_transport") != "stop_position"
                    or tags.get("railway") != "stop" or tags.get("train") != "yes"):
                raise ValueError(f"Unverified train stop for {relation_name}")
            points.append({"id": int(node.get("id")), "lon": float(node.get("lon")), "lat": float(node.get("lat"))})
        if len(points) != 2:
            raise ValueError(f"Expected two train-stop positions for {relation_name}")
        stops[text_key(relation_name)] = {"osmStopArea": int(relation.get("id")), "osmStops": points}
    return stops


def checked_location(stop_id, raw_name, lon, lat, evidence):
    # Only the locked KTMB records sharing this known erroneous point are reviewed.
    if stop_id not in ("ktmb:53500", "ktmb:53600"):
        return lon, lat, {}
    pos = evidence[text_key(raw_name)]
    stop = pos["osmStops"][0]
    separation = metres((lon, lat), (stop["lon"], stop["lat"]))
    corrected = stop_id == "ktmb:53500"
    if (lon, lat) != (101.61143, 3.083373) or (corrected and separation < 1000) or (not corrected and separation > 40):
        raise ValueError(f"Re-review source coordinates for {stop_id}")
    checked = {"originalGtfs": [lon, lat], "distanceFromGtfsToMappedStopM": separation, **pos,
               "displaySource": "OSM named train stop" if corrected else "GTFS confirmed by OSM"}
    return (stop["lon"] if corrected else lon), (stop["lat"] if corrected else lat), {"coordinateAudit": checked}


def read_stop_index(path, feed, zones, inventory, evidence):
    with zipfile.ZipFile(path) as archive:
        reader = csv.DictReader(io.StringIO(archive.read("stops.txt").decode("utf-8-sig")))
        index = defaultdict(list)
        for row in reader:
            stop_id = f"{feed}:{row['stop_id']}"
            lon, lat = float(row["stop_lon"]), float(row["stop_lat"])
            lon, lat, audit = checked_location(stop_id, row["stop_name"], lon, lat, evidence)
            point = Point(lon, lat)
            zones_here = [zone_id for zone_id, polygon in zones if polygon.covers(point)]
            if len(zones_here) > 1:
                raise ValueError(f"Multiple reporting zones cover {stop_id}: {zones_here}")
            zone = zones_here[0] if zones_here else None
            status = "matched" if zone and stop_id in inventory else "outsideArea" if not zone else "outsideInventory"
            station = {"id": stop_id, "name": row["stop_name"].strip(), "lon": lon, "lat": lat, "zone": zone,
                       "network": "komuter" if feed == "ktmb" else "rapid-rail", **audit}
            key = text_key(row["stop_name"]) if feed == "ktmb" else gate_code(row["stop_id"])
            index[key].append((status, station))
    return index


def resolve(label, feed, index):
    if text_key(label) in {"PENALTY", "UNKNOWN"}:
        return "administrative", None
    key = (text_key(KTMB_ALIASES.get(label, label)) if feed == "ktmb"
           else gate_code(RAPID_ALIASES.get(label, label)))
    candidates = index.get(key, [])
    if len(candidates) != 1:
        return ("ambiguous" if candidates else "unmatched"), None
    return candidates[0]


def exclusion(origin, destination):
    statuses = (origin, destination)
    for category in ("administrative", "ambiguous", "unmatched", "outsideInventory"):
        if category in statuses:
            return category
    if statuses.count("outsideArea") == 2:
        return "bothOutsideArea"
    if "outsideArea" in statuses:
        return "oneOutsideArea"
    return None


def build_pairs(rows, resolution, matches):
    seen = {}
    pairs = {}
    counts = {k: 0 for k in ("publishedRows", "publishedTrips", "subtotalRowsRemoved", "subtotalTripsRemoved",
                              "duplicateRowsRemoved", "duplicateTripsRemoved", "sourceRows", "sourceTrips",
                              "matchedRows", "matchedTrips", "explicitZeroRows", "sameStationRows", "sameStationTrips")}
    excluded = defaultdict(lambda: {"rows": 0, "trips": 0})
    station_ids = set()
    published_margins = {"origin": {}, "destination": {}}
    source_totals = {"origin": Counter(), "destination": Counter()}
    for row in rows:
        origin, dest = row["origin"], row["destination"]
        trips = row["ridership"]
        if type(trips) is not int or trips < 0:
            raise ValueError(f"Unexpected ridership for {origin}, {dest}: {trips!r}")
        counts["publishedRows"] += 1
        counts["publishedTrips"] += trips
        if is_margin(origin) or is_margin(dest):
            counts["subtotalRowsRemoved"] += 1
            counts["subtotalTripsRemoved"] += trips
            if is_margin(origin) != is_margin(dest):
                direction, station_label = ("destination", dest) if is_margin(origin) else ("origin", origin)
                previous = published_margins[direction].setdefault(station_label, trips)
                if previous != trips:
                    raise ValueError(f"Conflicting {direction} subtotal for {station_label}")
            continue
        time = ()
        if resolution == "hourly":
            hour = datetime.strptime(row["time"], "%H:%M")
            if hour.minute != 0:
                raise ValueError(f"Expected hourly bin, got {row['time']}")
            time = (hour.hour,)
        source_key = (origin, dest, *time)
        if source_key in seen:
            if trips != seen[source_key]:
                raise ValueError(f"Conflicting duplicate source count for {source_key}")
            counts["duplicateRowsRemoved"] += 1
            counts["duplicateTripsRemoved"] += trips
            continue
        seen[source_key] = trips
        source_totals["origin"][origin] += trips
        source_totals["destination"][dest] += trips
        counts["sourceRows"] += 1
        counts["sourceTrips"] += trips
        left, right = matches[origin], matches[dest]
        reason = exclusion(left[0], right[0])
        if reason:
            excluded[reason]["rows"] += 1
            excluded[reason]["trips"] += trips
            continue
        a, b = left[1]["id"], right[1]["id"]
        key = (a, b, *time)
        if key in pairs:
            raise ValueError(f"Different source labels resolve to the same OD cell: {key}")
        pairs[key] = trips
        station_ids.update((a, b))
        counts["matchedRows"] += 1
        counts["matchedTrips"] += trips
        counts["explicitZeroRows"] += trips == 0
        if a == b:
            counts["sameStationRows"] += 1
            counts["sameStationTrips"] += trips
    counts["matchedStations"] = len(station_ids)
    counts["matchedOriginStations"] = len({key[0] for key in pairs})
    counts["matchedDestinationStations"] = len({key[1] for key in pairs})
    counts["verifiedPublisherSubtotals"] = {}
    for direction, margins in published_margins.items():
        if any(source_totals[direction][label] != count for label, count in margins.items()):
            raise ValueError(f"Station-pair detail does not reconcile to publisher {direction} subtotal")
        counts["verifiedPublisherSubtotals"][direction] = len(margins)
    counts["excluded"] = dict(sorted(excluded.items()))
    counts["excludedStations"] = {label: {"reason": status, "gtfsId": stop["id"] if stop else None}
                                  for label, (status, stop) in sorted(matches.items()) if status != "matched"}
    counts["matchedShareOfSourceTrips"] = round(counts["matchedTrips"] / counts["sourceTrips"], 6) if counts["sourceTrips"] else None
    if resolution == "hourly":
        counts["reportedTransactionHours"] = sorted({key[2] for key in seen})
        counts["matchedTransactionHours"] = sorted({key[2] for key in pairs})
    if (counts["sourceRows"] != len(pairs) + sum(c["rows"] for c in excluded.values())
            or counts["sourceTrips"] != sum(pairs.values()) + sum(c["trips"] for c in excluded.values())):
        raise ValueError("The station matches failed to reconcile to source counts")
    return pairs, counts


def inventory_coverage(index, included):
    available = [station for group in index.values() for status, station in group if status == "matched"]
    used = [s for s in available if s["id"] in included]
    missing = []
    for station in sorted(available, key=lambda item: item["id"]):
        if station["id"] in included:
            continue
        nearby = sorted((metres((station["lon"], station["lat"]), (s["lon"], s["lat"])), s["id"])
                        for s in used if text_key(s["name"]) == text_key(station["name"]))
        row = {"id": station["id"], "name": station["name"]}
        if nearby and nearby[0][0] < 100:
            row.update(sameNamedObservedCode=nearby[0][1], distanceM=nearby[0][0])
        missing.append(row)
    excluded = sorted(s["id"] for group in index.values() for status, s in group if status == "outsideInventory")
    return {"regionalCodes": len(available), "codesWithoutOD": missing, "inBoundaryOutsideRegionalInventory": excluded}


def build(root=ROOT, date=DATE):
    lock = json.loads((root / "sources/inputs.lock.json").read_text())
    snapshots = root / "sources/snapshots"

    def locked(key):
        path = snapshots / lock[key]["bundled"]
        if checksum(path) != lock[key]["sha256"]:
            raise ValueError(f"Snapshot checksum mismatch: {key}")
        return path

    data = root / "public/data"
    zone_file, station_file = data / "authorities.geojson", data / "stations.geojson"
    zones = [(feature["properties"]["id"], shape(feature["geometry"]))
             for feature in json.loads(zone_file.read_text())["features"]]
    inventory = {feature["properties"]["id"] for feature in json.loads(station_file.read_text())["features"]}
    evidence = railway_evidence(root)
    coverage, by_resolution, stations = {}, {}, {}
    for resolution, (od, feed) in FEEDS.items():
        index = read_stop_index(locked(feed), feed, zones, inventory, evidence)
        rows = parquet.read_table(locked(od), filters=[("date", "=", datetime.fromisoformat(date))]).to_pylist()
        if not rows:
            raise ValueError(f"{resolution} source contains no rows for {date}")
        labels = {row[k] for row in rows for k in ("origin", "destination") if not is_margin(row[k])}
        matches = {label: resolve(label, feed, index) for label in labels}
        pairs, counts = build_pairs(rows, resolution, matches)
        included = {k for key in pairs for k in key[:2]}
        for label, (status, station) in sorted(matches.items()):
            if status == "matched" and station["id"] in included:
                entry = stations.setdefault(station["id"], {**station, "sourceLabels": []})
                entry["sourceLabels"].append(label)
        by_resolution[resolution] = pairs
        counts["inventory"] = inventory_coverage(index, included)
        coverage[resolution] = counts
    station_rows = [stations[k] for k in sorted(stations)]
    ids = {s["id"]: i for i, s in enumerate(station_rows)}
    cells = {r: [[ids[a], ids[b], *hour, trips] for (a, b, *hour), trips in sorted(pairs.items())]
             for r, pairs in by_resolution.items()}

    def source(key):
        return {k: lock[key][k] for k in ("url", "sha256", "bytes")}

    sources = {
        "hourly": {**source("komuterod"), "publisher": "Keretapi Tanah Melayu Berhad / data.gov.my",
                   "catalogue": "https://data.gov.my/data-catalogue/ridership_od_komuter",
                   "licence": "CC BY 4.0", "measure": "Trips between the stated origin and destination in the hour of the ticket transaction (KITS). The exact train departure and arrival times are unknown."},
        "daily": {**source("rapidod"), "publisher": "Prasarana Malaysia Berhad / data.gov.my",
                  "catalogue": "https://data.gov.my/data-catalogue/ridership_od_rapidrail_daily",
                  "licence": "CC BY 4.0", "measure": "Trips between the stated entry and exit stations for the whole day. The source provides no hour."},
        "gtfs": {"catalogue": "https://developer.data.gov.my/realtime-api/gtfs-static",
                 "ktmb": source("ktmb"), "rapidRail": source("rkl"), "licence": "CC BY 4.0",
                 "regionalStationInventory": "stations.geojson", "inventorySha256": checksum(station_file),
                 "inventoryServiceDate": "2026-12-09", "note": "Later official GTFS stop inventory supplies station identity and coordinates for the 2025 observations."},
        "geography": {"boundaries": "authorities.geojson", "sha256": checksum(zone_file),
                      "date": "2025-01-01", "licence": "© OpenStreetMap contributors, ODbL 1.0",
                      "stationPositionEvidence": {"extract": "sources/people_rail_stops.osm", "sha256": checksum(root / "sources/people_rail_stops.osm"),
                                                  "method": "Named train stop nodes and their parent stop areas from the locked PBF. Used to distinguish Seri Setia from Setia Jaya."},
                      "source": source("pbf"), "reportingZones": len(zones)},
    }
    return {"version": 1, "date": date, "timeZone": "Asia/Kuala_Lumpur", "stations": station_rows, **cells,
            "coverage": coverage, "sources": sources, "definitions": {
                "hourly": "[originStationIndex, destinationStationIndex, transactionHour0To23, observedTrips]",
                "daily": "[originStationIndex, destinationStationIndex, observedAllDayTrips]",
                "scope": "Directed trips between official GTFS stations inside the reporting authorities. Counts measure trips, which can include repeated travel by the same person.",
                "missing": "An absent cell has no retained observation. Explicit publisher zeroes are preserved. Self-pairs are retained.",
                "matching": "Komuter uses unique normalized GTFS names with documented aliases. Rapid Rail uses distinct line-station gate codes, ignores numeric padding, maps PYL to PY, and applies one reviewed gate-code alias. Multiple candidates are withheld.",
                "ktmbNameAliases": KTMB_ALIASES, "rapidGateAliases": RAPID_ALIASES,
                "coverage": "sourceRows and sourceTrips exclude subtotal and duplicate records. Exclusions count once per directed OD cell. Administrative labels, ambiguous IDs, unmatched IDs, station inventory, and geography are checked in that order."}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=DATE)
    parser.add_argument("--output", type=Path, default=ROOT / "public/data/people-rail.json")
    args = parser.parse_args()
    result = build(date=args.date)
    args.output.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    for key in FEEDS:
        c = result["coverage"][key]
        print(f"{key}: {c['matchedRows']:,} OD cells, {c['matchedTrips']:,}/{c['sourceTrips']:,} source trips")


if __name__ == "__main__":
    main()
