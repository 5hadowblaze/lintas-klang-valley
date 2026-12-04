"""Export, run and read MATSim QSim road vehicles for one deterministic regional demand draw."""
import argparse, gzip, hashlib, json, math, os, random, subprocess, sys, xml.etree.ElementTree as E
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model import simulate
from model.config import PERIODS
from model.engine import solved,scenario_key

def save(root,file,dtype):
    file.write_bytes(b'<?xml version="1.0" encoding="utf-8"?>\n'+dtype.encode()+b'\n'+E.tostring(root,encoding="utf-8"))

def build(s,folder,rate):
    result=simulate(s);s,key=scenario_key(s);ctx,assigned=solved(key)
    folder.mkdir(parents=True,exist_ok=True)
    if (folder/"output").exists():raise FileExistsError("Choose a fresh run directory")
    net=E.Element("network");ns=E.SubElement(net,"nodes");es=E.SubElement(net,"links",capperiod="01:00:00")
    for z in ctx[0]:
        x=6378137*math.radians(z["lon"]);y=6378137*math.log(math.tan(math.pi/4+math.radians(z["lat"])/2))
        E.SubElement(ns,"node",id=z["id"],x=str(x),y=str(y));E.SubElement(ns,"node",id=z["id"]+"-home",x=str(x+160),y=str(y+90));E.SubElement(ns,"node",id=z["id"]+"-local",x=str(x+1050),y=str(y+800))
    for z in ctx[0]:
        a=z["id"];b=a+"-home"
        for f,t,label in ((b,a,"out"),(a,b,"in"),(a+"-local",b,"local-in")):
            E.SubElement(es,"link",id=a+"-home-"+label,attrib={"from":f,"to":t,"length":"200","freespeed":"8",
                "capacity":str(max(100000,z["population"]*.35)),"permlanes":"20","modes":"car"})
    for l in result["links"]:
        if l["periods"]["am"]["speedKph"]==0:continue
        lane=max(ctx[4][l["origin"]].get("bus_lane",0),ctx[4][l["destination"]].get("bus_lane",0))
        E.SubElement(es,"link",id=l["id"],attrib={"from":l["origin"],"to":(l["destination"]+"-local" if l["destination"]==l["origin"] else l["destination"]),"length":str(l["km"]*1000),
            "freespeed":str(l["freeKph"]/3.6),"capacity":str(l["capacityPerHour"]*(1-.24*lane)),
            "permlanes":str(max(1,l["capacityPerHour"]/1800)),"modes":"car"})
    save(net,folder/"network.xml",'<!DOCTYPE network SYSTEM "http://www.matsim.org/files/dtd/network_v2.dtd">')
    vehicle_types={"car":(1.,4.4,35),"motorcycle":(.45,2.2,30),"taxi":(1.,4.5,35),"emptyTaxi":(1.,4.5,35),
                   "van":(1.2,5.5,28),"lorry":(2.4,12.,22),"bus":(2.3,11.8,25)}
    fleet=E.Element("vehicleDefinitions",{"xmlns":"http://www.matsim.org/files/dtd","xmlns:xsi":"http://www.w3.org/2001/XMLSchema-instance",
        "xsi:schemaLocation":"http://www.matsim.org/files/dtd http://www.matsim.org/files/dtd/vehicleDefinitions_v2.0.xsd"})
    for typ,(pcu,length,velocity) in vehicle_types.items():
        v=E.SubElement(fleet,"vehicleType",id=typ);E.SubElement(v,"length",meter=str(length));E.SubElement(v,"maximumVelocity",meterPerSecond=str(velocity));E.SubElement(v,"passengerCarEquivalents",pce=str(pcu));E.SubElement(v,"networkMode",networkMode="car")
    save(fleet,folder/"vehicles.xml","")
    population=E.Element("population");classes={};exact=Counter();sampled=Counter()
    for p,(records,flows,riders,freight,times,buses) in assigned.items():
        requests=[(o,d,m,n) for (o,d),r in records.items() for m,n in r["vehicle"].items() if m!="emptyTaxi"]
        requests.extend((d,o,"emptyTaxi",r["emptyTaxiKm"]/r["returnKm"]) for (o,d),r in records.items() if r["returnKm"]>0)
        requests.extend((o,d,m,n) for o,d,m,n,_ in freight)
        requests.extend((l["origin"],l["destination"],"bus",buses[l["id"]]*PERIODS[p][0]) for l in result["links"])
        for o,d,m,n in requests:
            exact[m]+=n
            stratum=f"{s['seed']}:{p}:{o}:{d}:{m}"
            expansion_rng=random.Random(stratum)
            for index in range(int(n*rate)+(expansion_rng.random()<n*rate%1)):
                stable_key=f"{stratum}:{index}";rng=random.Random(stable_key)
                # Systematic period stratification preserves every simulated time interval.
                if p=="am":minute=rng.uniform(420,600)
                elif p=="pm":minute=rng.uniform(960,1140)
                else:
                    slot=rng.random()*1080
                    minute=slot if slot<420 else (slot+180 if slot<780 else slot+360)
                pid="v"+hashlib.sha256(stable_key.encode()).hexdigest()[:14];person=E.SubElement(population,"person",id=pid)
                attrs=E.SubElement(person,"attributes");E.SubElement(attrs,"attribute",name="vehicleTypes",attrib={"class":"org.matsim.vehicles.PersonVehicleTypes"}).text=json.dumps({"car":m})
                plan=E.SubElement(person,"plan",selected="yes")
                E.SubElement(plan,"activity",type="origin",link=o+"-home-out",end_time=str(round(minute*60)))
                E.SubElement(plan,"leg",mode="car")
                E.SubElement(plan,"activity",type="destination",link=d+("-home-local-in" if o==d else "-home-in"))
                classes[pid]={"vehicleClass":m,"origin":o,"destination":d,"period":p,"departureMinute":round(minute,3)};sampled[m]+=1
    save(population,folder/"plans.xml",'<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">')
    cfg=E.Element("config")
    def mod(root,name,params,tag="module"):
        m=E.SubElement(root,tag,attrib={("name" if tag=="module" else "type"):name})
        for k,v in params.items():E.SubElement(m,"param",name=k,value=str(v))
        return m
    mod(cfg,"global",{"coordinateSystem":"EPSG:3857","randomSeed":s["seed"],"numberOfThreads":1})
    mod(cfg,"controller",{"outputDirectory":"output","lastIteration":0,"writeEventsInterval":1,"createGraphs":"false"})
    mod(cfg,"network",{"inputNetworkFile":"network.xml"});mod(cfg,"plans",{"inputPlansFile":"plans.xml"})
    mod(cfg,"vehicles",{"vehiclesFile":"vehicles.xml"})
    mod(cfg,"qsim",{"vehiclesSource":"modeVehicleTypesFromVehiclesData","startTime":"00:00:00","endTime":"72:00:00","flowCapacityFactor":rate,"storageCapacityFactor":max(.01,rate),"numberOfThreads":1})
    score=mod(cfg,"scoring",{});group=mod(score,"scoringParameters",{},"parameterset")
    for m in ("car","pt","walk","bike","ride","other"):mod(group,"modeParams",{"mode":m},"parameterset")
    for name in ("origin","destination"):mod(group,"activityParams",{"activityType":name,"typicalDuration":"08:00:00"},"parameterset")
    save(cfg,folder/"config.xml",'<!DOCTYPE config SYSTEM "http://www.matsim.org/files/dtd/config_v2.dtd">')
    meta={"runId":result["runId"],"modelDigest":result["provenance"]["dataDigest"],"engine":"MATSim 2025.0 QSim","seed":s["seed"],"samplingRate":rate,"weight":1/rate,
        "vehicles":classes,"expandedDemand":dict(exact),"sampleCounts":dict(sampled),"scenario":s,
        "pcuByClass":{k:v[0] for k,v in vehicle_types.items()},"limitations":"All classes share road capacity through class-specific PCU, maximum speed and length. Local trips use one representative street path per zone. Published service supply and door-to-door passenger choices remain in independent GTFS and regional products."}
    (folder/"draw.json").write_text(json.dumps(meta,separators=(",",":")));return meta

