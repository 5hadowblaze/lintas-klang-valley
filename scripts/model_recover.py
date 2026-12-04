"""Replan missed native boardings, retaining completed transit stages and fixed service supply."""
import gzip,json,math,random
import xml.etree.ElementTree as E
from .model_matsim import save
from .model_native_transit import clock
from model.geography import km,nearest,list_zones

def missed(path):
    waiting={};failed={}
    with gzip.open(path,"rb") as f:
        for _,e in E.iterparse(f):
            if e.tag!="event":continue
            a=e.attrib;pid=a.get("person","")
            if pid.startswith("ptp-"):
                if a["type"]=="waitingForPt":waiting[pid]=(float(a["time"]),a["atStop"],a["destinationStop"])
                elif a["type"]=="stuckAndAbort" and pid in waiting:failed[pid]=waiting[pid]
            e.clear()
    return failed

def lonlat(x,y):
    return [math.degrees(x/6378137),math.degrees(2*math.atan(math.exp(y/6378137))-math.pi/2)]

def recover(folder,attempt):
    output=folder/"output";failed=missed(output/"output_events.xml.gz")
    if not failed:return []
    zones=list_zones();draw=json.loads((folder/"draw.json").read_text())
    root=E.parse(gzip.open(output/"output_plans.xml.gz","rb")).getroot()
    drivers=[];changed=[];superseded=set()
    for person in root.findall("person"):
        pid=person.attrib["id"]
        if pid not in failed:continue
        when,stop,intended=failed[pid]
        plan=next(p for p in person.findall("plan") if p.get("selected")=="yes")
        elements=list(plan);final=plan.findall("activity")[-1]
        missed_legs=[]
        for j,l in enumerate(elements):
            if l.tag=="leg" and l.get("mode")=="pt":
                rt=l.find("route")
                if rt is None or not rt.text:continue
                meta=json.loads(rt.text)
                if meta.get("accessFacilityId")==stop and meta.get("egressFacilityId")==intended:missed_legs.append(j)
        if not missed_legs:continue
        at=missed_legs[-1];origin=elements[at-1]
        if origin.tag!="activity":continue
        pt=lonlat(float(origin.get("x")),float(origin.get("y")));dest=lonlat(float(final.get("x")),float(final.get("y")))
        distance=km(pt,dest)*1.26
        rng=random.Random("missed:"+pid);income=rng.choices(["low","middle","high"],weights=[.4,.4,.2])[0]
        patience={"low":35,"middle":25,"high":20}[income]
        fare=3.5+1.25*distance
        if distance<=2.2:mode="walk"
        elif fare<={"low":18,"middle":35,"high":70}[income]:mode="ride"
        else:mode="deferred"
        if mode=="walk":minutes=max(.2,distance/4.7*60)
        elif mode=="ride":minutes=7+distance/32*60
        else:minutes=.1
        for e in elements[at:]:plan.remove(e)
        origin.attrib["type"]="recovery wait";origin.attrib.pop("max_dur",None);origin.attrib["end_time"]=clock(when+patience*60)
        # Preserve the actual reached station. A foregone destination is represented by a named terminal activity.
        leg=E.SubElement(plan,"leg",mode="ride" if mode=="ride" else "walk",trav_time=clock(minutes*60))
        endpoint=final if mode!="deferred" else origin
        E.SubElement(leg,"route",type="generic",start_link=origin.get("link"),end_link=endpoint.get("link"),
            trav_time=clock(minutes*60),distance=str(round(distance*1000,2) if mode!="deferred" else 0))
        E.SubElement(plan,"activity",type="destination" if mode!="deferred" else "unserved",link=endpoint.get("link"),x=endpoint.get("x"),y=endpoint.get("y"))
        for old_id,old in list(draw["vehicles"].items()):
            if old.get("linkedPassenger")==pid:
                superseded.add(old_id);draw["vehicles"].pop(old_id)
                draw["sampleCounts"]["taxi"]-=1;draw["expandedDemand"]["taxi"]-=draw["weight"]
        driver_id=None
        if mode=="ride":
            driver_id="rf-"+pid+"-"+str(attempt)
            o=nearest(pt,zones);d=nearest(dest,zones);dep=when+patience*60+420
            driver=E.Element("person",id=driver_id);attrs=E.SubElement(driver,"attributes")
            E.SubElement(attrs,"attribute",name="vehicleTypes",attrib={"class":"org.matsim.vehicles.PersonVehicleTypes"}).text='{"car":"taxi"}'
            dp=E.SubElement(driver,"plan",selected="yes");E.SubElement(dp,"activity",type="origin",link=o+"-home-out",end_time=clock(dep))
            E.SubElement(dp,"leg",mode="car");E.SubElement(dp,"activity",type="destination",link=d+("-home-local-in" if o==d else "-home-in"))
            drivers.append(driver)
            draw["vehicles"][driver_id]={"vehicleClass":"taxi","origin":o,"destination":d,"period":"am" if 420<=dep/60<600 else ("pm" if 960<=dep/60<1140 else "offpeak"),
                "departureMinute":round(dep/60,3),"linkedPassenger":pid,"purpose":"fallback pickup after missed transit"}
        changed.append({"personId":pid,"atStop":stop,"intendedAlight":intended,"waitStartMinute":round(when/60,3),"waitLimitMinutes":patience,
            "mode":mode,"distanceKm":round(distance,3) if mode!="deferred" else 0,"estimatedFareRM":round(fare,2) if mode=="ride" else 0,
            "driverVehicleId":driver_id,"incomeAssumption":income,"attempt":attempt})
    if not changed:return []
    for old in root.findall("person"):
        if old.get("id") in superseded:root.remove(old)
    root.extend(drivers);draw["sampleCounts"]["taxi"]+=len(drivers);draw["expandedDemand"]["taxi"]+=len(drivers)*draw["weight"]
    (folder/"draw.json").write_text(json.dumps(draw,separators=(",",":")))
    cfg=E.parse(folder/"config.xml").getroot();sc=next(m for m in cfg.findall("module") if m.get("name")=="scoring").find("parameterset")
    known={el.get("value") for el in sc.iter("param") if el.get("name")=="activityType"}
    for kind in ("recovery wait","unserved"):
        if kind in known:continue
        group=E.SubElement(sc,"parameterset",type="activityParams")
        E.SubElement(group,"param",name="activityType",value=kind);E.SubElement(group,"param",name="typicalDuration",value="00:30:00")
    archive=folder/f"attempt-{attempt}";archive.mkdir()
    for name in ("output","plans.xml","config.xml","console.log"):(folder/name).rename(archive/name)
    save(root,folder/"plans.xml",'<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">')
    save(cfg,folder/"config.xml",'<!DOCTYPE config SYSTEM "http://www.matsim.org/files/dtd/config_v2.dtd">')
    (archive/"recovery.json").write_text(json.dumps(changed,separators=(",",":")))
    return changed
