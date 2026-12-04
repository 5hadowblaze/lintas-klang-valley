"""Extract school and healthcare sites from the dated OSM input, inside the reporting union."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from shapely import STRtree
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]


def extract(pbf):
    digest = hashlib.file_digest(open(pbf, "rb"), "sha256").hexdigest()
    lock = json.loads((ROOT / "sources/inputs.lock.json").read_text())
    if digest != lock["pbf"]["sha256"]:
        raise ValueError("Supply the locked 1 January 2025 Geofabrik source")
    zones = json.loads((ROOT / "public/data/authorities.geojson").read_text())[
        "features"
    ]
    boundaries = [shape(f["geometry"]) for f in zones]
    names = [f["properties"]["id"] for f in zones]
    tree = STRtree(boundaries)
    with tempfile.TemporaryDirectory() as folder:
        subset = Path(folder) / "amenities.osm.pbf"
        features = Path(folder) / "facilities.geojson"
        subprocess.run(
            [
                "osmium",
                "tags-filter",
                "-F",
                "pbf",
                str(pbf),
                "nwr/amenity=school,hospital,clinic",
                "-o",
                str(subset),
            ],
            check=True,
        )
        subprocess.run(
            [
                "osmium",
                "export",
                str(subset),
                "-u",
                "type_id",
                "--geometry-types",
                "point,polygon",
                "-o",
                str(features),
            ],
            check=True,
        )
        records = []
        for f in json.loads(features.read_text())["features"]:
            kind = f["properties"].get("amenity")
            if kind not in ("school", "hospital", "clinic"):
                continue
            geom = shape(f["geometry"])
            if geom.is_empty:
                continue
            point = geom.representative_point()
            matches = tree.query(point, predicate="intersects")
            if len(matches):
                records.append(
                    (
                        kind,
                        geom,
                        dict(
                            id=str(f["id"]),
                            kind=kind,
                            name=f["properties"].get("name", ""),
                            zone=names[int(matches[0])],
                            lon=round(point.x, 6),
                            lat=round(point.y, 6),
                        ),
                    )
                )
    # A tagged node inside a tagged site of the same type is a common double representation.
    sites = [(kind, geom) for kind, geom, _ in records if geom.geom_type != "Point"]
    surfaces = STRtree([geom for _, geom in sites])
    rows = [
        row
        for kind, geom, row in records
        if geom.geom_type != "Point"
        or not any(
            sites[idx][0] == kind
            for idx in surfaces.query(geom, predicate="intersects")
        )
    ]
    return dict(
        source="OpenStreetMap contributors via Geofabrik",
        sourceDate="2025-01-01",
        licence="ODbL 1.0",
        sourceSha256=digest,
        units="mapped sites",
        crs="EPSG:4326",
        rows=rows,
        excludedDuplicatePointCount=len(records) - len(rows),
        limits="One interior point per mapped school, clinic or hospital. Nested same-type nodes removed. Different campuses and unmapped facilities can affect the totals. No capacity, opening hours or lift availability is inferred.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pbf", type=Path)
    args = parser.parse_args()
    result = extract(args.pbf)
    (ROOT / "public/data/facilities.json").write_text(
        json.dumps(result, separators=(",", ":"), ensure_ascii=False)
    )
    print(
        len(result["rows"]),
        "mapped sites in",
        len({row["zone"] for row in result["rows"]}),
        "areas",
    )
