"""Compare independent historical bus GPS stop passages with weekday GTFS schedule times."""
import argparse
import hashlib
import json
import statistics
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import shape,Point

TZ=ZoneInfo("Asia/Kuala_Lumpur")
START=int(datetime(2025,10,15,tzinfo=TZ).timestamp())
PROJECT=Path(__file__).resolve().parents[1]
XY=Transformer.from_crs("EPSG:4326","EPSG:32647",always_xy=True)

def withheld(feed,vehicle):
    return int.from_bytes(hashlib.sha256(f"{feed}|{vehicle}|2025-10-15".encode()).digest()[:4],"big")%5==0

def load_day(path,feed):
    records=[];stats=Counter()
    for batch in pq.ParquetFile(path).iter_batches(batch_size=180000,columns=["timestamp","vehicle_id","trip_id","route_id","longitude","latitude"]):
        df=batch.to_pandas();df["t"]=pd.to_numeric(df.timestamp,errors="coerce")
        day=df[df.t.between(START,START+86400,inclusive="left")].copy()
        if day.empty:continue
        stats["datedPings"]+=len(day)
        day["lon"]=pd.to_numeric(day.longitude,errors="coerce");day["lat"]=pd.to_numeric(day.latitude,errors="coerce")
        region=day[day.lon.between(101.1,102.05)&day.lat.between(2.5,3.5)&day.vehicle_id.notna()&day.trip_id.notna()]
        mask=region.vehicle_id.map({v:withheld(feed,v) for v in region.vehicle_id.unique()})
        stats["heldoutPings"]+=int(mask.sum())
        records.append(region[mask][["vehicle_id","trip_id","route_id","t","lon","lat"]])
    frame=pd.concat(records).sort_values(["vehicle_id","trip_id","t"]).drop_duplicates(["vehicle_id","trip_id","t"])
    stats["heldoutVehicles"]=len(frame.vehicle_id.unique())
    return frame,stats

def prepare(data):
    load=lambda n:json.loads((data/n).read_text())
    patterns=load("service-patterns.json");routes={r["properties"]["id"]:r["properties"] for r in load("routes.geojson")["features"]}
    polys=[(r["properties"]["name"],shape(r["geometry"])) for r in load("authorities.geojson")["features"]]
    stops={r["properties"]["id"]:(r["geometry"]["coordinates"],r["properties"]["name"]) for r in load("stations.geojson")["features"]}
    candidates=defaultdict(list)
    for k,p in patterns.items():
        if p["feed"] not in {"bus","feeder"}:continue
        g=routes[k];ids=p["stopIds"];usable=[i for i in range(1,len(ids)-1) if ids[i] in stops]
        if len(usable)<5:continue
        coords=np.array([stops[ids[i]][0] for i in usable]);xy=np.column_stack(XY.transform(coords[:,0],coords[:,1]))
        # Coincident stops at distinct order positions make direction ambiguous.
        tree=cKDTree(xy);distinct=[i for i,near in enumerate(tree.query_ball_tree(tree,12)) if len(near)==1]
        if len(distinct)<5:continue
        ix=np.array([usable[j] for j in distinct]);tree=cKDTree(xy[distinct])
        zones={int(i):next((z for z,poly in polys if poly.covers(Point(stops[ids[i]][0]))),"buffer") for i in ix}
        routekey=g["routeId"].split(":",1)[1] if p["feed"]=="bus" else g["name"].strip().upper()
        candidates[p["feed"],routekey].append(dict(key=k,p=p,g=g,tree=tree,ix=ix,zones=zones))
    return candidates,stops

def events_for(p,xy,times):
    dist,nearest=p["tree"].query(xy)
    events=[]
    for i,d in enumerate(dist):
        if d>45:continue
        idx=int(p["ix"][nearest[i]])
        if events and events[-1][0]==idx and times[i]-times[events[-1][2]]<=100:
            events[-1][2]=i;events[-1][3]=min(events[-1][3],float(d))
        else: events.append([idx,i,i,float(d)])
    return events

