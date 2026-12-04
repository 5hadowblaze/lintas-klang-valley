"""Independent R5 7.5 walking, cycling and walk/transit skims against a dated proxy day."""
import argparse,csv,datetime,hashlib,io,json,pathlib,tempfile,zipfile
import geopandas as gpd
import pandas as pd

def filtered_feed(src,dst,omit,frequency_zone=None):
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst,"w",compression=zipfile.ZIP_DEFLATED) as b:
        def read(k):return list(csv.DictReader(io.StringIO(a.read(k+".txt").decode("utf-8-sig"))))
        keep={r["route_id"] for r in read("routes") if r["route_id"] not in omit}
        trips={r["trip_id"] for r in read("trips") if r["route_id"] in keep}
        scheduled={}
        additions = []
        time_additions = []
        frequency_trips={r["trip_id"] for r in read("frequencies")} if "frequencies.txt" in a.namelist() else set()
        if frequency_zone:
            from collections import defaultdict
            from shapely.geometry import Point
            included={r["stop_id"] for r in read("stops") if frequency_zone.covers(Point(float(r["stop_lon"]),float(r["stop_lat"])))}
            by=defaultdict(list)
            for r in read("stop_times"):by[r["trip_id"]].append(r)
            groups=defaultdict(list)
            for r in read("trips"):
                timetable=sorted(by[r["trip_id"]],key=lambda x:int(x["stop_sequence"]))
                if not timetable or not any(i["stop_id"] in included for i in timetable):continue
                scheduled[r["trip_id"]]=True
                if r["trip_id"] in frequency_trips:continue
                signature=(r["route_id"],r["service_id"],tuple(i["stop_id"] for i in timetable))
                def seconds(t):
                    h,m,v=map(int,t.split(":"));return h*3600+m*60+v
                groups[signature].append((seconds(timetable[0]["departure_time"]),r,timetable))
            for group in groups.values():
                ordered=sorted(group,key=lambda g:(g[0],g[1]["trip_id"]))
                for (start,r,tt),(end,_,__) in zip(ordered,ordered[1:]):
                    if end-start<120 or end-start>7200:continue
                    new_id=r["trip_id"]+"-extra";trips.add(new_id);additions.append({**r,"trip_id":new_id})
                    for v in tt:
                        times={}
                        for col in ("departure_time","arrival_time"):
                            t=seconds(v[col])+(end-start)//2;times[col]=f"{t//3600:02}:{t%3600//60:02}:{t%60:02}"
                        time_additions.append({**v,**times,"trip_id":new_id})
        for name in a.namelist():
            if "/" in name or not name.endswith(".txt"):continue
            data=read(name[:-4])
            if not data:continue
            buf=io.StringIO();writer=csv.DictWriter(buf,fieldnames=data[0],lineterminator="\n");writer.writeheader()
            if name=="trips.txt":data=data+additions
            if name=="stop_times.txt":data=data+time_additions
            for r in data:
                if name=="frequencies.txt" and r["trip_id"] in scheduled:r={**r,"headway_secs":str(max(1,int(r["headway_secs"])//2))}
                if name=="routes.txt" and r["route_id"] not in keep:continue
                if name in ("trips.txt","stop_times.txt","frequencies.txt") and r["trip_id"] not in trips:continue
                writer.writerow(r)
            b.writestr(name,buf.getvalue())
        return {"servedTrips":len(scheduled),"extraScheduledTrips":len(additions),"frequencyTripsModified":len(set(scheduled)&frequency_trips)}
def main(args):
    import r5py
    data=args.data;rows=json.loads((data/"zones.json").read_text());orig=gpd.GeoDataFrame({"id":[r["id"] for r in rows]},
        geometry=gpd.points_from_xy([r["lon"] for r in rows],[r["lat"] for r in rows]),crs="EPSG:4326")
    jobs={r["id"]:r["jobs"] for r in rows};records=[];access=[]
    with tempfile.TemporaryDirectory() as work:
        feeds=[];modifications={}
        zone=None
        if args.scenario:
            sc=json.loads(args.scenario.read_text())
            if len(sc["edits"])!=1 or sc["edits"][0]["type"]!="feeder_frequency" or sc["edits"][0]["value"]!=2:
                raise ValueError("This R5 feed adapter accepts a single doubled local feeder-frequency intervention")
            target=sc["edits"][0]["zoneId"]
            from shapely.geometry import shape
            datazones=json.loads((data/"authorities.geojson").read_text())["features"]
            zone=next(shape(v["geometry"]) for v in datazones if target in v["properties"].values())
        for key,src in zip(("rail","feeder","bus","ktmb"),args.feed,strict=True):
            path=pathlib.Path(work)/(key+".zip");modifications[key]=filtered_feed(src,path,{"SA","BRT"} if key=="rail" else set(),zone if key=="feeder" else None);feeds.append(path)
        network=r5py.TransportNetwork(data/"network-20250101.osm.pbf",feeds,allow_errors=True)
        for name,modes in [("walk",[r5py.TransportMode.WALK]),("cycle",[r5py.TransportMode.BICYCLE]),("transit",[r5py.TransportMode.TRANSIT,r5py.TransportMode.WALK])]:
            for period,hour in (("am",8),("pm",17),("offpeak",13)) if name=="transit" else (("all",8),):
                result=r5py.TravelTimeMatrix(network,origins=orig,destinations=orig,
                    departure=datetime.datetime(2026,12,9,hour),departure_time_window=datetime.timedelta(minutes=15),
                    max_time=datetime.timedelta(minutes=120),transport_modes=modes,snap_to_network=True)
                for a in result.to_dict("records"):
                    t=a["travel_time"];records.append({"origin":a["from_id"],"destination":a["to_id"],"period":period,"mode":name,
                        "minutes":None if pd.isna(t) else int(t)})
                for origin in orig.id:
                    valid=[v for v in records if v["origin"]==origin and v["mode"]==name and v["period"]==period and v["minutes"] is not None]
                    access.append({"origin":origin,"mode":name,"period":period,**{f"jobs{n}":sum(jobs[v["destination"]] for v in valid if v["minutes"]<=n) for n in (30,45,60)}})
                print(name,period,"reachable",int(result.travel_time.notna().sum()),flush=True)
    args.output.write_text(json.dumps({"engine":"r5py 1.1.0 / R5 7.5","crs":"EPSG:4326","timeZone":"Asia/Kuala_Lumpur",
        "serviceDate":"2026-12-09","replayDate":"2025-10-15","scenario":sc["id"] if args.scenario else "baseline","scheduleEdits":modifications,"units":"minutes / workplace jobs",
        "method":"15-minute departure window, 120-minute cutoff, 11 representative zone points. Intrazonal time is zero at this point resolution.",
        "feedHashes":[hashlib.sha256(p.read_bytes()).hexdigest() for p in args.feed],"od":records,"access":access},separators=(",",":")))
if __name__=="__main__":
    p=argparse.ArgumentParser(add_help=False);p.add_argument("--data",type=pathlib.Path,required=True);p.add_argument("--feed",type=pathlib.Path,nargs=4,required=True);p.add_argument("--output",type=pathlib.Path,required=True);p.add_argument("--scenario",type=pathlib.Path)
    args,_=p.parse_known_args();main(args)
