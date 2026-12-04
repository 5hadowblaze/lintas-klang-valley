"""Route active travel over the buffered OSM graph, with separate step-free candidates."""
import argparse,json,sys
from array import array
from pathlib import Path
import numpy as np
import osmium
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components,dijkstra
from scipy.spatial import cKDTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.geography import ANCHORS,km,length,cut
from scripts.model_network import simplify

def graph(pbf,profile):
    stream=(osmium.FileProcessor(str(pbf)).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
            .with_filter(osmium.filter.KeyFilter("highway")))
    node_map={};xy=[];fr=array("i");to=array("i");ds=array("f")
    for w in stream:
        t=w.tags;h=t.get("highway"); cls="bicycle" if profile=="cycle" else "foot"
        if profile=="motor":
            if h not in ("motorway","motorway_link","trunk","trunk_link","primary","primary_link","secondary","secondary_link","tertiary","tertiary_link","residential","unclassified","living_street","service"):continue
            cls="motor_vehicle"
        elif h in ("motorway","motorway_link","trunk","trunk_link","construction","proposed","raceway","bus_guideway","escape"):continue
        if t.get("access") in ("private","no") or t.get(cls) in ("private","no"):continue
        if profile!="walk" and h=="steps":continue
        if profile=="wheelchair" and (t.get("wheelchair")=="no" or t.get("surface") in ("sand","mud") or t.get("smoothness") in ("impassable","very_horrible")):continue
        if profile=="cycle" and h in ("footway","pedestrian","corridor") and t.get("bicycle") not in ("yes","designated","permissive"):continue
        if profile!="cycle" and h=="cycleway" and t.get("foot") not in ("yes","designated","permissive"):continue
        # Unspecified access on ordinary public streets remains an uncertainty in reporting.
        direction=(t.get("oneway:bicycle") or t.get("oneway")) if profile=="cycle" else (t.get("oneway") or ("yes" if t.get("junction")=="roundabout" else "no") if profile=="motor" else "no")
        old=None;oldpt=None
        for n in w.nodes:
            idx=node_map.get(n.ref)
            if idx is None:
                idx=len(xy);node_map[n.ref]=idx;xy.append((n.lon,n.lat))
            pt=xy[idx]
            if old is not None and old!=idx:
                dist=km(oldpt,pt)*1000
                if direction!="-1":fr.append(old);to.append(idx);ds.append(dist)
                if direction not in ("yes","1","true"):fr.append(idx);to.append(old);ds.append(dist)
            old=idx;oldpt=pt
    mat=csr_matrix((ds,(fr,to)),shape=(len(xy),len(xy))); co=np.asarray(xy)
    _,labels=connected_components(mat,directed=True,connection="weak")
    chosen=np.flatnonzero(labels==np.bincount(labels).argmax());tree=cKDTree(co[chosen])
    return mat,co,chosen,tree

