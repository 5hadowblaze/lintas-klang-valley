"""Count mapped infrastructure and active GTFS stops in each authority and period."""
import json
from pathlib import Path
from collections import Counter, defaultdict
import osmium
from shapely import STRtree, points
from shapely.geometry import shape
from ingest_geo import write

# Half-open clock ranges. The off-peak period covers all remaining hours;
# service times beyond 24:00 belong to the previous service day.
PERIODS={"am":[(7,10)],"pm":[(16,19)],"offpeak":[(0,7),(10,16),(19,24),(24,31)]}
MODES=["walk","wheelchair","cycle","micromobility","car-driver","car-passenger","motorcycle","pillion",
       "taxi","bus","rail","freight","school-shuttle","employer-shuttle","airport-shuttle","demand-responsive"]


def build(out):
    authorities=json.loads((out/"authorities.geojson").read_text())["features"]
    ids=[f["properties"]["id"] for f in authorities]
    areas=[shape(f["geometry"]) for f in authorities];tree=STRtree(areas)
    inventory=defaultdict(Counter)
    def classify(entries):
        if not entries:return
        rows,zones=tree.query(points([e[0] for e in entries]),predicate="covered_by")
        for idx,zone in zip(rows,zones): inventory[ids[zone]].update(entries[idx][1])
        entries.clear()
    pending=[]
    stream=osmium.FileProcessor(str(out/"network-20250101.osm.pbf")).with_locations()
    for item in stream:
        if not item.is_node() and not item.is_way():continue
        tag=item.tags;cls=tag.get("highway");kinds=[]
        if item.is_node():
            if cls=="crossing":kinds.append("crossings")
            if cls=="elevator":kinds.append("lifts")
            if tag.get("amenity")=="bicycle_parking":kinds.append("cycleParking")
            if tag.get("railway")=="subway_entrance" or tag.get("entrance"):kinds.append("entrances")
            if not kinds:continue
            pt=[item.lon,item.lat]
        else:
            if not cls or len(item.nodes)<2:continue
            kinds.append("highwayWays")
            if cls in {"footway","pedestrian","path","steps"} or tag.get("sidewalk") in {"both","right","left","yes"}:kinds.append("walkLinks")
            if cls=="steps":kinds.append("steps")
            if tag.get("wheelchair") in {"yes","no","limited","designated"}:kinds.append("wheelchairTagged")
            if cls=="cycleway" or tag.get("cycleway") not in {None,"no"} or tag.get("bicycle") in {"yes","designated"}:kinds.append("cycleLinks")
            if cls in {"motorway","trunk","primary","secondary","tertiary","residential","service"}:kinds.append("motorLinks")
            n=item.nodes[len(item.nodes)//2];pt=[n.lon,n.lat]
        pending.append((pt,kinds))
        if len(pending)>=4000:classify(pending)
    classify(pending)
    stations=json.loads((out/"stations.geojson").read_text())["features"]
    departures=json.loads((out/"departures.json").read_text())
    near=defaultdict(lambda:defaultdict(Counter))
    for stop in stations:
        prop=stop["properties"];sid=prop["id"]; p=points([stop["geometry"]["coordinates"]])
        ix=tree.query(p,predicate="covered_by")[1]
        if not ix.size:continue
        zone=ids[ix[0]];mode=prop["mode"]
        for key,ranges in PERIODS.items():
            windows=[(h0*3600,h1*3600) for h0,h1 in ranges]
            services=departures.get(sid,{}).values()
            active=any(any(a<=t<b for a,b in windows for t in route["starts"]) or
                 any(f["start"]<b and f["end"]>a for f in route["frequencies"] for a,b in windows)
                 for route in services)
            if active:near[zone][key][mode]+=1
    rows=[]
    for zone in ids:
        for period in PERIODS:
            for mode in MODES:
                count=inventory[zone]; s=near[zone][period]
                relevant="walkLinks" if mode in {"walk","wheelchair"} else "cycleLinks" if mode in {"cycle","micromobility"} else "motorLinks"
                transit=mode in {"bus","rail"};special=mode.endswith("shuttle") or mode=="demand-responsive"
                if transit:availability="scheduled weekday proxy" if s[mode] else "no matched stop in loaded feeds"
                elif special:availability="operator coverage unknown"
                elif mode=="micromobility":availability="only explicitly permitted links; eligibility unverified"
                elif mode=="wheelchair":availability="step-free continuity unverified"
                elif mode=="taxi":availability="licensed or operational fleet and waits not observed"
                else:availability="scenario feasible where access tags permit"
                rows.append(dict(zone=zone,period=period,mode=mode,availability=availability,
                     infrastructureStatus="mapped sample" if count[relevant] else "no matching mapped way",
                     mappedWays=count[relevant],scheduledStops=s[mode] if transit else None,
                     source="Geofabrik OSM 2025-01-01; "+("operator GTFS 2026-12-09 weekday proxy" if transit else "network and behavioural assumptions"),
                     travelObservation="regional gate pairs" if mode=="rail" else "system total and sampled GPS" if mode=="bus" else "road ADT; class and direction unknown" if mode in {"car-driver","motorcycle","freight"} else "unknown",
                     uncertainty="high",verifiedServiceAbsence=False))
    write(out/"mode-coverage.json",dict(periods=PERIODS,method="Each way counted at its middle OSM node; points assigned by polygon. No tagged link or departure is evidence of absence only within the supplied source.",rows=rows))
    write(out/"infrastructure.json",dict(inventory))
    print("coverage rows",len(rows),"regions",len(inventory))

if __name__=="__main__":
    import sys
    build(Path(sys.argv[1]))
