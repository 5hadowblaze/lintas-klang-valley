"""Derive ERL track paths from OSM standard-gauge ways and operator timetable intervals."""
import argparse,heapq,json,sys
from collections import defaultdict
from pathlib import Path
import osmium
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.geography import ANCHORS,km,length
from scripts.model_network import simplify
REFERENCE="https://www.kliaekspres.com/media/phbpr1wb/klia-transit-dec-2025.pdf"
def main(args):
    graph=defaultdict(dict);positions={}
    for w in osmium.FileProcessor(str(args.pbf)).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter("railway")):
        if w.tags.get("railway")!="rail" or w.tags.get("gauge") not in (None,"1435"):continue
        if w.tags.get("service") in ("siding","yard","spur"):continue
        prev=None
        for n in w.nodes:
            positions[n.ref]=[n.lon,n.lat]
            if prev is not None:
                weight=km(positions[prev],positions[n.ref]);graph[prev][n.ref]=weight;graph[n.ref][prev]=weight
            prev=n.ref
    stations={"kuala-lumpur":("KL Sentral",[101.68591,3.13322],0),"putrajaya":("Putrajaya & Cyberjaya",[101.670935,2.93218],19),
              "sepang":("Salak Tinggi",[101.713038,2.825899],28),"KLIA-T1":("KLIA Terminal 1",[101.70464,2.754733],35)}
    targets={z:min(positions,key=lambda n:km(positions[n],r[1])) for z,r in stations.items()};rows={}
    for o,start in targets.items():
        best={start:0.};prev={};q=[(0.,start)]
        while q:
            t,u=heapq.heappop(q)
            if t!=best[u]:continue
            for v,c in graph[u].items():
                if t+c<best.get(v,float("inf")):
                    best[v]=t+c;prev[v]=u;heapq.heappush(q,(t+c,v))
        for d,end in targets.items():
            if o==d or end not in prev:continue
            path=[end];v=end
            while v!=start:v=prev[v];path.append(v)
            points=simplify([positions[v] for v in path[::-1]],.003)
            rows[o+"--"+d]={"routeId":"ERL-TRANSIT","name":"KLIA Transit","from":stations[o][0],"to":stations[d][0],"fromId":"ERL-"+o,"toId":"ERL-"+d,"coordinates":points,
                "km":round(length(points),3),"minutes":abs(stations[o][2]-stations[d][2]),"headways":{"am":20,"pm":20,"offpeak":30},
                "dates":["20251208","operator timetable proxy"],"geometrySource":"OpenStreetMap railway path; track direction unsurveyed",
                "originAccessKm":round(km(ANCHORS[o][1:],points[0])*1.18,4) if o in ANCHORS else .15,
                "destinationAccessKm":round(km(ANCHORS[d][1:],points[-1])*1.18,4) if d in ANCHORS else .15,
                "source":REFERENCE}
    args.output.write_text(json.dumps(rows,separators=(",",":")));print({k:v["km"] for k,v in rows.items()})
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("pbf",type=Path);p.add_argument("--output",type=Path,default=Path("model/derived/airport.json"));main(p.parse_args())