def main(args):
    rail=json.loads(args.transit.read_text());out={}
    for key,row in json.loads(args.feeders.read_text()).items():
        if key in rail and "feeder" in rail[key]:
            rail[key]["feeder"].update(row)
    market=[101.6954105,3.1451617]  # Central Market entrance, OSM node 11598035775, connected concrete path 1042503396.
    airports=json.loads(args.airport.read_text())
    for k,row in airports.items():
        if "KLIA-T1" not in k and (k not in rail or row["minutes"]<rail[k]["minutes"]):rail[k]=row
    for profile in ("motor","cycle","walk","wheelchair"):
        mat,coords,nodes,tree=graph(args.pbf,profile); print(profile,len(nodes),"connected nodes",flush=True)
        def nearest(p):return nodes[tree.query(p)[1]]
        queries={}
        if profile!="motor":
            for a,(_,x,y) in ANCHORS.items():
                for b,(_,u,v) in ANCHORS.items():
                    if a==b:u,v=x+.012,y+.008
                    if km([x,y],[u,v])> (35 if profile=="cycle" else 8):continue
                    queries[(a+"--"+b,"trip")]=([x,y],[u,v])
        for k,row in rail.items():
            origin,destination=k.split("--")
            if origin not in ANCHORS or destination not in ANCHORS:continue
            z1=list(ANCHORS[origin][1:]) if origin!="kuala-lumpur" else market
            target=(market if destination=="kuala-lumpur" else (list(ANCHORS[destination][1:]) if origin!=destination else row.get("destinationPoint",list(ANCHORS[destination][1:]))))
            board,dst=row["coordinates"][0],row["coordinates"][-1]
            item=out.setdefault(k,{})
            item["walkService"]=[board,dst]
            long_egress=km(dst,target)>=1.4
            if profile=="motor":
                if not row.get("feeder"):
                    queries[k,"zoneFeeder"]=(cut([z1,board],0,.2)[-1],board)
                if long_egress:queries[k,"zoneEgress"]=(dst,cut([dst,target],0,.84)[-1])
                queries[k,"parkAccess"]=(z1,board)
            elif profile=="cycle":
                queries[k,"bikeAccess"]=(z1,board)
            else:
                bus=(row.get("feeder") or {}).get("coordinates") or item.get("zoneFeeder")
                if bus:
                    home=[bus[0][0]-.0018,bus[0][1]+.0014] if row.get("feeder") else z1
                    queries[k,"access"]=(home,bus[0])
                    queries[k,"transfer"]=(bus[-1],board)
                for access,transfer in (("parkAccess","parkTransfer"),("bikeAccess","bikeTransfer")):
                    if item.get(access):queries[k,transfer]=(item[access][-1],board)
                if long_egress:
                    if item.get("zoneEgress"):
                        queries[k,"stationExit"]=(dst,item["zoneEgress"][0])
                        queries[k,"egress"]=(item["zoneEgress"][-1],target)
                else:queries[k,"egress"]=(dst,target)
        by={}
        for key,(a,b) in queries.items():by.setdefault(nearest(a),[]).append((key,nearest(b),a,b))
        for start,ends in by.items():
            costs,prev=dijkstra(mat,indices=start,return_predecessors=True,limit=50000)
            for (key,what),end,a,b in ends:
                if not np.isfinite(costs[end]):continue
                at=end;ids=[at]
                while at!=start:
                    at=int(prev[at]);ids.append(at)
                pts=[p.tolist() for p in coords[ids[::-1]]]
                if what=="trip" and len(pts)<2:continue
                # GTFS boarding coordinates may be off the mapped pedestrian graph.
                # Retain that measured displacement as an explicitly labelled station connector.
                offsets={"startMetres":round(1000*km(a,pts[0]),2),"endMetres":round(1000*km(b,pts[-1]),2)}
                if what=="access":pts=[*pts,b]
                if what=="egress":pts=[a,*pts]  # Always end on the connected network.
                if what in ("transfer","stationExit","parkTransfer","bikeTransfer"):pts=[a,*pts,b]
                if what=="trip":pts=simplify(pts,.002)
                if len(pts)<2:
                    if what in ("zoneFeeder","zoneEgress","parkAccess","bikeAccess") and pts:pts.append(pts[0])
                    else:continue
                item=out.setdefault(key,{})
                if what=="trip":
                    label={"walk":"coordinates","wheelchair":"wheelchairCoordinates","cycle":"cycleCoordinates"}[profile]
                    item[label]=pts;item[profile+"Km"]=round(length(pts),4);item["km"]=item.get("walkKm",item.get("cycleKm"))
                    item["source"]="OSM direction/access-filtered regional network, 2025-01-01"
                    item["accessibility"]="Mapped steps and explicit prohibitions excluded from mobility-aid candidate; missing kerb/lift attributes unverified."
                elif what in ("zoneFeeder","zoneEgress","parkAccess","bikeAccess"):
                    item[what]=pts
                else:
                    item.setdefault(what,{})[profile]=pts
                    item.setdefault(what+"Offsets",{})[profile]=offsets
                    if what=="egress" and key.endswith("--kuala-lumpur"):
                        if km(pts[-1],market)>.001:raise ValueError("Central Market entrance is not on the walking graph")
                        item["egressDestination"]="Central Market, Kuala Lumpur"
                        item["egressOsmNode"]=11598035775
    args.output.write_text(json.dumps(out,separators=(",",":")))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("pbf",type=Path);p.add_argument("--airport",type=Path,default=Path("model/derived/airport.json"));p.add_argument("--feeders",type=Path,default=Path("model/derived/feeder-matches.json"));p.add_argument("--transit",type=Path,default=Path("model/derived/transit.json"));p.add_argument("--output",type=Path,default=Path("model/derived/active.json"));main(p.parse_args())
