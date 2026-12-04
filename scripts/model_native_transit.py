"""Regional GTFS → MATSim schedule and scaled transit passengers for native scenario jobs."""
import gzip
import hashlib
import json
import math
import random
import xml.etree.ElementTree as E
from collections import Counter,defaultdict
from .model_matsim import save
from model.config import PERIODS
from model.engine import scenario_key,solved
from model.geography import data_dir,km,nearest,read_json

def clock(sec):
    sec=max(0,round(sec))
    return f"{sec//3600:02d}:{sec%3600//60:02d}:{sec%60:02d}"

def merc(pt):
    return 6378137*math.radians(pt[0]),6378137*math.log(math.tan(math.pi/4+math.radians(pt[1])/2))

def adjusted_starts(pattern,ratio):
    starts=set()
    for band in pattern["frequencies"]:
        head=max(30,round(band["headway"]/ratio))
        starts.update(range(int(band["start"]),int(band["end"]),head))
    fixed=sorted(set(pattern["starts"]))
    if len(fixed)>1 and ratio!=1:
        # Redistribute runs within each continuous service span, preserving the first and last.
        span=[];spans=[]
        for t in fixed:
            if span and t-span[-1]>7200:spans.append(span);span=[]
            span.append(t)
        if span:spans.append(span)
        for span in spans:
            count=max(1,round((len(span)-1)*ratio)+1)
            for i in range(count):
                index=i*(len(span)-1)/max(1,count-1);j=int(index);f=index-j
                starts.add(round(span[j]*(1-f)+span[min(j+1,len(span)-1)]*f))
    else:starts.update(fixed)
    return sorted(starts)