def extract(folder,output):
    meta=json.loads((folder/"draw.json").read_text());classes=meta.pop("vehicles");eventfile=folder/"output/output_events.xml.gz"
    if not eventfile.exists():raise FileNotFoundError(eventfile)
    enters={};links=defaultdict(Counter);tracked=defaultdict(list);arrivals=0;stuck=0;records=0;elapsed=0;last_arrival=0
    sample_ids=set()
    # Keep the first cross-zone road movement of each class and period for inspectable replay.
    strata=set()
    for vid,c in classes.items():
        key=(c["vehicleClass"],c["period"])
        if c["origin"]!=c["destination"] and (key not in strata or 465<=c["departureMinute"]<495):
            strata.add(key);sample_ids.add(vid)
    with gzip.open(eventfile,"rb") as stream:
        for _,node in E.iterparse(stream,events=("end",)):
            if node.tag!="event":continue
            a=node.attrib;typ=a["type"];t=float(a["time"]);vid=a.get("vehicle","");lid=a.get("link","")
            if typ in ("entered link","vehicle enters traffic"):enters[vid]=(lid,t)
            elif typ in ("left link","vehicle leaves traffic") and vid in enters:
                prev,start=enters.pop(vid);c=classes.get(vid)
                if c and prev==lid and "--" in lid:
                    minute=start/60;p="am" if 420<=minute<600 else ("pm" if 960<=minute<1140 else "offpeak")
                    row=links[(lid,p,c["vehicleClass"])];row["vehicles"]+=1;row["seconds"]+=t-start;records+=1;elapsed+=t-start
                    if vid in sample_ids:tracked[vid].append({"linkId":lid,"startMinute":round(start/60,5),"endMinute":round(t/60,5)})
            elif typ=="arrival" and a.get("person") in classes:arrivals+=1;last_arrival=max(last_arrival,t)
            elif typ=="stuckAndAbort" and a.get("person") in classes:stuck+=1
            node.clear()
    report={**meta,"inputPlans":len(classes),"arrivals":arrivals,"stuck":stuck,"linkTraversals":records,
        "lastArrivalMinute":round(last_arrival/60,3),"meanLinkSeconds":round(elapsed/max(1,records),3),"notes":"Event-derived link entry period; arithmetic mean at sample size shown.",
        "links":[{"linkId":k,"period":p,"vehicleClass":v,"sampleCount":r["vehicles"],"expandedVehiclesPerHour":round(r["vehicles"]*meta["weight"]/PERIODS[p][0],4),
            "meanSeconds":round(r["seconds"]/r["vehicles"],4)} for (k,p,v),r in sorted(links.items())],
        "vehicleSegments":[{"id":v,**classes[v],"segments":segs} for v,segs in tracked.items()],
        "eventsSHA256":hashlib.sha256(eventfile.read_bytes()).hexdigest()}
    output.write_text(json.dumps(report,separators=(",",":")));print({k:report[k] for k in ("runId","inputPlans","arrivals","stuck","linkTraversals")})
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--scenario",type=Path);p.add_argument("--work",required=True,type=Path)
    p.add_argument("--jar",required=True,type=Path);p.add_argument("--java",default="java");p.add_argument("--rate",type=float,default=.0005)
    p.add_argument("--output",required=True,type=Path);args=p.parse_args();folder=args.work.resolve()
    if not 0<args.rate<=1:raise ValueError("sampling rate must be in (0,1]")
    build(json.loads(args.scenario.read_text()) if args.scenario else None,folder,args.rate)
    with (folder/"console.log").open("w") as f:
        run=subprocess.run([args.java,"-Xmx1200m","-cp",str(args.jar.resolve()),"org.matsim.core.controler.Controler","config.xml"],cwd=folder,stdout=f,stderr=subprocess.STDOUT)
    if run.returncode:raise RuntimeError(f"MATSim exited {run.returncode}. Details in {folder/'console.log'}")
    extract(folder,args.output)
