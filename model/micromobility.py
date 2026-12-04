"""Dated user-supplied permission sequences for micromobility infrastructure."""
from datetime import date
from .geography import km, length

def checked(routes,zone_ids):
    from .config import number
    if not isinstance(routes,list) or len(routes)>1500:raise ValueError("Input supports up to 1500 micromobility routes")
    seen=set()
    for r in routes:
        if not isinstance(r,dict) or not isinstance(r.get("id"),str) or not r["id"] or r["id"] in seen:raise ValueError("A unique micromobility route ID is required")
        seen.add(r["id"])
        if r.get("origin") not in zone_ids or r.get("destination") not in zone_ids:raise ValueError("Invalid micromobility route zones")
        if r.get("permission") not in ("permitted","closed") or not r.get("source"):raise ValueError("A source and a permitted/closed classification are required")
        if date.fromisoformat(r["effectiveFrom"])>date.fromisoformat(r["effectiveTo"]):raise ValueError("Micromobility date range is reversed")
        links=r.get("links")
        if not isinstance(links,list) or not 1<=len(links)<=500:raise ValueError("A dated, ordered permission-link inventory is required")
        previous=None
        for link in links:
            if not isinstance(link,dict) or not link.get("id"):raise ValueError("Missing micromobility link ID")
            points=link.get("coordinates")
            if not isinstance(points,list) or not 2<=len(points)<=10000:raise ValueError("Each permission link must have at least two points")
            for pair in points:
                if not isinstance(pair,list) or len(pair)!=2:raise ValueError("Expect longitude,latitude pairs")
                number(pair[0],100,103,"longitude");number(pair[1],2,4,"latitude")
            if previous and km(previous,points[0])>.025:raise ValueError("Permission links are discontinuous by more than 25 m")
            if length(points)<=.0001:raise ValueError("Zero-length permission link")
            previous=points[-1]
        for name,low,high in (("headwayMinutes",0,180),("accessMinutes",0,90),("unlockRM",0,60),("perMinuteRM",0,8),("speedKph",1,35)):
            number(r.get(name),low,high,name)

def available(s):
    day=s["serviceDate"];best={};closures=set()
    valid=[r for r in s.get("micromobilityRoutes",[]) if r["effectiveFrom"]<=day<=r["effectiveTo"]]
    for r in valid:
        if r["permission"]=="closed":closures.update(l["id"] for l in r["links"])
    for r in valid:
        if r["permission"]!="permitted" or any(l["id"] in closures for l in r["links"]):continue
        coords=[]
        for link in r["links"]:
            points=link["coordinates"];coords.extend(points[1:] if coords and coords[-1]==points[0] else points)
        row={**r,"coordinates":coords,"km":length(coords)}
        row["rideMinutes"]=row["km"]/r["speedKph"]*60
        row["minutes"]=row["rideMinutes"]+r["accessMinutes"]+r["headwayMinutes"]/2
        row["costRM"]=r["unlockRM"]+r["perMinuteRM"]*row["rideMinutes"]
        key=r["origin"],r["destination"]
        if key not in best or row["minutes"]<best[key]["minutes"]:best[key]=row
    return best