def pairs_for(events,p,times):
    # Every fixed group of four successive scheduled stop intervals is tested once
    # per trip traversal. Evidence requires at least one intervening matched stop.
    by_start=defaultdict(list)
    for i,e in enumerate(events):by_start[e[0]].append(i)
    for a in range(1,len(p["p"]["stopIds"])-5,4):
        b=a+4
        for i in by_start[a]:
            chain=[events[i]]
            for event in events[i+1:]:
                if event[0]<=chain[-1][0] or event[0]>b:break
                chain.append(event)
                if event[0]==b:break
            if len(chain)<3 or chain[-1][0]!=b:continue
            begin=chain[0][2];end=chain[-1][1];duration=int(times[end]-times[begin])
            if duration<=0:continue
            yield a,b,begin,end,duration,chain

def measure(frame,candidates,stops,feed,stats):
    observations=[]
    for (vehicle,trip,route),group in frame.groupby(["vehicle_id","trip_id","route_id"],sort=True):
        options=candidates.get((feed,str(route).strip().upper()),[])
        if not options:stats["noRouteAliasGroups"]+=1;continue
        raw_t=group.t.to_numpy(dtype=np.int64);x,y=XY.transform(group.lon.to_numpy(),group.lat.to_numpy());raw_xy=np.column_stack([x,y])
        breaks=np.r_[0,np.flatnonzero(np.diff(raw_t)>100)+1,len(raw_t)]
        for start,end in zip(breaks,breaks[1:]):
            xy=raw_xy[start:end];times=raw_t[start:end]
            if len(times)<5:continue
            match_options=[]
            for opt in options:
                # City bus GTFS-style trip identifiers frequently contain the shape ID.
                explicit=bool(opt["g"].get("shapeId") and opt["g"]["shapeId"] in str(trip))
                events=events_for(opt,xy,times)
                pairs=list(pairs_for(events,opt,times))
                if pairs:match_options.append(((explicit,len(pairs),sum(len(t[-1]) for t in pairs)),opt,pairs))
            if not match_options:continue
            match_options.sort(key=lambda a:a[0],reverse=True)
            if len(match_options)>1 and match_options[0][0]==match_options[1][0]:
                stats["ambiguousSegments"]+=1;continue
            _,opt,pairs=match_options[0];p=opt["p"];props=opt["g"]
            for a,b,i,j,actual,chain in pairs:
                planned=int(p["arrivals"][b]-p["departures"][a])
                if planned<=0:stats["untimedSchedulePairs"]+=1;continue
                sid,tid=p["stopIds"][a],p["stopIds"][b]
                lower=float(np.linalg.norm(xy[j]-xy[i]));max_gap=int(np.diff(times[i:j+1]).max())
                if lower<150:continue
                # Screen gross telemetry jumps independently of timetable agreement.
                segment_speed=np.linalg.norm(np.diff(xy[i:j+1],axis=0),axis=1)/np.diff(times[i:j+1])
                if np.any(segment_speed>36):stats["gpsJumpRejected"]+=1;continue
                hour=datetime.fromtimestamp(int(times[i]),tz=TZ).hour;period="am" if 7<=hour<10 else "pm" if 16<=hour<19 else "offpeak"
                observations.append(dict(feed=feed,route=props["name"],routeId=p["routeId"],pattern=opt["key"],
                    fromStop=sid,fromName=stops[sid][1],toStop=tid,toName=stops[tid][1],
                    originAuthority=opt["zones"][a],destinationAuthority=opt["zones"][b],period=period,
                    startUtc=int(times[i]),endUtc=int(times[j]),observedSec=actual,scheduledSec=planned,
                    residualSec=actual-planned,gpsPings=j-i+1,matchedStops=len(chain),maxGapSec=max_gap,
                    originOffsetMetres=round(float(np.linalg.norm(xy[i]-opt["tree"].data[np.flatnonzero(opt["ix"]==a)[0]])),1),
                    destinationOffsetMetres=round(float(np.linalg.norm(xy[j]-opt["tree"].data[np.flatnonzero(opt["ix"]==b)[0]])),1)))
    return observations

def summary(rows):
    err=[r["residualSec"] for r in rows]
    return dict(passages=len(rows),distinctRoutes=len({(r["feed"],r["routeId"]) for r in rows}),
         distinctStopPairs=len({(r["pattern"],r["fromStop"],r["toStop"]) for r in rows}),
         medianObservedSec=round(statistics.median(r["observedSec"] for r in rows),1),
         medianScheduledSec=round(statistics.median(r["scheduledSec"] for r in rows),1),
         meanBiasSec=round(statistics.mean(err),1),medianAbsErrorSec=round(statistics.median(map(abs,err)),1),
         maeSec=round(statistics.mean(map(abs,err)),1),p90AbsErrorSec=round(float(np.quantile(np.abs(err),.9)),1),
         medianMaxPingGapSec=round(statistics.median(r["maxGapSec"] for r in rows),1))

