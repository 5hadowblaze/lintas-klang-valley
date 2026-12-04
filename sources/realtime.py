"""Server-side GTFS Realtime cache. One worker refresh per feed per 65 seconds."""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
import ssl
import tempfile
import time
from pathlib import Path
from urllib import request
from urllib.error import HTTPError

CATEGORIES = {"bus":"rapid-bus-kl", "feeder":"rapid-bus-mrtfeeder"}
BASE = "https://api.data.gov.my/gtfs-realtime/vehicle-position/prasarana?category="
PREPARED = Path(__file__).resolve().parents[1] / "public/data"


def decode(feed, raw, fetched):
    from google.transit import gtfs_realtime_pb2
    data=gtfs_realtime_pb2.FeedMessage()
    data.ParseFromString(raw)
    records=[]
    for e in data.entity:
        if not e.HasField("vehicle"): continue
        v=e.vehicle
        if not v.HasField("position"): continue
        lat,lon=v.position.latitude,v.position.longitude
        if not 101.1 <= lon <= 102.1 or not 2.5 <= lat <= 3.5: continue
        identifier=v.vehicle.id or e.id
        if not identifier: continue
        vid=hashlib.sha256((feed+"|"+identifier).encode()).hexdigest()[:16]
        records.append(dict(id=feed+"-"+vid,feed=feed,lon=round(lon,6),lat=round(lat,6),
              routeId=feed+":"+v.trip.route_id if v.trip.route_id else None,tripId=v.trip.trip_id or None,
              timestamp=int(v.timestamp) if v.HasField("timestamp") else None,
              bearing=v.position.bearing if v.position.HasField("bearing") else None,
              speedMps=v.position.speed if v.position.HasField("speed") else None,
              evidence="vehicle GPS",units="WGS84 degrees, m/s, Unix seconds UTC"))
    return dict(feed=feed,sourceUrl=BASE+CATEGORIES[feed],license="CC BY 4.0",
                source="Prasarana via data.gov.my",observations=records,crs="EPSG:4326",
                precision="Reported bus positions in regional bounding box; GPS error possible",
                feedTimestamp=int(data.header.timestamp) if data.header.HasField("timestamp") else None,
                retrievedAt=fetched,sha256=hashlib.sha256(raw).hexdigest())


def latest_positions(feed, *, online=False, cache_directory=None):
    """Return the latest persisted snapshot, optionally checking the publisher."""
    if feed not in CATEGORIES: raise ValueError("Choose bus or feeder")
    root=Path(cache_directory) if cache_directory else Path(tempfile.gettempdir())/f"klang-valley-feeds-{os.getuid()}"
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock_file=root/(feed+".lock"); cached_file=root/(feed+".json")
    with lock_file.open("a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        now=int(time.time())
        fixture=PREPARED/("observed-"+feed+".json")
        if cached_file.exists():
            state=json.loads(cached_file.read_text())
        else:
            state=dict(nextCheck=0,snapshot=json.loads(fixture.read_text()) if fixture.exists() else None,error=None)
        if online and now>=state["nextCheck"]:
            state.update(nextCheck=now+65,error=None)
            try:
                import certifi
                req=request.Request(BASE+CATEGORIES[feed],headers={"User-Agent":"Klang-Valley-Mobility/1.0"})
                with request.urlopen(req,timeout=8,context=ssl.create_default_context(cafile=certifi.where())) as response:
                    raw=response.read(4*1024*1024+1)
                if len(raw)>4*1024*1024: raise ValueError("Unexpectedly large response")
                snap=decode(feed,raw,now)
                # If the feed publishes zero active vehicles, retain its actual
                # empty report; a valid zero is distinct from an HTTP failure.
                state.update(snapshot=snap)
            except Exception as exc:
                state["error"]=type(exc).__name__+(": HTTP "+str(exc.code) if isinstance(exc,HTTPError) else "")
                if isinstance(exc,HTTPError) and exc.code==429:
                    delay=exc.headers.get("Retry-After","")
                    state["nextCheck"]=max(state["nextCheck"],now+(int(delay) if delay.isdigit() else 120))
            with tempfile.NamedTemporaryFile(dir=root,mode="w",delete=False) as tmp:
                json.dump(state,tmp,separators=(",",":"));tmp_name=tmp.name
            os.replace(tmp_name,cached_file)
        snap=state["snapshot"] or dict(feed=feed,observations=[],feedTimestamp=None,retrievedAt=None,source="Prasarana via data.gov.my")
        age=now-snap["feedTimestamp"] if snap.get("feedTimestamp") else None
        quality="unavailable" if state["snapshot"] is None else "outage" if state["error"] else "archived" if not online else "recent" if age is not None and 0<=age<=120 else "stale"
        rows=[]
        for row in snap["observations"]:
            row_age=now-row["timestamp"] if row.get("timestamp") is not None else None
            position_quality=("archived" if not online else "unknown time" if row_age is None else
                              "recent" if 0<=row_age<=120 else "stale")
            rows.append(dict(row,ageSeconds=row_age,positionStatus=position_quality))
        return dict(snap,observations=rows,status=quality,ageSeconds=age,lastError=state["error"],nextCheck=state["nextCheck"],
            checkedAt=now,staleAfterSeconds=120)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("feed",choices=CATEGORIES)
    parser.add_argument("--snapshot",type=Path,required=True)
    args=parser.parse_args()
    result=latest_positions(args.feed,online=True)
    if result["lastError"] or result["retrievedAt"] is None: raise SystemExit(result["lastError"] or "No data")
    result={k:v for k,v in result.items() if k not in {"lastError","status","ageSeconds","nextCheck","checkedAt","staleAfterSeconds"}}
    result["observations"]=[{k:v for k,v in row.items() if k not in {"ageSeconds","positionStatus"}} for row in result["observations"]]
    args.snapshot.write_text(json.dumps(result,separators=(",",":")))
    print(args.feed,len(result["observations"]),result["feedTimestamp"])