def attach_transit(scenario,folder,rate):
    s,key=scenario_key(scenario);context,demand=solved(key);zs,_,rail,_,edits,_=context
    data=data_dir();patterns=read_json(data/"service-patterns.json");station_geo=read_json(data/"stations.geojson")
    if not patterns or not station_geo:raise ValueError("Native transit requires service-patterns.json and stations.geojson")
    stops={f["properties"]["id"]:(f["geometry"]["coordinates"],f["properties"]["name"]) for f in station_geo["features"]}
    stations_zone={sid:nearest(v[0],zs) for sid,v in stops.items()}
    # New service drawings enter the same native schedule once with explicit station and service assumptions.
    extra=[]
    for i,e in enumerate(s["edits"]):
        if e["type"] not in ("rail_extension","feeder_route","new_station") or e.get("effectiveYear",2025)>s["year"] or not e.get("value",1):continue
        geo=e.get("geometry") or {};points=geo["coordinates"] if geo.get("type")=="LineString" else []
        if not points and e["type"]=="new_station":
            o=e.get("zoneId");candidate=next((row for k,row in rail.items() if k.split("--")[0]==o and row["routeId"]=="scenario-extension"),None)
            if candidate:points=candidate["coordinates"]
        if len(points)<2:continue
        mode="feeder" if e["type"]=="feeder_route" else "rkl"
        for direction,coords in enumerate((points,points[::-1])):
            ids=[];seconds=[];total=0
            for k,pt in enumerate(coords):
                if k:total+=max(15,round(km(coords[k-1],pt)*3600/(22 if mode=="feeder" else 42)))
                sid=f"proposal-{i}-{direction}-{k}";ids.append(sid);seconds.append(21600+total)
                stops[sid]=(pt,f"Proposed {mode} stop {k+1}");stations_zone[sid]=nearest(pt,zs)
            extra.append((f"proposal-{i}-{direction}",{"routeId":f"proposal-{i}","feed":mode,"stopIds":ids,"arrivals":seconds,"departures":seconds,
                "starts":[],"frequencies":[{"start":21600,"end":82800,"headway":720 if mode=="feeder" else 600}]}))
    net=E.parse(folder/"network.xml").getroot();nodes=net.find("nodes");links=net.find("links")
    sched=E.Element("transitSchedule");fac=E.SubElement(sched,"transitStops")
    fleet=E.Element("vehicleDefinitions",{"xmlns":"http://www.matsim.org/files/dtd","xmlns:xsi":"http://www.w3.org/2001/XMLSchema-instance",
        "xsi:schemaLocation":"http://www.matsim.org/files/dtd http://www.matsim.org/files/dtd/vehicleDefinitions_v2.0.xsd"})
    cap={}
    # Supply is timetable-complete. Integer capacity is sampled at least one person per physical vehicle.
    for feed,capacity in (("rkl",700),("ktmb",650),("bus",65),("feeder",50)):
        seats=max(1,round(capacity*rate));cap[feed]={"assumedFullCapacity":capacity,"simulatedSeats":seats}
        v=E.SubElement(fleet,"vehicleType",id=feed);E.SubElement(v,"capacity",seats=str(seats),standingRoomInPersons="0");E.SubElement(v,"length",meter="20")
        E.SubElement(v,"maximumVelocity",meterPerSecond="60");E.SubElement(v,"passengerCarEquivalents",pce="1")
    lines={};facilities={};boarding_links=defaultdict(list);summary=Counter();skips=Counter();revised=Counter()
    for no,(key,p) in enumerate([*patterns.items(),*extra]):
        keep=[j for j,sid in enumerate(p["stopIds"]) if sid in stops and j<len(p["arrivals"]) and j<len(p["departures"])]
        if len(keep)<2:skips["fewerThanTwoStops"]+=1;continue
        sids=[p["stopIds"][j] for j in keep]
        feed=p["feed"];zones={stations_zone[sid] for sid in sids};kind="rail_frequency" if feed in ("rkl","ktmb") else "feeder_frequency"
        ratio=1
        if feed!="ktmb":
            applied=[edits[z][kind] for z in zones if kind in edits[z]]
            if applied:ratio=max(applied,key=lambda a:abs(math.log(a)))
        timetable=adjusted_starts(p,ratio)
        if not timetable:skips["noDepartures"]+=1;continue
        if ratio!=1:revised["patterns"]+=1;revised["departureDelta"]+=len(timetable)-len(adjusted_starts(p,1))
        raw0=p["arrivals"][keep[0]];base0=p["arrivals"][0];delta=raw0-base0
        lane=max((edits[z].get("bus_lane",0) for z in zones),default=0) if feed in ("bus","feeder") else 0
        speed_factor=1-.17*lane;prefix=f"p{no}"
        route_id=p["routeId"];name=route_id
        if route_id not in lines:lines[route_id]=E.SubElement(sched,"transitLine",id=route_id)
        tr=E.SubElement(lines[route_id],"transitRoute",id=prefix);E.SubElement(tr,"transportMode").text="rail" if feed in ("rkl","ktmb") else "bus"
        profile=E.SubElement(tr,"routeProfile");route=E.SubElement(tr,"route");dep=E.SubElement(tr,"departures")
        previous_arr=previous_dep=0
        for i,(j,sid) in enumerate(zip(keep,sids)):
            pt,label=stops[sid];x,y=merc(pt);node=f"{prefix}n{i}";lid=f"{prefix}l{i}"
            E.SubElement(nodes,"node",id=node,x=str(x),y=str(y))
            if i==0:E.SubElement(nodes,"node",id=prefix+"start",x=str(x-1),y=str(y))
            arr=max(previous_dep+int(i>0),round((p["arrivals"][j]-raw0)*speed_factor))
            depart=max(arr,round((p["departures"][j]-raw0)*speed_factor))
            prior_pt=stops[sids[i-1]][0] if i else pt
            dist=max(1,km(prior_pt,pt)*1000)
            E.SubElement(links,"link",id=lid,attrib={"from":f"{prefix}n{i-1}" if i else prefix+"start","to":node,"length":str(dist),
                "freespeed":str(min(60,max(.6,dist/max(1,arr-previous_dep)))),"capacity":"100000000","permlanes":"10","modes":"pt"})
            stop=f"{prefix}s{i}";facilities[stop]=(pt,stations_zone[sid])
            E.SubElement(fac,"stopFacility",id=stop,x=str(x),y=str(y),linkRefId=lid,name=label,isBlocking="false")
            E.SubElement(profile,"stop",refId=stop,arrivalOffset=clock(arr),departureOffset=clock(depart),awaitDeparture="true")
            E.SubElement(route,"link",refId=lid)
            boarding_links[stations_zone[sid]].append((pt,lid,feed))
            previous_arr,previous_dep=arr,depart
        for nt,t in enumerate(timetable):
            when=t+delta
            if when<0:continue
            vid=f"ptv-{prefix}-{nt}";E.SubElement(dep,"departure",id=vid,departureTime=clock(when),vehicleRefId=vid)
            E.SubElement(fleet,"vehicle",id=vid,type=feed);summary[feed]+=1
    save(net,folder/"network.xml",'<!DOCTYPE network SYSTEM "http://www.matsim.org/files/dtd/network_v2.dtd">')
    save(sched,folder/"schedule.xml",'<!DOCTYPE transitSchedule SYSTEM "http://www.matsim.org/files/dtd/transitSchedule_v2.dtd">')
    save(fleet,folder/"transit-vehicles.xml","")
    cfg=E.parse(folder/"config.xml").getroot()
    pt=E.SubElement(cfg,"module",name="transit")
    for name,val in (("useTransit","true"),("transitScheduleFile","schedule.xml"),("vehiclesFile","transit-vehicles.xml")):
        E.SubElement(pt,"param",name=name,value=val)
    save(cfg,folder/"config.xml",'<!DOCTYPE config SYSTEM "http://www.matsim.org/files/dtd/config_v2.dtd">')
    pop=E.parse(folder/"plans.xml").getroot();persons=Counter()
    # Sample endpoint activity locations among zonally eligible published stops. Routing and transfers are chosen by MATSim.
    for period,(records,_,__,___,____,_____) in demand.items():
        for (o,d),r in records.items():
            for mode in ("bus","transit","bike_transit"):
                n=r["numbers"][mode];key=f"{s['seed']}:{period}:{o}:{d}:{mode}";rng=random.Random(key)
                count=int(n*rate)+(rng.random()<n*rate%1)
                pickup=[v for v in boarding_links[o] if (v[2] in ("bus","feeder") if mode=="bus" else True)]
                drop=[v for v in boarding_links[d] if (v[2] in ("bus","feeder") if mode=="bus" else True)]
                if not pickup or not drop:skips["passengerDrawOutsideStopCoverage"]+=count;continue
                for i in range(count):
                    rng=random.Random(key+str(i));a=rng.choice(pickup);b=rng.choice(drop)
                    if o==d and a[1]==b[1]:b=drop[(drop.index(b)+1)%len(drop)]
                    if period=="am":when=rng.uniform(420,600)
                    elif period=="pm":when=rng.uniform(960,1140)
                    else:when=rng.choice((rng.uniform(360,420),rng.uniform(600,960),rng.uniform(1140,1320)))
                    pid="ptp-"+hashlib.sha256((key+str(i)).encode()).hexdigest()[:14]
                    pp=E.SubElement(pop,"person",id=pid);plan=E.SubElement(pp,"plan",selected="yes")
                    for idx,(pos,link,feed) in enumerate((a,b)):
                        x,y=merc(pos);attr={"type":"origin" if idx==0 else "destination","link":link,"x":str(x),"y":str(y)}
                        if idx==0:attr["end_time"]=clock(when*60)
                        E.SubElement(plan,"activity",attr)
                        if idx==0:E.SubElement(plan,"leg",mode="pt")
                    persons[mode]+=1
    save(pop,folder/"plans.xml",'<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">')
    out={"source":"Agency GTFS proxy weekday, 2026-12-09","patterns":no+1-sum(skips[k] for k in ("fewerThanTwoStops","noDepartures")),
        "servicesByFeed":dict(summary),"passengerPlans":sum(persons.values()),"byDemandMode":dict(persons),"capacity":cap,"skipped":dict(skips),"editedSupply":dict(revised),
        "notes":"Transit runs in separate schedule-aligned interstop links. On-street congestion feedback is approximated by bus-priority time changes. A minimum of one integer passenger space per trip limits crowding inference at small samples. Passenger origins and destinations are sampled near available stops."}
    (folder/"transit-input-summary.json").write_text(json.dumps(out))

