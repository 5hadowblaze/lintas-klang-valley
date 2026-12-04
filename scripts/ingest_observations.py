"""Retain matched observation units and station identifiers; withhold calibration rows before fitting."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pymupdf
from ingest_geo import DATE, write

def partition(origin, destination):
    # Fold assignment is invariant to the measured flow and model outcome.
    pair = (origin + "|" + destination).encode()
    return "holdout" if int.from_bytes(hashlib.sha256(pair).digest()[:4],"big") % 5 == 0 else "training"


def build(src,out):
    filters=[("date","=",datetime.combine(DATE,datetime.min.time()))]
    obs={}
    for feed,label in [("rapidod","Rapid Rail"),("komuterod","KTM Komuter")]:
        rows=pq.read_table(src/feed,filters=filters).to_pandas()
        if feed=="rapidod":
            rows=rows[~rows.origin.str.contains(r"^A0:|All Stations",case=False,regex=True) &
                      ~rows.destination.str.contains(r"^A0:|All Stations",case=False,regex=True)].copy()
        assert len(rows)>0
        rows["fold"]=[partition(a,b) for a,b in zip(rows.origin,rows.destination)]
        rows.to_parquet(out/(feed+"-20251015.parquet"),index=False)
        od=rows.groupby(["origin","destination"]).ridership.sum().reset_index()
        station_load=od.groupby("origin").ridership.sum().sort_values(ascending=False)
        hold=rows[rows.fold=="holdout"]
        obs[feed]=dict(date=str(DATE),source=label,units="station-pair gate trips",
             geography="Rapid Rail Klang Valley" if feed=="rapidod" else "all national Komuter (geographic filtering required)",
             temporalUnit="day" if feed=="rapidod" else "hour of entry",rows=len(rows),
             trips=int(rows.ridership.sum()),origins=len(station_load),heldoutRows=len(hold),heldoutTrips=int(hold.ridership.sum()),
             topOrigins=dict((k,int(v)) for k,v in station_load.head(12).items()),
             byOrigin=dict((k,int(v)) for k,v in station_load.items()))
    obs["headline"] = {k:v for k,v in pq.read_table(src/"headline",filters=[("date","=",DATE)]).to_pylist()[0].items()
                       if k in {"bus_rkl","rail_lrt_ampang","rail_lrt_kj","rail_mrt_pjy","rail_mrt_kajang","rail_monorail","rail_komuter","rail_lrt_shah_alam"}}
    obs["headlineUnits"]="Daily operator trips by published series; rail gate trips and headline services are different grouping conventions."
    source=pymupdf.open(src/"mot25");text=source[52].get_text(sort=True);counts=[]
    # Retain all ten published annual values for the Selangor section.
    for line in text.splitlines():
        match=re.match(r"\s*\d+\s+(BR\s*\d+)\s+(.+?)\s{2,}([\d,]+(?:\s+[\d,]+){9})\s*$",line)
        if match:
            values=[int(v.replace(",","")) for v in match[3].split()]
            code=re.sub(r"\s+","",match[1]);counts.append(dict(stationId=code,name=match[2].strip(),
                history=dict(zip(range(2016,2026),values)),adt2025=values[-1],unit="all vehicles/day (ADT)",
                time="annual 2025 ADT",source="MOT/Ministry of Works Table 1.12, PDF p53",
                lat=None,lon=None,direction=None,vehicleClass="all",matchStatus="corridor only; exact count point and direction unavailable",
                fold="holdout" if code in {"BR108","BR604","BR902"} else "training"))
    assert len(counts)==8
    write(out/"road-counts.json",counts)
    write(out/"observations.json",obs)
    print("held-out rail samples",[(s,obs[s]["heldoutRows"]) for s in ("rapidod","komuterod")],"MOT sites",len(counts))


def bus(src,out):
    start=int(datetime(2025,10,15,tzinfo=ZoneInfo("Asia/Kuala_Lumpur")).timestamp())
    end=start+86400
    results=[]
    archives=[]
    for name in ["kricity","krifeeder"]:
        raw=pq.ParquetFile(src/name)
        # Only source pings falling on the local service day. Never export licence
        # plates or raw vehicle identifiers. Report per-route aggregates only.
        dfs=[]
        for batch in raw.iter_batches(batch_size=200000,columns=["timestamp","trip_id","route_id","latitude","longitude","vehicle_id"]):
            df=batch.to_pandas();df["t"]=pd.to_numeric(df.timestamp,errors="coerce")
            active=df[(df.t>=start)&(df.t<end)&df.latitude.astype(float).between(2.5,3.5)&df.longitude.astype(float).between(101.1,102.05)]
            if not active.empty: dfs.append(active.copy())
        if not dfs: continue
        df=pd.concat(dfs).drop_duplicates(["t","vehicle_id","trip_id"]).sort_values(["vehicle_id","trip_id","t"])
        for col in ["latitude","longitude"]: df[col]=pd.to_numeric(df[col])
        sample=df[(df.t>=start+8*3600)&(df.t<start+8*3600+300)]
        feed="bus" if name=="kricity" else "feeder"
        def anonymous_id(value):
            return feed+"-"+hashlib.sha256((feed+"|"+str(value)).encode()).hexdigest()[:16]
        for r in sample.itertuples():
            archives.append(dict(id=anonymous_id(r.vehicle_id), feed=feed, lon=round(float(r.longitude),6),
                lat=round(float(r.latitude),6), timestamp=int(r.t), routeId=feed+":"+str(r.route_id),
                tripId=str(r.trip_id),evidence="archived vehicle GPS"))

        groups=df.groupby(["vehicle_id","trip_id","route_id"])
        dt=groups.t.diff();dy=groups.latitude.diff()*111.195
        dx=groups.longitude.diff()*111.195*np.cos(np.deg2rad(df.latitude))
        df["stepKm"]=np.hypot(dx,dy); df["dt"]=dt
        # Gap and teleport filtering; displacement is a lower bound on link length.
        df["speedKmh"]=df.stepKm/dt*3600
        for rid,sub in df.groupby("route_id"):
            move=sub[sub.dt.between(5,180)&sub.speedKmh.between(2,85)].copy()
            stopped=sub[sub.dt.between(5,180)&(sub.speedKmh<2)]
            results.append(dict(feed=name,route=str(rid),date=str(DATE),pings=len(sub),vehicles=int(sub.vehicle_id.nunique()),
                    movingIntervals=len(move),stoppedOrSlowIntervals=len(stopped),sourceStart=int(sub.t.min()),sourceEnd=int(sub.t.max()),
                    movingSpeedKmh=round(float(move.stepKm.sum()/move.dt.sum()*3600),2) if len(move) else None,
                    medianGapSeconds=round(float(sub.dt.dropna().median()),1) if sub.dt.notna().any() else None))
    write(out/"bus-operations.json",dict(date=str(DATE),timezone="Asia/Kuala_Lumpur",
           method="Successive pings for the same vehicle/trip/route, 5–180 s apart, filtered 2–85 km/h. Speed from summed straight-line displacement over moving time. Excludes slow/dwell samples, cannot represent cars or full passenger travel times.",
           records=results,source="Khazanah Research Institute Greater Kuala Lumpur Mobilities October 2025 Parquet, Rapid KL/MRT feeder"))
    archives.sort(key=lambda r:(r["timestamp"],r["id"]))
    write(out/"observed-20251015.json",dict(status="archived",source="Khazanah Research Institute and Prasarana",
        date=str(DATE),timezone="Asia/Kuala_Lumpur",crs="EPSG:4326",start=start+8*3600,endExclusive=start+8*3600+300,
        units="Unix seconds UTC, WGS84 longitude and latitude",observations=archives,
        limits="Unmatched raw GPS pings, five-minute clip; no interpolation across gaps. Feed-specific route IDs may differ from the current static schedule."))
    print("observed route aggregates",len(results),"historical GPS pings",len(archives))


if __name__=="__main__":
    import sys
    (bus if len(sys.argv)>3 and sys.argv[3]=="bus" else build)(Path(sys.argv[1]),Path(sys.argv[2]))
