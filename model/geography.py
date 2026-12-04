"""Regional connectors and geodesic arithmetic. Spatial paths are EPSG:4326 lon/lat."""
import heapq
import json
import math
import os
from functools import lru_cache
from pathlib import Path
from .config import ROOT

ANCHORS = {
    "kuala-lumpur": ("Kuala Lumpur",101.6953,3.1478), "putrajaya": ("Putrajaya",101.696,2.9264),
    "klang": ("Klang",101.4452,3.0439), "shah-alam": ("Shah Alam",101.5181,3.0732),
    "petaling-jaya": ("Petaling Jaya",101.644,3.1059), "subang-jaya": ("Subang Jaya",101.5852,3.0472),
    "selayang": ("Selayang",101.644,3.2385), "ampang-jaya": ("Ampang Jaya",101.763,3.1501),
    "kajang": ("Kajang",101.7904,2.9928), "sepang": ("Sepang",101.699,2.816),
    "kuala-langat": ("Kuala Langat",101.5015,2.8135)
}
# Neighbourhood-zone connectors define permissible alternatives in the coarse assignment.
PAIRS = (
    ("klang","shah-alam"),("klang","kuala-langat"),("klang","subang-jaya"),
    ("shah-alam","petaling-jaya"),("shah-alam","subang-jaya"),("shah-alam","selayang"),
    ("subang-jaya","petaling-jaya"),("subang-jaya","putrajaya"),("subang-jaya","kuala-langat"),
    ("petaling-jaya","kuala-lumpur"),("petaling-jaya","selayang"),("petaling-jaya","putrajaya"),
    ("selayang","kuala-lumpur"),("selayang","ampang-jaya"),("kuala-lumpur","ampang-jaya"),
    ("kuala-lumpur","kajang"),("kuala-lumpur","putrajaya"),("ampang-jaya","kajang"),
    ("kajang","putrajaya"),("putrajaya","sepang"),("kuala-langat","sepang"),
    ("kuala-langat","putrajaya"),("kajang","sepang")
)
def data_dir():
    return Path(os.environ.get("KV_DATA_DIR", ROOT/"public/data"))

def read_json(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default

def list_zones():
    rows = read_json(data_dir()/"zones.json")
    if not rows: raise FileNotFoundError("Prepared public/data/zones.json is required. Run the published source loader.")
    return rows

def km(a,b):
    dx=(a[0]-b[0])*math.cos(math.radians((a[1]+b[1])*.5))
    return 111.195*math.hypot(dx,a[1]-b[1])

def length(coords):
    return sum(km(a,b) for a,b in zip(coords,coords[1:]))

def cut(coords,a,b):
    """Clip a polyline between fractions of cumulative length and retain all bends."""
    if b<a: return list(reversed(cut(coords,b,a)))
    lengths=[km(p,q) for p,q in zip(coords,coords[1:])]
    total=sum(lengths)
    if total<1e-8: return [coords[0],coords[-1]]
    lo,hi=total*a,total*b
    out=[]
    done=0.
    for p,q,seg in zip(coords,coords[1:],lengths):
        if done+seg>=lo and done<=hi and seg>0:
            for t in (max(0,(lo-done)/seg),min(1,(hi-done)/seg)):
                v=[round(p[i]+t*(q[i]-p[i]),6) for i in (0,1)]
                if not out or v!=out[-1]:out.append(v)
        done+=seg
    return out if len(out)>1 else [coords[0],coords[-1]]

def nearest(point,zones):
    return min(zones,key=lambda z:km(point,[z["lon"],z["lat"]]))["id"]

def shortest(nodes,links,times):
    outgoing={o:[] for o in nodes}
    for e in links:
        if e["origin"]!=e["destination"] and math.isfinite(times[e["id"]]):
            outgoing[e["origin"]].append(e)
    result={}
    for o in nodes:
        best={o:0.0}; pred={}; q=[(0.,o)]
        while q:
            cost,u=heapq.heappop(q)
            if cost!=best[u]:continue
            for e in outgoing[u]:
                v=e["destination"]; t=cost+times[e["id"]]
                if t<best.get(v,math.inf):
                    best[v]=t;pred[v]=(u,e["id"]);heapq.heappush(q,(t,v))
        for d in nodes:
            if o==d:
                lid=f"{o}--{d}"; result[o,d]=[lid] if math.isfinite(times[lid]) else []
            elif d not in best:result[o,d]=[]
            else:
                path=[];v=d
                while v!=o:
                    v,lid=pred[v];path.append(lid)
                result[o,d]=path[::-1]
    return result

def make_links(zones):
    derived=read_json(ROOT/"model/derived/connectors.json",{})
    result=[]
    for a,b in list(PAIRS)+[(b,a) for a,b in PAIRS]+[(z["id"],z["id"]) for z in zones]:
        lid=f"{a}--{b}"
        ia=next(z for z in zones if z["id"]==a);ib=next(z for z in zones if z["id"]==b)
        p=[ia["lon"],ia["lat"]]; q=[ib["lon"],ib["lat"]]
        if a==b:q=[round(p[0]+.012,6),round(p[1]+.008,6)]
        if lid not in derived:
            raise ValueError(f"Missing directed regional connector {lid}. Run scripts/model_network.py.")
        row=derived[lid]
        coords=row.get("coordinates", [p,q])
        result.append({"id":lid,"origin":a,"destination":b,"name":row.get("name") or f'{ia["name"]} – {ib["name"]}',
            "coordinates":coords, "km":round(row.get("km",length(coords)*1.22),4),
            "geometrySource":row["geometrySource"],"reverseCoordinates":row.get("reverseCoordinates"),"freeKph":32 if a==b else 56,
            "capacityPerHour":(max(3800,ia["population"]*.046) if a==b else max(2400,(ia["population"]+ib["population"])*.010)),
            "capacitySource":"assumed combined parallel corridor capacity, vehicles/hour"})
    return result