def summarize_transit(folder):
    stats=json.loads((folder/"transit-input-summary.json").read_text());board=Counter();alight=Counter();active=Counter();top=Counter();runs=set();arrived=set();stuck=set();deferred=set()
    with gzip.open(folder/"output/output_events.xml.gz","rb") as f:
        for _,node in E.iterparse(f,events=("end",)):
            if node.tag!="event":continue
            a=node.attrib;pid=a.get("person","");vid=a.get("vehicle","");typ=a["type"]
            if pid.startswith("ptp-"):
                if typ=="PersonEntersVehicle" and vid.startswith("ptv-"):
                    board[pid]+=1;active[vid]+=1;top[vid]=max(top[vid],active[vid])
                if typ=="PersonLeavesVehicle" and vid.startswith("ptv-"):alight[pid]+=1;active[vid]-=1
                if typ=="actstart" and a.get("actType")=="destination":arrived.add(pid)
                if typ=="actstart" and a.get("actType")=="unserved":deferred.add(pid)
                if typ=="stuckAndAbort":stuck.add(pid)
            if typ=="TransitDriverStarts":runs.add(a.get("vehicleId",vid))
            node.clear()
    return {**stats,"operatedTrips":len(runs),"passengersWithBoarding":len(board),"boardings":sum(board.values()),"alightings":sum(alight.values()),
        "transfers":sum(max(0,n-1) for n in board.values()),"maximumSampledVehicleLoad":max(top.values(),default=0),
        "completedPassengerPlans":len(arrived),"deferredPassengerPlans":len(deferred),"stuckPassengerPlans":len(stuck),"personJourneysUnit":"unexpanded native passenger sample"}
