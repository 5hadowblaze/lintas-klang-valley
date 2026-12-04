"""Convert official feed geometry and service timing into compact regional skim paths."""
import argparse, csv, io, json, sys
from collections import defaultdict
from statistics import median
from zipfile import ZipFile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.geography import ANCHORS, km, length
from scripts.model_network import simplify

def minute(s):
    h,m,sec=[int(i) for i in s.split(":")]
    return h*60+m+sec/60

def readfeed(path):
    with ZipFile(path) as z:
        def table(t):
            if t+".txt" not in z.namelist():return []
            with z.open(t+".txt") as f:return list(csv.DictReader(io.TextIOWrapper(f,encoding="utf-8-sig")))
        stops={s["stop_id"]:s for s in table("stops")}
        services={s["service_id"]:s for s in table("calendar") if s["wednesday"]=="1"}
        departures=defaultdict(list); lengths=defaultdict(list); times=defaultdict(list);shapes=defaultdict(list)
        for s in table("shapes"):shapes[s["shape_id"]].append((int(s["shape_pt_sequence"]),[float(s["shape_pt_lon"]),float(s["shape_pt_lat"])]))
        for s in table("stop_times"):times[s["trip_id"]].append(s)
        frequencies=defaultdict(list)
        for s in table("frequencies"):frequencies[s["trip_id"]].append(s)
        routes={r["route_id"]:r for r in table("routes")}
        trips={}
        for t in table("trips"):
            if t["service_id"] not in services or t["trip_id"] not in times:continue
            k=(t["route_id"],t.get("direction_id","0"),t.get("shape_id",""));rid=t["trip_id"]
            seq=times[rid]
            if len(seq)<2:continue
            departures[k].append(minute(seq[0]["departure_time"]))
            if k not in trips or len(seq)>len(trips[k][1]):trips[k]=(t,seq)
        lines=[]
        for k,(t,seq) in trips.items():
            rid=t["trip_id"];seq=sorted(seq,key=lambda s:int(s["stop_sequence"]))
            if (r:=routes[k[0]]).get("route_short_name") in ("ETS","Intercity") or k[0] in ("SA","BRT"):continue
            visits=[]
            for s in seq:
                if s["stop_id"] not in stops:continue
                info=stops[s["stop_id"]]
                visits.append({"id":s["stop_id"],"name":info["stop_name"],"coordinates":[float(info["stop_lon"]),float(info["stop_lat"])],
                    "minute":minute(s["arrival_time"]),"access":info.get("isOKU","unknown")})
            if len(visits)<2:continue
            shape=[p for _,p in sorted(shapes.get(k[2],[]))] or [v["coordinates"] for v in visits]
            freqs=frequencies[rid]; dep=sorted(set(departures[k]))
            def head(when):
                for w in freqs:
                    if minute(w["start_time"])<=when<minute(w["end_time"]):return round(float(w["headway_secs"])/60,2)
                nearest=sorted(zip(dep,dep[1:]),key=lambda v:abs((v[0]+v[1])/2-when))[:3]
                return round(median([b-a for a,b in nearest]),2) if nearest else None
            lines.append({"id":k[0],"name":r["route_long_name"],"dir":k[1],"visits":visits,"shape":shape,
                "headways":{p:head(m) for p,m in {"am":480,"pm":1020,"offpeak":780}.items()},
                "dates":[services[t["service_id"]]["start_date"],services[t["service_id"]]["end_date"]],
                "hasShape":bool(shapes.get(k[2]))})
        return lines

def segment(line,i,j):
    shape=line["shape"]; a=line["visits"][i];b=line["visits"][j]
    aidx=min(range(len(shape)),key=lambda k:km(shape[k],a["coordinates"]))
    bidx=min(range(len(shape)),key=lambda k:km(shape[k],b["coordinates"]))
    pts=shape[aidx:bidx+1] if bidx>=aidx else list(reversed(shape[bidx:aidx+1]))
    pts=simplify([a["coordinates"],*pts,b["coordinates"]],.008)
    return {"routeId":line["id"],"name":line["name"],"from":a["name"],"to":b["name"],"fromId":a["id"],"toId":b["id"],
        "coordinates":pts,"km":round(length(pts),3),"minutes":max(.5,round(b["minute"]-a["minute"],2)),
        "headways":line["headways"],"dates":line["dates"],"endpointAccessibility":[a["access"],b["access"]],
        "geometrySource":"GTFS shape" if line["hasShape"] else "GTFS stop-to-stop chords"}
def main(args):
    rail=readfeed(args.rail)+readfeed(args.ktmb)
    result={}
    for o,(_,x,y) in ANCHORS.items():
        for d,(_,u,v) in ANCHORS.items():
            if d==o:u,v=x+.026,y+.012
            best=None
            for line in rail:
                stops=line["visits"]; candidates=[]
                for i,s in enumerate(stops):
                    penalty=km([x,y],s["coordinates"])*3.4
                    candidates.append((penalty,i))
                for _,i in sorted(candidates)[:3]:
                    for j in range(i+1,len(stops)):
                        oa=km([x,y],stops[i]["coordinates"]);da=km([u,v],stops[j]["coordinates"])
                        if da>5.5 or oa>18:continue
                        travel=stops[j]["minute"]-stops[i]["minute"]
                        if not 0<travel<135:continue
                        score=travel+oa*3.4+da*(9 if da<1.5 else 5)+7+(line["headways"]["am"] or 15)/2
                        if best is None or score<best[0]:best=(score,line,i,j)
            if best is not None:
                line,i,j=best[1:]; row=segment(line,i,j)
                row["destinationPoint"]=[u,v]
                row["originAccessKm"]=round(km([x,y],row["coordinates"][0])*1.18,3)
                row["destinationAccessKm"]=round(km([u,v],row["coordinates"][-1])*1.18,3)
                result[f"{o}--{d}"]=row
    if args.feeder:
        feeder=readfeed(args.feeder)+(readfeed(args.bus) if args.bus else [])
        # Select the nearest feasible upstream boarding stop on a line serving the rail entry.
        # Keep rail ↔ bus walking transfers explicit if stop points are separated.
        for od,row in result.items():
            o=od.split("--")[0];_,x,y=ANCHORS[o];railstop=row["coordinates"][0];best=None
            for line in feeder:
                stops=line["visits"]
                ends=[(km(s["coordinates"],railstop),j) for j,s in enumerate(stops)]
                for dist,j in sorted(ends)[:1]:
                    if dist>.35 or j==0:continue
                    for i in range(j):
                        walk=km([x,y],stops[i]["coordinates"])
                        diff=stops[j]["minute"]-stops[i]["minute"]
                        if walk>4.5 or not .5<diff<60:continue
                        score=walk*15+diff+dist*15
                        if best is None or score<best[0]:best=(score,line,i,j)
            if best:row["feeder"]=segment(*best[1:])
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,separators=(",",":")))
    print(f"{len(result)} of 110 interzonal pairs with a direct rail service and feasible endpoint distances; {sum('feeder' in r for r in result.values())} with a matched GTFS feeder")
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("rail","ktmb","feeder","bus"):parser.add_argument("--"+name,type=Path,required=name in ("rail","ktmb"))
    parser.add_argument("--output",type=Path,default=Path("model/derived/transit.json"));main(parser.parse_args())
