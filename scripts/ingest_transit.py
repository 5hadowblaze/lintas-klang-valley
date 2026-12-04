"""Convert publisher GTFS to region-filtered patterns without collapsing service dates or clocks."""
import csv, io, json, statistics, zipfile, hashlib
from collections import defaultdict, Counter
from datetime import date
from pathlib import Path
from shapely.geometry import LineString, Point, shape
from ingest_geo import write, feature, collection

REPLAY = date(2025,10,15)
PROXY_DAY = date(2026,12,9)
FEEDS = ("rkl","bus","feeder","ktmb")
FEED_LABEL = {"rkl":"Rapid Rail","bus":"Rapid KL bus","feeder":"MRT feeder","ktmb":"KTMB"}


def sec(time):
    h,m,s=map(int,time.strip().split(":"))
    return 3600*h+60*m+s


def read(z, name):
    if name+".txt" not in z.namelist(): return []
    with z.open(name+".txt") as f:
        return list(csv.DictReader(io.TextIOWrapper(f,encoding="utf-8-sig",newline="")))


def active_services(z, day):
    ymd=day.strftime("%Y%m%d"); weekday=day.strftime("%A").lower()
    active={c["service_id"] for c in read(z,"calendar") if c["start_date"]<=ymd<=c["end_date"] and c[weekday]=="1"}
    for exc in read(z,"calendar_dates"):
        if exc["date"]==ymd:
            if exc["exception_type"]=="1": active.add(exc["service_id"])
            else: active.discard(exc["service_id"])
    return active


