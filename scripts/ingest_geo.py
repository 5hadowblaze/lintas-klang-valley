"""Build non-overlapping region and authority geographies and reconcile population."""
import json
from pathlib import Path
from datetime import date
from collections import defaultdict

import geopandas as gpd
import osmium
import pyarrow.parquet as pq
from exactextract import exact_extract
from shapely import get_parts, union_all
from shapely.geometry import mapping, shape

# Maintained IDs from the Geofabrik 2025-01-01 release. Sepang council uses the
# district geometry, a documented proxy. Kuala Langat is the wider district.
ZONES = [
    ("Kuala Lumpur", 2939672, 101.6953, 3.1478),
    ("Putrajaya", 4443881, 101.696, 2.9264),
    ("Klang", 10715532, 101.4452, 3.0439),
    ("Shah Alam", 8347577, 101.5181, 3.0732),
    ("Petaling Jaya", 8347386, 101.644, 3.1059),
    ("Subang Jaya", 10743361, 101.5852, 3.0472),
    ("Selayang", 10715467, 101.644, 3.2385),
    ("Ampang Jaya", 10743276, 101.763, 3.1501),
    ("Kajang", 10743339, 101.7904, 2.9928),
    ("Sepang", 10743315, 101.699, 2.816),
    ("Kuala Langat", 10743362, 101.5015, 2.8135),
]
DISTRICTS = {
    "Kuala Lumpur": 2939672, "Putrajaya": 4443881, "Petaling": 12391134,
    "Klang": 12391135, "Gombak": 12438352, "Hulu Langat": 12438351,
    "Sepang": 10743315, "Kuala Langat": 10743362,
}
NAMES = {"Ulu Langat": "Hulu Langat", "W.P. Kuala Lumpur": "Kuala Lumpur",
         "W.P. Putrajaya": "Putrajaya"}
DATE = date(2025, 10, 15)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


def feature(geometry, props):
    return {"type": "Feature", "properties": props, "geometry": mapping(geometry)}


def collection(rows):
    return {"type": "FeatureCollection", "features": rows}


def boundaries(src):
    ids = set(DISTRICTS.values()).union(item[1] for item in ZONES)
    pbf = osmium.io.File(str(src / "pbf"), "pbf")
    stream = (osmium.FileProcessor(pbf).with_areas(osmium.filter.KeyFilter("admin_level"))
              .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA)))
    factory = osmium.geom.GeoJSONFactory()
    out = {area.orig_id(): shape(json.loads(factory.create_multipolygon(area)))
           for area in stream if not area.from_way() and area.orig_id() in ids}
    assert ids == out.keys(), "Incomplete boundary relations"
    return out


def normalized_rows(src, year):
    table = pq.read_table(src, filters=[("date", "=", date(year, 1, 1))]).to_pylist()
    return [dict(r, district=NAMES.get(r["district"], r["district"])) for r in table]