def build(src,data,out):
    candidates,stops=prepare(data);rows=[];quality={}
    for key,feed in [("kricity","bus"),("krifeeder","feeder")]:
        frame,stats=load_day(src/key,feed);obs=measure(frame,candidates,stops,feed,stats)
        rows+=obs;quality[feed]=dict(stats);print(feed,len(obs),dict(stats),flush=True)
    if not rows:raise RuntimeError("No eligible route/stop passages were matched")
    by_zone=defaultdict(list);by_route=defaultdict(list)
    for r in rows:
        by_zone[r["originAuthority"]].append(r);by_route[(r["feed"],r["route"],r["originAuthority"])].append(r)
    metadata=dict(observationDate="2025-10-15",scheduleServiceDate="2026-12-09",timezone="Asia/Kuala_Lumpur",
        source="KRI October 2025 city and feeder Parquet fleet archives; official Prasarana static GTFS via data.gov.my",
        evidence="Independent operating-time comparison of a weekday schedule proxy with held-out bus stop passages",
        holdout="SHA-256(feed|vehicle|2025-10-15) first uint32 modulo five equals zero; all pings of a selected vehicle-day held together. No tuning against these times.",
        matching="EPSG:32647 metric coordinates. Match same operator and exact route ID or published feeder number. Direction by trip shape ID and ordered stop evidence; exclude equal-score directions. Endpoints <=45 m from stops, >=1 intervening ordered matched stop, four scheduled stop intervals, >=150 m endpoint separation, complete GPS gaps <=100s and no >36m/s jump. Last origin fix to first destination fix; multiple passages by a vehicle are correlated.",
        uncertainty="A fix near a stop does not prove a door opened. Sampling and stopping-position offsets affect both endpoints. Times are movement proxies, excluding terminal pairs; each row contains endpoint offsets and maximum ping gap. A later Wednesday calendar proxy, route changes and a representative GTFS trip limit interpretation. This diagnostic does not estimate all bus passenger waits, running times or loads.",
        residualUnits="observed elapsed seconds minus scheduled duration (arrival at end minus departure from start), seconds per four scheduled stop intervals",
        dataFile="bus-holdout.parquet",coverage=quality,overall=summary(rows),byOriginAuthority={z:summary(rr) for z,rr in sorted(by_zone.items())},
        routeAuthority=[dict(feed=g[0],route=g[1],originAuthority=g[2],**summary(rr)) for g,rr in sorted(by_route.items())],
        examples=[],roadComparison="No comparable road-station point residual. MOT ADT lacks precise coordinates and direction, and retains all vehicle classes.")
    for z,matches in sorted(by_zone.items()):
        representative=sorted(matches,key=lambda r:(r["startUtc"],r["route"],r["fromStop"]))[len(matches)//2]
        metadata["examples"].append(representative)
    kajang=[r for r in rows if any(x in (r["fromName"]+" "+r["toName"]).lower() for x in ("cheras","kajang"))]
    metadata["byPeriod"]={period:summary([r for r in rows if r["period"]==period]) for period in sorted({r["period"] for r in rows})}
    metadata["byFeed"]={feed:summary([r for r in rows if r["feed"]==feed]) for feed in sorted({r["feed"] for r in rows})}
    zone_names={r["name"] for r in json.loads((data/"zones.json").read_text())}
    metadata["authoritiesWithoutEligiblePassage"]=sorted(zone_names-set(by_zone))
    metadata["cherasKajangNamedStopExample"]=next((r for r in sorted(kajang,key=lambda r:r["startUtc"]) if r["period"]=="am"),None)
    out.mkdir(parents=True,exist_ok=True);pd.DataFrame(rows).to_parquet(out/"bus-holdout.parquet",index=False)
    (out/"bus-holdout.json").write_text(json.dumps(metadata,ensure_ascii=False,separators=(",",":")))
    print("overall",metadata["overall"],"municipalities",len(by_zone))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--cache",type=Path,default=PROJECT/".cache/raw");p.add_argument("--data",type=Path,default=PROJECT/"public/data");p.add_argument("--out",type=Path,default=PROJECT/"public/diagnostics");a=p.parse_args()
    build(a.cache,a.data,a.out)