def build(src,out):
    region=shape(json.loads((out/"boundary.geojson").read_text())["features"][0]["geometry"])
    routes_geo=[];stations=[];patterns={};dep={};audit={}; inventory=[]
    for feed in FEEDS:
        z=zipfile.ZipFile(src/feed)
        day=PROXY_DAY
        stops_list=read(z,"stops");trips_list=read(z,"trips")
        stops={s["stop_id"]:s for s in stops_list}
        positions={s["stop_id"]:[round(float(s["stop_lon"]),6),round(float(s["stop_lat"]),6)] for s in stops_list}
        inside={sid for sid,pt in positions.items() if region.covers(Point(pt))}
        route_dict={r["route_id"]:r for r in read(z,"routes")}
        active=active_services(z,day)
        # BRT is independently represented in the road bus feed. The Shah Alam
        # line has no gate observations in the baseline year and is future supply.
        ignored={"SA","BRT"} if feed=="rkl" else set()
        trips={t["trip_id"]:t for t in trips_list if t["service_id"] in active and t["route_id"] not in ignored}
        shapes=defaultdict(list)
        for row in read(z,"shapes"):
            shapes[row["shape_id"]].append((int(row["shape_pt_sequence"]),
                       [round(float(row["shape_pt_lon"]),6),round(float(row["shape_pt_lat"]),6)]))
        for points in shapes.values(): points.sort()
        times=defaultdict(list);skip=Counter()
        for row in read(z,"stop_times"):
            if row["trip_id"] not in trips: continue
            if row["stop_id"] not in stops or not row["departure_time"] or not row["arrival_time"]:
                skip["unknown stop or time"]+=1;continue
            times[row["trip_id"]].append((int(row["stop_sequence"]),row["stop_id"],sec(row["arrival_time"]),sec(row["departure_time"])))
        freqs=defaultdict(list)
        for r in read(z,"frequencies"):
            freqs[r["trip_id"]].append(dict(start=sec(r["start_time"]),end=sec(r["end_time"]),
                 headway=int(r["headway_secs"]),exact=r.get("exact_times")=="1"))
        stop_routes=defaultdict(set);route_trips=Counter();pattern_sets=defaultdict(list)
        for tid,trip in trips.items():
            rows=sorted(times[tid])
            if len(rows)<2 or not any(r[1] in inside for r in rows): continue
            # Regional departures retain observed stop times from the real trip,
            # including through trains. For the no-shape KTM feed, store the
            # entire contiguous study-area span plus the adjacent external stop.
            if feed=="ktmb":
                inside_idx=[i for i,row in enumerate(rows) if row[1] in inside]
                rows=rows[max(0,min(inside_idx)-1):max(inside_idx)+2]
            if any(row[3]<row[2] for row in rows) or any(b[2]<a[3] for a,b in zip(rows,rows[1:])):
                skip["non-monotone trip times"]+=1;continue
            rid=trip["route_id"];route_trips[rid]+=1
            sequence=tuple(row[1] for row in rows)
            sid=trip.get("shape_id","")
            key=(rid,sid,trip.get("direction_id",""),sequence)
            pattern_sets[key].append((tid,rows))
        for (rid,sid,direction,sequence),members in sorted(pattern_sets.items()):
            digest=hashlib.sha1((",".join(sequence)).encode()).hexdigest()[:10]
            key=f"{feed}:{rid}:{sid or 'stops'}:{direction}:{digest}";r=route_dict[rid]
            mode="rail" if feed in {"rkl","ktmb"} else "bus"
            name=r.get("route_short_name") or r["route_long_name"] or rid
            long_name=r["route_long_name"] or name
            headsign=trips[members[0][0]].get("trip_headsign") or stops[sequence[-1]]["stop_name"]
            geompts=[p for _,p in shapes.get(sid,[])]
            geometry_source="GTFS shape"
            if len(geompts)<2:
                geompts=[positions[s] for s in sequence]
                geometry_source="Stop sequence schematic; track alignment unknown"
            geo=LineString(geompts).simplify(0.000025,preserve_topology=False)
            raw_starts=[]; windows=[]; example=members[0][1]
            # Actual station-level data use all exact timetables, even when
            # the representative trip has slightly different running times.
            for tid,rows in members:
                start=rows[0][3]
                freq=freqs.get(tid,[])
                if freq: windows.extend(freq)
                else: raw_starts.append(start)
                for i,row in enumerate(rows[:-1]):
                    si=row[1]
                    if si not in inside: continue
                    station_id=feed+":"+si
                    stop_routes[si].add(key)
                    entries=dep.setdefault(station_id,{})
                    entry=entries.setdefault(key,dict(starts=[],frequencies=[],headsign=headsign,routeId=f"{feed}:{rid}",serviceDate=str(day)))
                    if freq:
                        offset=row[3]-start
                        entry["frequencies"].extend(dict(start=f["start"]+offset,end=f["end"]+offset,
                            headway=f["headway"],exact=f["exact"]) for f in freq)
                    else: entry["starts"].append(row[3])
                stop_routes[rows[-1][1]].add(key)
            raw_starts.sort()
            headways=[f["headway"]/60 for f in windows if f["start"]<9*3600 and f["end"]>7*3600]
            if not headways:
                morning=[s for s in raw_starts if 6*3600<=s<=10*3600]
                headways=[(b-a)/60 for a,b in zip(morning,morning[1:]) if b>a]
            props=dict(id=key, routeId=f"{feed}:{rid}",name=name,longName=long_name,feed=feed,
                       operator=FEED_LABEL[feed],mode=mode,category=r.get("category") or ("BRT" if rid=="B1000" else mode),
                       color=r.get("route_color") or None,direction=direction,headsign=headsign,
                       headwayMinutes=round(statistics.median(headways),2) if headways else None,
                       geometrySource=geometry_source, sourceDate="2026-12-04",serviceDate=str(day),
                       evidence="Scheduled weekday proxy", shapeId=sid or None)
            routes_geo.append(feature(geo,props))
            patterns[key]=dict(routeId=props["routeId"],feed=feed,geometrySource=geometry_source,
                stopIds=[feed+":"+s for s in sequence],arrivals=[row[2] for row in example],
                departures=[row[3] for row in example],frequencies=windows,starts=raw_starts,
                sampleTrip=members[0][0],runningTimeBasis="representative GTFS trip; individual stops query departures.json",
                serviceDate=str(day),clock="Asia/Kuala_Lumpur")
        for si,keys in stop_routes.items():
            if si not in inside: continue
            s=stops[si]; name=s["stop_name"];source=s.get("isOKU","").lower()
            stations.append(feature(Point(positions[si]),dict(id=feed+":"+si,stopId=si,name=name,
                  feed=feed,mode="rail" if feed in {"rkl","ktmb"} else "bus",
                  routes=sorted(keys),date=str(day),source="GTFS",accessibility="operator OKU tag" if source=="true" else "unknown",
                  wheelchairBoarding=s.get("wheelchair_boarding") or None,stopCode=s.get("stop_code") or None)))
        for rid,r in route_dict.items():
            inventory.append(dict(feed=feed,routeId=rid,name=r["route_long_name"] or r.get("route_short_name"),tripsInRegion=route_trips[rid],
                status="2026 opening; omit from 2025 proxy" if feed=="rkl" and rid=="SA" else
                       "duplicated BRT inventory; served from bus feed" if feed=="rkl" and rid=="BRT" else
                       "weekday proxy" if route_trips[rid] else "outside region or no active regional trip in selected proxy calendar"))
        audit[feed]=dict(sourceDate="2026-12-04", replayDate=str(REPLAY), usedCalendarDate=str(day),
             historicalCalendarMatch=sorted(active_services(z,REPLAY)), trueHistoricalSnapshot=False,
             activeServiceIds=sorted(active),departuresSkipped=dict(skip), totalTrips=len(trips_list), activeRegionalTrips=sum(route_trips.values()),
             calendar=read(z,"calendar"),shapeCount=len(shapes),rawStops=len(stops_list),duplicateStopIds=len(stops_list)-len(stops),
             activeRegionalRoutes=len(route_trips),activeRegionalStops=len(inside.intersection(stop_routes)),errors="local schema/calendar checks only")
    for entries in dep.values():
        for entry in entries.values():
            entry["starts"].sort()
            entry["frequencies"].sort(key=lambda f:f["start"])
    write(out/"stations.geojson",collection(stations));write(out/"routes.geojson",collection(routes_geo))
    write(out/"service-patterns.json",patterns);write(out/"departures.json",dep)
    write(out/"transit-audit.json",audit);write(out/"route-inventory.json",inventory)
    print("stops",len(stations),"patterns",len(patterns),"stations with departures",len(dep))


if __name__=="__main__":
    import sys
    build(Path(sys.argv[1]),Path(sys.argv[2]))
