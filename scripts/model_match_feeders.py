"""Match GTFS feeder geometry to connected directional local OSM streets."""
import argparse,heapq,json,math,sys
from collections import defaultdict
from pathlib import Path
import osmium
from scipy.spatial import cKDTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.geography import km,length

def graph(pbf,traces):
    nodes={};edges=defaultdict(dict);boxes=[]
    for coords in traces:
        x,y=zip(*coords);boxes.append((min(x)-.006,min(y)-.006,max(x)+.006,max(y)+.006))
    for w in osmium.FileProcessor(str(pbf)).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter("highway")):
        t=w.tags;h=t.get("highway")
        if h not in ("motorway","trunk","primary","secondary","tertiary","residential","unclassified","service","living_street","motorway_link","trunk_link","primary_link","secondary_link","tertiary_link","busway","bus_guideway"):continue
        if t.get("bus") in ("no","private") or (t.get("access") in ("no","private") and t.get("bus") not in ("yes","designated")):continue
        if t.get("service") in ("parking_aisle","driveway"):continue
        x=w.nodes[0].lon;y=w.nodes[0].lat
        if not any(a<=x<=c and b<=y<=d for a,b,c,d in boxes):continue
        direction=t.get("oneway:bus") or t.get("oneway") or ("yes" if t.get("junction")=="roundabout" or h=="motorway" else "no")
        prev=None
        for n in w.nodes:
            pos=[n.lon,n.lat];nodes[n.ref]=pos
            if prev is not None:
                v=n.ref;c=km(nodes[prev],pos)
                if direction!="-1":edges[prev][v]=c
                if direction not in ("1","yes","true"):edges[v][prev]=c
            prev=n.ref
    codes=sorted(nodes);return nodes,edges,codes,cKDTree([nodes[k] for k in codes])

def match(coords,graph):
    nodes,edges,codes,tree=graph;pts=[coords[0]]
    for q in coords[1:-1]:
        if km(q,pts[-1])>.045:pts.append(q)
    if pts[-1]!=coords[-1]:pts.append(coords[-1])
    def candidates(point):
        _,indices=tree.query(point,k=7)
        return {codes[i]:km(nodes[codes[i]],point) for i in indices if km(nodes[codes[i]],point)<.10}
    states={n:(err*4,[]) for n,err in candidates(pts[0]).items()}
    for a,b in zip(pts,pts[1:]):
        expected=km(a,b);targets=candidates(b);new={}
        for start,(score,path) in states.items():
            best={start:0.};previous={};heap=[(0.,start)];remaining=set(targets)
            while heap and remaining:
                t,v=heapq.heappop(heap)
                if t!=best[v]:continue
                if t>expected*3.5+.25:break
                remaining.discard(v)
                for n,dist in edges.get(v,{}).items():
                    if t+dist<best.get(n,math.inf):best[n]=t+dist;previous[n]=v;heapq.heappush(heap,(t+dist,n))
            for end in targets.keys()-remaining:
                if start==end and expected>.09:continue
                loss=score+abs(best[end]-expected)+4*targets[end]
                if end in new and new[end][0]<=loss:continue
                v=end;part=[end]
                while v!=start:v=previous[v];part.append(v)
                new[end]=(loss,path+part[::-1][bool(path):])
        if not new:return None
        states=new
    if not states:return None
    track=[nodes[v] for v in min(states.values(),key=lambda x:x[0])[1]]
    if len(track)<2 or length(track)>length(coords)*1.9:return None
    return track

def main(args):
    rows=json.loads(args.transit.read_text());traces={}
    for od,v in rows.items():
        if "feeder" in v:traces[json.dumps(v["feeder"]["coordinates"])]=v["feeder"]["coordinates"]
    network=graph(args.pbf,traces.values());matches={k:match(c,network) for k,c in traces.items()};out={}
    for od,v in rows.items():
        if "feeder" not in v:continue
        f=v["feeder"];pts=matches[json.dumps(f["coordinates"])]
        if pts:
            out[od]={"coordinates":pts,"km":round(length(pts),4),"geometrySource":"GTFS feeder matched to directed OSM streets",
                "boardingStopOffsetMetres":round(km(pts[0],f["coordinates"][0])*1000,2),"alightingStopOffsetMetres":round(km(pts[-1],f["coordinates"][-1])*1000,2)}
    args.output.write_text(json.dumps(out,separators=(",",":")));print("Matched",len(out),"of",sum("feeder" in v for v in rows.values()),"OD feeder connections;",len(traces),"unique alignments")
    if "petaling-jaya--kuala-lumpur" not in out:raise ValueError("Featured trip has no matched feeder")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("pbf",type=Path);p.add_argument("--transit",type=Path,default=Path("model/derived/transit.json"));p.add_argument("--output",type=Path,default=Path("model/derived/feeder-matches.json"));main(p.parse_args())
