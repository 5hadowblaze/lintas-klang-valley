"""Fetch regional building batches and compile locally versioned, offline display tiles.

Requires overturemaps, shapely, pyarrow, Tippecanoe. Snapshot each bbox/type in
a reusable scratch directory, then clip against the reporting union for tiling.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor

import overturemaps
import pyarrow.parquet as pq
import shapely
from shapely.geometry import shape, box

RELEASE = "2026-11-18.0"
EXTENT = (100.95, 2.43, 102.10, 3.65)
KINDS = ("building", "building_part")
# OSM 2025-06-02 tile centroids of the towers' upper building parts.
LANDMARKS = [(101.711425, 3.157605, 46), (101.712156, 3.158233, 46),
             (101.703758, 3.152860, 29), (101.700681, 3.141611, 60)]

def fetch(job):
    path, kind, extent = job
    if path.exists():
        return
    reader = overturemaps.record_batch_reader(kind, bbox=extent, release=RELEASE,
                                               connect_timeout=60, request_timeout=180)
    dest = path.with_suffix(".partial")
    writer = None
    try:
        for batch in reader:
            columns = ["id", "geometry", "height", "min_height", "num_floors",
                       "min_floor", "is_underground", "bbox"]
            if kind == "building":
                columns.append("has_parts")
            selected = batch.select(columns)
            if writer is None:
                writer = pq.ParquetWriter(dest, selected.schema, compression="zstd")
            writer.write_batch(selected)
    finally:
        if writer is not None:
            writer.close()
    if dest.exists():
        dest.replace(path)
    print("Fetched", path.name, flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--tippecanoe", default="tippecanoe")
    parser.add_argument("--boundary", type=Path)
    parser.add_argument("--fetch-only", action="store_true")
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    jobs = []
    for k in KINDS:
        for i in range(3):
            south = EXTENT[1] + i * (EXTENT[3] - EXTENT[1]) / 3
            north = EXTENT[1] + (i+1) * (EXTENT[3] - EXTENT[1]) / 3
            jobs.append((args.scratch / f"{RELEASE}-{k}-{i}.parquet", k,
                         (EXTENT[0], south, EXTENT[2], north)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(fetch,jobs))
    if args.fetch_only:
        return
    region = box(*EXTENT)
    if args.boundary:
        raw = json.loads(args.boundary.read_text())
        geom = [shape(f["geometry"]) for f in raw["features"]] if raw["type"]=="FeatureCollection" else [shape(raw.get("geometry",raw))]
        region = shapely.union_all(geom)
    shapely.prepare(region)
    count = Counter()
    seen = set()
    source = args.scratch / "tiles.ndjson"
    with source.open("w") as out:
        for path, kind, _ in jobs:
            if not path.exists(): continue
            for batch in pq.ParquetFile(path).iter_batches(batch_size=8192):
                rows = batch.to_pylist()
                geoms = shapely.from_wkb([x["geometry"] for x in rows])
                inside = shapely.intersects(region, geoms)
                covered = shapely.covers(region, geoms)
                for row, g, hit, whole in zip(rows, geoms, inside, covered):
                    if not hit or row["id"] in seen: continue
                    seen.add(row["id"])
                    if row.get("has_parts") or row["is_underground"]:
                        count["parent_or_underground_suppressed"] += 1
                        continue
                    height = row["height"]
                    if height is not None and height > 0:
                        provenance = "source height"
                    elif row["num_floors"] and row["num_floors"] > 0:
                        height, provenance = row["num_floors"] * 3.1, "levels × 3.1 m"
                    else:
                        height, provenance = 7.5, "imputed"
                    # The three landmarks each have an original display mesh. Only
                    # suppress tall geometry overlapping their small core footprint.
                    b = row['bbox']
                    lon, lat = (b['xmin']+b['xmax'])/2, (b['ymin']+b['ymax'])/2
                    if height > 85 and any(((lon-x)**2+(lat-y)**2) * 111000**2 < rad**2 for x,y,rad in LANDMARKS):
                        count["landmark_shell_suppressed"] += 1
                        continue
                    if not whole:
                        g = shapely.intersection(region,g)
                    if g.geom_type not in ("Polygon","MultiPolygon") or g.is_empty: continue
                    base = row["min_height"] if row["min_height"] is not None else (row["min_floor"] or 0)*3.1
                    props = dict(height=round(float(height),1),base=round(max(0,min(float(base),float(height))),1),heightSource=provenance)
                    # Overture UUID prefixes are often shared by features, so use
                    # a digest of the complete ID for the numeric vector-tile ID.
                    feature_id = int(hashlib.sha256(row['id'].encode()).hexdigest()[:13],16)
                    min_zoom = 13 if height >= 15 or g.area > 2e-7 else 14
                    out.write('{"type":"Feature","id":'+str(feature_id)+',"tippecanoe":{"minzoom":'+str(min_zoom)+'},"geometry":'+shapely.to_geojson(g)+',"properties":'+json.dumps(props,separators=(',',':'))+'}\n')
                    count[provenance]+=1
    city = Path("public/city")
    tmp = args.scratch/"buildings.pmtiles"
    subprocess.run([args.tippecanoe,"-f","-o",str(tmp),"-l","buildings","-Z13","-z14","-d13",
                    
                    "--no-feature-limit","--no-tile-size-limit","--attribution=© Overture Maps Foundation and contributors",
                    str(source)],check=True)
    tmp.replace(city/"buildings.pmtiles")
    manifest = {"release":RELEASE,"schema":"2.0.0","crs":"EPSG:4326","source":"Overture Maps buildings and building_parts",
                "input_bbox":list(EXTENT),"boundary":args.boundary.name if args.boundary else "buffered study rectangle",
                "counts":dict(count),"sha256":hashlib.file_digest((city/"buildings.pmtiles").open("rb"),"sha256").hexdigest(),
                "raw_sha256":{p.name:hashlib.file_digest(p.open("rb"),"sha256").hexdigest() for p,_,_ in jobs if p.exists()}}
    (city/"buildings.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(manifest)
if __name__=="__main__":
    main()
