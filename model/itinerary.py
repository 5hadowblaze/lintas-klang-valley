"""Ordered door-to-door legs and separate vehicle movements on the same service-day clock."""
import hashlib
from .config import PERIODS
from .geography import cut, km, length

def connect(parts):
    out=[]
    for part in parts:
        for pt in part:
            if not out or pt!=out[-1]:out.append(pt)
    return out

def build(o,d,mode,p,s,context,record,step_free=False,start_minute=None):
    zs,links,rails,active,edits,params=context;by={z["id"]:z for z in zs}
    if o not in by or d not in by:raise ValueError("Unknown origin or destination")
    if p not in PERIODS:raise ValueError("Unknown period")
    if mode not in {*record["costs"],"car_passenger","pillion","freight","micromobility","park_ride"}:
        return {"id":None,"feasible":False,"origin":o,"destination":d,"mode":mode,"legs":[],"vehicles":[],
                "reason":"No feasible connection under this regional model's distance, service or network constraints."}
    jid="J-"+hashlib.sha256(f"{s['seed']}:{o}:{d}:{mode}:{p}".encode()).hexdigest()[:10].upper()
    key=f"{o}--{d}";start=PERIODS[p][2] if start_minute is None else float(start_minute)
    time=start; legs=[];vehicles=[]
    lmap={e["id"]:e for e in links}
    road=connect([lmap[l]["coordinates"] for l in record["path"]]); z1=[by[o]["lon"],by[o]["lat"]];z2=[by[d]["lon"],by[d]["lat"]]
    direct=active.get(key,{})
    def unavailable(message):
        return {"id":jid,"feasible":False,"origin":o,"destination":d,"mode":mode,"period":p,
                "serviceDate":s["serviceDate"],"legs":[],"vehicles":[],"stepFree":step_free,"stepFreeVerified":False,
                "personJourneys":0,"boardings":0,"reason":message}
    def leg(m,role,frm,to,points,duration,cost=0,wait=0,service=None,vehicle=None,source="modelled",**extra):
        nonlocal time
        duration=max(wait+.01,duration)
        distance=length(points);row={"mode":m,"role":role,"from":frm,"to":to,"startMinute":round(time,5),
            "endMinute":round(time+duration,5),"waitMinutes":round(wait,4),"distanceKm":round(distance,4),
            "costRM":round(cost,3),"coordinates":points,"vehicleId":vehicle,"serviceId":service,"source":source,**extra}
        if "geometrySource" not in row:
            if points==road and road:row["geometrySource"]="OpenStreetMap directed road path"
            else:row["geometrySource"]=source
        row["schematic"]=row.get("schematic",False) or ("estimated" in row["geometrySource"] or "unmapped" in row["geometrySource"] or "chord" in row["geometrySource"] or source in ("modelled feeder","modelled egress feeder"))
        legs.append(row);time+=duration
        return row
    def move(vid,m,role,coords,a,b,occupancy,source="modelled",**extra):
        vehicles.append({"id":vid,"mode":m,"role":role,"startMinute":round(a,5),"endMinute":round(b,5),
            "coordinates":coords,"distanceKm":round(length(coords),4),"occupancy":occupancy,"source":source,**extra})
    reason=None
    profile="wheelchair" if step_free else "walk"
    if mode in ("transit","bike_transit","park_ride"):
        if o==d and key in rails:z2=rails[key].get("destinationPoint",z2)
        if direct.get("egress",{}).get(profile):z2=direct["egress"][profile][-1]
    kind={"car_passenger":"car","pillion":"motorcycle","park_ride":"transit"}.get(mode,mode)
    c=record["costs"].get(kind)
    if mode=="micromobility":
        permitted=record.get("micromobility")
        if permitted:
            leg("micromobility","rider",by[o]["name"],by[d]["name"],permitted["coordinates"],permitted["minutes"],permitted["costRM"],
                permitted["headwayMinutes"]/2,permitted["id"],jid+"-MICRO","user-supplied permitted link sequence",
                permissionSource=permitted["source"],effectiveFrom=permitted["effectiveFrom"],effectiveTo=permitted["effectiveTo"],
                linkIds=[link["id"] for link in permitted["links"]],accessMinutes=permitted["accessMinutes"])
            move(jid+"-MICRO","micromobility","occupied",permitted["coordinates"],start+permitted["headwayMinutes"]/2+permitted["accessMinutes"],time,1,"user-supplied permitted link sequence")
        else:
            reason="No dated permission sequence is available for this route and service day. Closed links preclude the ride."
    elif mode in ("walk","cycle","wheelchair"):
        pts=direct.get("cycleCoordinates" if mode=="cycle" else "wheelchairCoordinates" if mode=="wheelchair" or step_free else "coordinates")
        if not pts:return unavailable("No connected, water-screened path is available for this mode and zone pair.")
        mins=c["minutes"]
        if step_free and mode=="walk":mins*=1.22
        leg(mode,"traveller",by[o]["name"],by[d]["name"],pts,mins,c["costRM"],source=direct.get("source","unmapped active-travel connector"),
            accessibility=direct.get("accessibility","unknown"),crossingWaitMinutes=1.4*(1-edits[o].get("crossing",0)))
    elif mode in ("transit","bike_transit","park_ride"):
        rail=rails.get(key)
        if not rail or not c:
            reason="No matching rail service in the regional routing inventory"
        else:
            rpath=rail["coordinates"]; feeder=rail.get("feeder") if mode=="transit" else None
            board=rpath[0];alight=rpath[-1];wt=params["taxiWaitMinutes"]
            matching=direct.get("walkService")
            if not matching or km(board,matching[0])>.002 or km(alight,matching[1])>.002:
                return unavailable("No connected access and egress paths have been prepared for these station positions.")
            access_mode={"park_ride":"parkAccess","bike_transit":"bikeAccess"}.get(mode)
            transfer_kind={"park_ride":"parkTransfer","bike_transit":"bikeTransfer"}.get(mode,"transfer")
            transfer_path=direct.get(transfer_kind,{}).get(profile)
            egress=direct.get("egress",{}).get(profile)
            if not egress or not transfer_path:
                return unavailable("A connected, water-screened station transfer or destination walk is unavailable for this profile.")
            if access_mode:
                pts=direct.get(access_mode)
                if not pts:return unavailable("No connected vehicle access path has been prepared for this station.")
                m="cycle" if mode=="bike_transit" else "car"
                leg(m,"access",by[o]["name"],rail["from"],pts,max(.5,length(pts)/(15 if m=="cycle" else 30)*60)+2,
                    0 if m=="cycle" else 2,vehicle=(jid+"-PARK") if m=="car" else None,source="OSM station approach",
                    parkingMinutes=2,parkingAvailability="assumed, facility and space unverified")
                transfer_start=pts[-1]
            else:
                wp=direct.get("access",{}).get(profile)
                buspath=feeder["coordinates"] if feeder else direct.get("zoneFeeder")
                if not wp or not buspath or km(wp[-1],buspath[0])>.003 or km(transfer_path[0],buspath[-1])>.003:
                    return unavailable("The feeder pickup or alighting point lacks a connected, water-screened pedestrian path.")
                stop=feeder["from"] if feeder else "Modelled local feeder stop"
                leg(profile,"access",by[o]["name"],stop,wp,length(wp)/(3.3 if step_free else 4.7)*60+1.4*(1-edits[o].get("crossing",0)),
                    source="OSM access path with stop-position connector",accessibility="unverified",accessEndpointOffsets=direct.get("accessOffsets",{}).get(profile))
                bus_wait=((feeder["headways"].get(p) or params["feederHeadway"])*(1.4 if p=="offpeak" else 1) if feeder else params["feederHeadway"])/edits[o].get("feeder_frequency",1)/2
                service="feeder-"+feeder["routeId"] if feeder else "zonal-feeder-"+o
                vid="BUS-"+jid
                minutes=feeder["minutes"] if feeder else max(.5,length(buspath)*2.5)
                source="scheduled proxy" if feeder else "modelled feeder on connected OSM roads"
                geometry=feeder["geometrySource"] if feeder else "OSM direction-filtered road path for a modelled feeder"
                leg("bus","passenger",stop,rail["from"],buspath,bus_wait+minutes*(1-.2*edits[o].get("bus_lane",0)),1,bus_wait,service,vid,
                    source=source,geometrySource=geometry,scheduleRange=feeder["dates"] if feeder else None,
                    schematic=bool(feeder and not geometry.startswith("GTFS feeder matched")))
                move(vid,"bus","in service",buspath,legs[-1]["startMinute"]+bus_wait,time,1,source)
                transfer_start=buspath[-1]
            if km(transfer_path[0],transfer_start)>.003 or km(transfer_path[-1],board)>.003:
                return unavailable("The station transfer no longer matches the current service position.")
            rail_wait=(rail["headways"].get(p) or params["railHeadway"])/edits[o].get("rail_frequency",1)/2
            transfer=length(transfer_path)*60/(3.3 if step_free else 4.7)+(2.5 if step_free and not edits[o].get("step_free") else 1)
            vid="TRAIN-"+jid
            # Keep station transfer time attached to the boarding leg for four-leg journeys.
            leg("rail","passenger",rail["from"],rail["to"],connect([transfer_path,rpath]),rail_wait+transfer+rail["minutes"],
                1.2+.1*rail["km"],rail_wait+transfer,rail["routeId"],vid,source="scheduled proxy",scheduleRange=rail["dates"],
                transferWalkMinutes=round(transfer,3),transferCoordinates=transfer_path,
                transferGeometrySource="OSM pedestrian network with station-position connectors" if len(transfer_path)>2 else "estimated station connector",
                transferEndpointOffsets=direct.get(transfer_kind+"Offsets",{}).get(profile),geometrySource=rail["geometrySource"],stationAccess=rail.get("endpointAccessibility",["unknown","unknown"]))
            move(vid,"rail","in service",rpath,legs[-1]["startMinute"]+rail_wait+transfer,time,1,"scheduled proxy")
            if km(alight,egress[0])>.003:
                pts=direct.get("zoneEgress")
                exit_walk=direct.get("stationExit",{}).get(profile)
                if not pts or not exit_walk or km(pts[-1],egress[0])>.003 or km(exit_walk[0],alight)>.003 or km(exit_walk[-1],pts[0])>.003:
                    return unavailable("A connected destination feeder or station-exit walk is unavailable for this profile.")
                leg(profile,"stationExit",rail["to"],"Modelled station feeder stop",exit_walk,max(.3,length(exit_walk)/(3.3 if step_free else 4.7)*60),
                    source="OSM station exit with platform connector",accessibility="unknown")
                wait=params["feederHeadway"]/edits[d].get("feeder_frequency",1)/2;vid="BUS2-"+jid
                leg("bus","passenger","Modelled station feeder stop","Egress stop",pts,wait+max(.5,length(pts)*2.5),.8,wait,"zonal-feeder-"+d,vid,
                    source="modelled egress feeder on connected OSM roads")
                move(vid,"bus","in service",pts,legs[-1]["startMinute"]+wait,time,1,"modelled egress feeder on connected OSM roads")
            wp=egress
            leg("wheelchair" if step_free else "walk","egress",legs[-1]["to"],direct.get("egressDestination",by[d]["name"]),wp,max(.4,length(wp)/(3.3 if step_free else 4.7)*60),
                source="estimated egress connector" if not direct.get("egress") else "OSM egress path with station-position connector",
                accessEndpointOffsets=direct.get("egressOffsets",{}).get(profile),destinationOsmNode=direct.get("egressOsmNode"),accessibility="unknown")
    elif mode=="freight" and road:
        vid="GOODS-"+jid
        leg("van","delivery",by[o]["name"],by[d]["name"],road,record["roadKm"]/36*60+8,vehicle=vid,loadingMinutes=8)
        move(vid,"van","delivery and loading",road,start,time,0,tonnes=.65,loadingMinutes=8)
    elif c and road:
        vid=({"car":"CAR","motorcycle":"MOTO","taxi":"TAXI","bus":"BUS"}[kind]+"-"+o+"-"+d+"-"+p)
        role={"car":"driver","car_passenger":"passenger","motorcycle":"rider","pillion":"pillion","taxi":"passenger","bus":"passenger"}[mode]
        occ=2 if kind in ("car","motorcycle") else 1
        if kind=="taxi":
            # The empty share is a distance ratio. Use the same length convention as the regional fleet counts.
            back=connect([lmap[l]["coordinates"] for l in record.get("returnPath",[])])
            if o==d and record.get("returnPath"):back=lmap[record["returnPath"][0]].get("reverseCoordinates") or []
            empty=min(1,record["taxiEmptyRatio"]*length(road)/max(.001,2*length(back))) if back else 0
            ap=cut(back,1-empty,1) if empty else [road[0],road[0]];wait=c["wait"]
            move(vid,"taxi","empty approach",ap,start,start+wait,0)
            leg(kind,role,by[o]["name"],by[d]["name"],road,c["minutes"],c["costRM"],wait,vehicle=vid)
            move(vid,"taxi","occupied",road,start+wait,time,1)
            rp=cut(back,0,empty) if empty else [road[-1],road[-1]];move(vid,"taxi","empty reposition",rp,time,time+max(.1,length(rp)*2),0)
        else:
            leg(kind,role,by[o]["name"],by[d]["name"],road,c["minutes"],c["costRM"],c["wait"],"zonal-bus-"+o if kind=="bus" else None,vid)
            move(vid,kind,"occupied",road,start+c["wait"],time,occ)
    else:reason="No usable road path"
    return {"id":jid,"origin":o,"destination":d,"mode":mode,"period":p,"serviceDate":s["serviceDate"],"feasible":reason is None,
        "reason":reason,"stepFree":step_free,"stepFreeVerified":False,"startMinute":start,"endMinute":round(time,5),"legs":legs,"vehicles":vehicles,
        "minutes":round(time-start,3),"costRM":round(sum(v["costRM"] for v in legs),2),"boardings":sum(v["mode"] in ("rail","bus") for v in legs),
        "personJourneys":0 if mode=="freight" or reason else 1,"weight":1,"units":"representative unweighted itinerary","source":"regional model",
        "uncertainty":"Access, parking and transfer times are estimates. Scheduled transit is a publisher snapshot. Junction and lift operation unverified."}
