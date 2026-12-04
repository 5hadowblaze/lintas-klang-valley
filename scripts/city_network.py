"""Prepare tagged pedestrian, cycle and rail infrastructure from the dated regional PBF."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile
import osmium

def feature(properties,geom):
    return {"type":"Feature","properties":properties,"geometry":geom}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf",type=Path,default=Path("public/data/network-20250101.osm.pbf"))
    parser.add_argument("--tippecanoe",default="tippecanoe")
    args=parser.parse_args()
    city=Path("public/city");city.mkdir(parents=True,exist_ok=True)
    stats=Counter();rail=[]
    with tempfile.TemporaryDirectory() as tmp:
        lines=Path(tmp)/"links.ndjson"
        with lines.open("w") as out:
            stream=osmium.FileProcessor(str(args.pbf)).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
            for w in stream:
                tags=w.tags
                h=tags.get("highway")
                track=tags.get("railway") in {"rail","light_rail","subway","monorail","tram"}
                bridge=tags.get("bridge","no")!="no"
                tunnel=tags.get("tunnel","no")!="no"
                access=tags.get("access","")
                foot=tags.get("foot","")
                bike=tags.get("bicycle","")
                cycle_tags=any(k in tags for k in ("cycleway","cycleway:both","cycleway:left","cycleway:right"))
                sidewalk=tags.get("sidewalk")
                walk=h in {"path","footway","pedestrian","steps","living_street"} or sidewalk in {"yes","left","right","both"} or foot in {"designated","official"}
                cycle=h=="cycleway" or bike in {"yes","designated","official"} or cycle_tags
                walk=walk and foot not in ("no","private") and access not in ("no","private")
                cycle=cycle and bike not in ("no","private") and access not in ("no","private")
                if not(track or walk or cycle):continue
                coords=[[round(n.lon,6),round(n.lat,6)] for n in w.nodes if n.location.valid()]
                if len(coords)<2:continue
                geom={"type":"LineString","coordinates":coords}
                if track:
                    structure="tunnel" if tunnel or tags.get("location")=="underground" else "viaduct" if bridge or tags.get("location")=="elevated" else "unclassified"
                    stats["rail_"+structure]+=1
                    if structure!="unclassified":
                        rail.append(feature(dict(id=f"osm-{w.id}",structure=structure,railway=tags.get("railway")),geom))
                if walk or cycle:
                    p=dict(id=f"osm-{w.id}",walk=int(walk),cycle=int(cycle),highway=h or "",name=tags.get("name",""),
                           wheelchair=tags.get("wheelchair","unknown"),steps=int(h=="steps"))
                    stats["mapped_walk_links"]+=int(walk);stats["mapped_cycle_links"]+=int(cycle)
                    out.write(json.dumps(feature(p,geom),separators=(',',':'))+'\n')
        subprocess.run([args.tippecanoe,"-f","-o",str(city/"access.pmtiles"),"-l","access","-Z11","-z15",
                        "--drop-densest-as-needed","--no-tile-size-limit",str(lines)],check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    (city/"structures.geojson").write_text(json.dumps({"type":"FeatureCollection","features":rail},separators=(',',':')))
    (city/"infrastructure.json").write_text(json.dumps({"source":"OSM regional buffered network","date":"2025-01-01","counts":dict(stats),
      "coverage":"Links with explicit active-mode or facility tags only; classification does not certify step-free continuity or authorise micromobility.",
      "vertical":"Viaduct +8 m and tunnel −8 m are schematic offsets; vertical survey unavailable."},indent=2)+"\n")
    print(stats)
if __name__=="__main__":main()
