"""Clip a six-kilometre buffer with reference-complete ways; retain actual OSM node identities."""
import json
import subprocess
from collections import Counter
from pathlib import Path
import geopandas as gpd
import osmium
from shapely.geometry import LineString, mapping
from ingest_geo import write, collection, feature


def build(src, out):
    boundary = gpd.read_file(out / "boundary.geojson")
    limit = boundary.to_crs(32647).buffer(6000).simplify(35).to_crs(4326).iloc[0]
    polygon = src / "clip-boundary.geojson"
    write(polygon, feature(limit, {"bufferMetres":6000}))
    clipped = src / "klang-valley-complete.osm.pbf"
    # The raw snapshot uses a content-addressed path, so specify its format.
    osmium_input = src / "geofabrik-250101.osm.pbf"
    if not osmium_input.exists():
        osmium_input.symlink_to((src / "pbf").resolve())
    subprocess.run(["osmium", "extract", "-s", "complete_ways", "-p", str(polygon), str(osmium_input),
                    "-O", "-o", str(clipped)], check=True)
    network = out / "network-20250101.osm.pbf"
    subprocess.run(["osmium", "tags-filter", str(clipped), "w/highway", "w/railway", "r/type=restriction",
                    "n/highway", "n/railway", "n/public_transport", "n/entrance", "n/amenity=bicycle_parking",
                    "-O", "-o", str(network)], check=True)
    subprocess.run(["osmium","check-refs",str(network)],check=True)
    stream = (osmium.FileProcessor(str(network)).with_locations()
              .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter("highway")))
    major = {"motorway","trunk","primary","secondary"}
    selected = major.union(c+"_link" for c in major)
    keys = ("name","highway","access","vehicle","motor_vehicle","motorcar","motorcycle","bicycle","foot",
            "wheelchair","maxspeed","lanes","toll","bridge","tunnel","layer","junction")
    ways, counts, misses = [],Counter(),Counter()
    for way in stream:
        cls = way.tags["highway"]
        counts[cls] += 1
        if cls not in selected:
            continue
        if any(not node.location.valid() for node in way.nodes):
            raise ValueError(f"Missing location in OSM way {way.id}")
        coords = [[round(n.lon,7),round(n.lat,7)] for n in way.nodes]
        if len(coords) < 2:
            continue
        tags = {key:way.tags[key] for key in keys if key in way.tags}
        tags.update(id=f"osm-{way.id}",osmId=way.id,nodeIds=[n.ref for n in way.nodes],
                    name=way.tags.get("name") or way.tags.get("ref") or cls.title(),
                    oneway=way.tags.get("oneway") or ("yes" if cls=="motorway" or way.tags.get("junction")=="roundabout" else "no"))
        for k in ("maxspeed","lanes","motorcycle","wheelchair"):
            if k not in tags: misses[k]+=1
        ways.append({"type":"Feature","geometry":{"type":"LineString","coordinates":coords},"properties":tags})
    write(out/"roads.geojson",collection(ways))
    write(out/"network-audit.json",dict(snapshotTime="2025-01-01T21:21:00Z",crs="EPSG:4326",
          license="ODbL 1.0 © OpenStreetMap contributors",bufferMetres=6000,
          wayCounts=dict(counts),arterialWays=len(ways),missingArterialTags=dict(misses),
          precision="Original 7-decimal OSM node coordinates; nodeIds disambiguate grade separation",
          source="Geofabrik Malaysia, Singapore and Brunei 250101. Complete ways may extend beyond buffer.",
          files={"routingNetwork":network.name,"principalRoads":"roads.geojson"}))
    print("Arterials",len(ways),"all highway ways",sum(counts.values()),flush=True)


if __name__=="__main__":
    import sys
    build(Path(sys.argv[1]),Path(sys.argv[2]))
