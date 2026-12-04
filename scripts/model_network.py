"""Build a compact directional corridor graph from prepared OpenStreetMap ways."""
import argparse
import heapq
import json
import sys
from collections import defaultdict, Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.geography import ANCHORS, PAIRS, km, length

def simplify(points,tolerance=.012):
    if len(points)<=2:return points
    a,b=points[0],points[-1]
    dx,dy=b[0]-a[0],b[1]-a[1]
    scale=dx*dx+dy*dy
    scores=[]
    for point in points[1:-1]:
        t=min(1,max(0,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/scale)) if scale else 0
        scores.append(km(point,[a[0]+t*dx,a[1]+t*dy]))
    dist=max(scores)
    if dist<=tolerance:return [a,b]
    idx=scores.index(dist)+1
    return simplify(points[:idx+1],tolerance)[:-1]+simplify(points[idx:],tolerance)

def build(features):
    graph=defaultdict(list); labels={}
    for f in features:
        props=f["properties"];oid=str(props["id"]); labels[oid]=props.get("name")
        category=props.get("highway","secondary")
        if category not in {"motorway","trunk","primary","secondary","tertiary","residential","unclassified","service","living_street","motorway_link","trunk_link","primary_link","secondary_link","tertiary_link"}:continue
        if props.get("access") in ("no","private") or props.get("motor_vehicle") in ("no","private"):continue
        direction=str(props.get("oneway","")).lower()
        if direction in ("","none") and category=="motorway":direction="yes"
        speed={"motorway":80,"trunk":65,"primary":52,"secondary":43,"tertiary":35}.get(category,25)
        if f["geometry"]["type"]!="LineString":continue
        coords=[(*p[:2],node_id) for p,node_id in zip(f["geometry"]["coordinates"],props["nodeIds"], strict=True)]
        for a,b in zip(coords,coords[1:]):
            if a==b:continue
            dist=km(a,b); t=dist/speed
            if direction not in ("-1","reverse"):graph[a].append((b,t,dist,oid))
            if direction not in ("yes","true","1"):graph[b].append((a,t,dist,oid))
    if not graph:raise ValueError("No routable road ways in input")
    # Anchor to the dominant weak component. Ignore isolated short fragments at zone centres.
    reverse=defaultdict(set)
    for a,edges in graph.items():
        for b,_,_,_ in edges:reverse[b].add(a)
    remain=set(graph)|set(reverse); largest=set()
    while remain:
        node=remain.pop(); component={node};stack=[node]
        while stack:
            p=stack.pop()
            for n in reverse.get(p,set())|{e[0] for e in graph.get(p,())}:
                if n in remain:remain.remove(n);component.add(n);stack.append(n)
        if len(component)>len(largest):largest=component
    def reachable(seed,backwards=False):
        seen={seed};stack=[seed]
        while stack:
            node=stack.pop()
            neighbours=reverse.get(node,()) if backwards else (v[0] for v in graph.get(node,()))
            for item in neighbours:
                if item not in seen:seen.add(item);stack.append(item)
        return seen
    # A weak component includes dead-end one-way spurs. Every chosen anchor must reach
    # every other anchor in the outbound and inbound directed graphs.
    hubs=sorted(largest,key=lambda p:km(p,ANCHORS["kuala-lumpur"][1:]))
    component=set()
    for candidate in hubs[:100]:
        if candidate in component:continue
        candidate_component=reachable(candidate)&reachable(candidate,True)
        if len(candidate_component)>len(component):component=candidate_component
        if len(component)>.45*len(largest):break
    if len(component)<100:raise ValueError("No regional strongly connected road component")
    usable=sorted(component)
    anchors={key:min(usable,key=lambda p:km(p,[v[1],v[2]])) for key,v in ANCHORS.items()}
    def local_return(begin,end):
        costs={begin:0.};pred={};q=[(0.,begin)]
        while q:
            t,u=heapq.heappop(q)
            if t!=costs[u]:continue
            if u==end:break
            for v,c,_,_ in graph[u]:
                if t+c<costs.get(v,float("inf")):
                    costs[v]=t+c;pred[v]=u;heapq.heappush(q,(t+c,v))
        seq=[end]
        while seq[-1]!=begin:seq.append(pred[seq[-1]])
        return [p[:2] for p in seq[::-1]]
    out={}
    for a,start in anchors.items():
        targets={d:anchors[d] for o,d in [*PAIRS,*[(b,a) for a,b in PAIRS]] if o==a}
        target_inside=[start[0]+.012,start[1]+.008];targets[a]=min((v for v in usable if v!=start),key=lambda p:km(p,target_inside))
        wanted=set(targets.values());best={start:0};prev={};queue=[(0,start)]
        while queue and wanted:
            t,u=heapq.heappop(queue)
            if t!=best[u]:continue
            wanted.discard(u)
            for v,c,dist,oid in graph.get(u,()):
                new=t+c
                if new<best.get(v,float("inf")):
                    best[v]=new;prev[v]=(u,dist,oid);heapq.heappush(queue,(new,v))
        for d,end in targets.items():
            if end not in prev:continue
            points=[end]; names=Counter();way_ids=[];dist=0
            while end!=start:
                n,k,oid=prev[end]; dist+=k
                if labels[oid]:names[labels[oid]]+=k
                if not way_ids or way_ids[-1]!=oid:way_ids.append(oid)
                points.append(n);end=n
            out[f"{a}--{d}"]={"name":names.most_common(1)[0][0] if names else None,"coordinates":[p[:2] for p in points[::-1]],
                "km":round(dist,5),"geometrySource":"OpenStreetMap directed road path","wayIds":way_ids[::-1]}
            if a==d:out[f"{a}--{d}"]["reverseCoordinates"]=local_return(targets[d],start)
    print(f"{len(features)} ways; {len(graph)} road vertices; {len(out)} of {len(PAIRS)*2+len(ANCHORS)} directed regional paths")
    if len(out)!=len(PAIRS)*2+len(ANCHORS):raise ValueError("Missing directed regional connector")
    return out

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("roads",type=Path)
    parser.add_argument("--output",type=Path,default=Path("model/derived/connectors.json"))
    args=parser.parse_args();result=build(json.loads(args.roads.read_text())["features"])
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,separators=(",",":")))