def build(src, out):
    bounds = boundaries(src)
    records = normalized_rows(src / "pop", 2025)
    pop = {r["district"]: round(r["population"] * 1000) for r in records
           if r["sex"] == "both" and r["ethnicity"] == r["age"] == "overall"
           and (r["state"] == "Selangor" or r["state"].startswith("W.P."))}
    state_pop = sum(round(r["population"] * 1000) for r in records if r["state"] == "Selangor"
                    and r["sex"] == "both" and r["ethnicity"] == r["age"] == "overall")
    income = {r["district"]: r["income_median"] for r in normalized_rows(src / "hies", 2022)
              if r["state"] == "Selangor" or r["state"].startswith("W.P.")}
    zones = {name: bounds[oid] for name, oid, *_ in ZONES}
    district_geos = {name: bounds[oid] for name, oid in DISTRICTS.items()}
    full = union_all(list(district_geos.values()) + list(zones.values()))
    intersections = [{"authority": a, "district": d, "geometry": zones[a].intersection(g)}
                     for a in zones for d, g in district_geos.items()
                     if zones[a].intersection(g).area > 1e-10]
    for part in intersections:
        part["geometry"] = union_all([p for p in get_parts(part["geometry"]) if p.geom_type in {"Polygon","MultiPolygon"}])
    cells = gpd.GeoDataFrame(intersections, crs=4326)
    cells["rawResidents"] = exact_extract(str(src / "worldpop"), cells, ["sum"], output="pandas")["sum"]
    cells["areaKm2"] = cells.to_crs(32647).area / 1e6
    cells["residents"] = 0
    for district, idx in cells.groupby("district").groups.items():
        weights = cells.loc[idx, "rawResidents"]
        expected = weights / weights.sum() * pop[district]
        allocation = expected.astype(int)
        remainder = pop[district] - allocation.sum()
        allocation.loc[(expected - allocation).nlargest(remainder).index] += 1
        cells.loc[idx, "residents"] = allocation
    assert cells.residents.sum() == sum(pop[d] for d in district_geos)
    assert abs(full.area - sum(z.area for z in zones.values())) < 1e-7
    cells.to_parquet(out / "zone-crosswalk.parquet", index=False)
    crosswalk = cells.drop(columns="geometry").to_dict("records")
    write(out / "crosswalk.json", crosswalk)
    results, polygons = [], []
    for name, oid, lon, lat in ZONES:
        parts = cells[cells.authority == name]
        residents = int(parts.residents.sum())
        state = name if name in {"Kuala Lumpur", "Putrajaya"} else "Selangor"
        # The KL census control includes Putrajaya. Split only once; both zones
        # retain that proxy flag. Use all nine Selangor districts in denominator.
        is_ft = state != "Selangor"
        jobs = round((1639468 * residents / (pop["Putrajaya"] + pop["Kuala Lumpur"]))
                     if is_ft else (2679675 * residents / state_pop))
        authority = name if name != "Kuala Langat" else "Kuala Langat"
        district = parts.sort_values("residents", ascending=False).iloc[0].district
        item = dict(id=name.lower().replace(" ", "-"), name=name, authority=authority,
                    district=district, districts=parts.district.tolist(), lon=lon, lat=lat,
                    population=residents, jobs=jobs, core=name != "Kuala Langat",
                    areaKm2=round(float(parts.areaKm2.sum()), 3), rawWorldPop=round(float(parts.rawResidents.sum())),
                    populationSource="WorldPop R2025A v1 fractional pixel counts, reconciled to DOSM 2025 district totals",
                    jobsSource="DOSM Economic Census 2022 persons engaged, allocated by 2025 resident shares of state",
                    jobsUncertainty="high; excludes commuting geography and differs from all employed residents",
                    incomeReferenceYear=2022, householdMedianIncomeMYR=round(sum(r.residents * income[r.district] for _,r in parts.iterrows())/residents),
                    householdCarPct={"Selangor":97.9,"Kuala Lumpur":97.9,"Putrajaya":99.6}[state],
                    householdMotorcyclePct={"Selangor":75.1,"Kuala Lumpur":62.3,"Putrajaya":62.0}[state],
                    boundaryRelation=oid,boundaryDate="2025-01-01",
                    boundaryType="district proxy" if name in {"Sepang","Kuala Langat"} else "federal territory" if is_ft else "local authority")
        results.append(item)
        polygons.append(feature(zones[name], item))
    write(out / "zones.json", results)
    write(out / "authorities.geojson", collection(polygons))
    write(out / "districts.geojson", collection([feature(geom, dict(id=name.lower().replace(" ","-"),name=name,
          population=pop[name], osmRelation=DISTRICTS[name], date="2025-01-01")) for name,geom in district_geos.items()]))
    write(out / "boundary.geojson", collection([feature(full, dict(id="klang-valley",name="Klang Valley",
         date="2025-01-01", definition="Union of 10-authority core and six districts plus two federal territories"))]))
    write(out / "core.geojson", collection([feature(union_all([zones[i["name"]] for i in results if i["core"]]),
          dict(id="greater-kl",name="Greater KL ten-authority core",date="2025-01-01"))]))
    # Compare alternate published boundaries without substituting them for the
    # source topology used by the area crosswalk.
    comparison = []
    for f in json.loads((src/"district").read_text())["features"]:
        props=f["properties"]; d=NAMES.get(props["district"],props["district"])
        if d in district_geos and ("Selangor" == props["state"] or props["state"].startswith("W.P.")):
            comparator=shape(f["geometry"])
            comparison.append(dict(district=d, overlapJaccard=round(comparator.intersection(district_geos[d]).area/
                                                                    comparator.union(district_geos[d]).area,4)))
    write(out / "boundary-comparison.json",comparison)
    print("zones",len(results),"residents",sum(z["population"] for z in results),"jobs proxy",sum(z["jobs"] for z in results))


if __name__ == "__main__":
    import sys
    build(Path(sys.argv[1]), Path(sys.argv[2]))
