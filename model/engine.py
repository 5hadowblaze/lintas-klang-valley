"""Deterministic regional demand and congested assignment. No synthetic live positions."""
import hashlib
import json
import math
from collections import Counter, defaultdict
from functools import lru_cache
from .products import match as matching_products
from .config import MODES, PARAMS, PERIODS, ROOT, validate
from .demand import interventions, mode_costs, mode_distribution, timetable, tour_matrix
from .geography import data_dir, km, length, list_zones, make_links, read_json, shortest

@lru_cache(maxsize=1)
def inputs():
    zs=list_zones()
    links=make_links(zs)
    rail=read_json(ROOT/"model/derived/transit.json",{})
    for key,matched in read_json(ROOT/"model/derived/feeder-matches.json",{}).items():
        if key in rail and "feeder" in rail[key]:rail[key]["feeder"].update(matched)
    airport=read_json(ROOT/"model/derived/airport.json",{})
    for od,row in airport.items():
        if "KLIA-T1" not in od and (od not in rail or row["minutes"]<rail[od]["minutes"]):rail[od]=row
    active=read_json(ROOT/"model/derived/active.json",{})
    return zs,links,rail,active

def effective(s):
    zs,links,rail,active=inputs()
    edits=interventions(s,zs)
    rail=rail.copy()
    for e in s["edits"]:
        if e.get("effectiveYear",2025)>s["year"] or e["type"] not in ("rail_extension","new_station","feeder_route") or e.get("value",1)<=0:continue
        geom=e.get("geometry",{})
        from .geography import nearest, length
        if e["type"]=="feeder_route":
            if geom.get("type")!="LineString":continue
            points=geom["coordinates"];zid=nearest(points[0],zs)
            for od,row in list(rail.items()):
                if od.split("--")[0]!=zid or km(points[-1],row["coordinates"][0])>5:continue
                coords=[*points,row["coordinates"][0]];dist=length(coords)
                rail[od]={**row,"feeder":{"routeId":"proposed-feeder","name":"Proposed feeder","from":"New pickup stop","to":row["from"],
                    "coordinates":coords,"minutes":dist*2.5+1,"headways":dict.fromkeys(PERIODS,12),"dates":[str(s["year"]),"scenario"],
                    "geometrySource":"user-drawn feeder alignment"},"originAccessKm":.3}
            continue
        if geom.get("type")=="LineString":coords=geom["coordinates"]
        elif e["type"]=="new_station":
            if geom.get("type")=="Point":start=geom["coordinates"]
            else:
                target=next((z for z in zs if z["id"]==e.get("zoneId")),None)
                if not target:continue
                start=[target["lon"],target["lat"]]
            o=nearest(start,zs)
            candidates=[v for k,v in rail.items() if k.split("--")[1]!=o and k.split("--")[0]==o]
            if not candidates: candidates=[v for k,v in rail.items() if k.split("--")[1]!=o]
            if not candidates:continue
            end=min((r["coordinates"][-1] for r in candidates if nearest(r["coordinates"][-1],zs)!=o),key=lambda p:km(p,start),default=None)
            if not end:continue
            coords=[start,end]
        else:continue
        o=nearest(coords[0],zs);d=nearest(coords[-1],zs)
        if o==d:continue
        for a,b,points in ((o,d,coords),(d,o,coords[::-1])):
            src=next(z for z in zs if z["id"]==a);dst=next(z for z in zs if z["id"]==b)
            rail[f"{a}--{b}"]={"routeId":"scenario-extension","name":"Proposed rail extension","from":"Proposed boarding stop",
                "to":"Proposed alighting stop","coordinates":points,"km":length(points),"minutes":length(points)*1.55,
                "headways":dict.fromkeys(PERIODS,10),"dates":[str(s["year"]),"scenario"],"geometrySource":"user-drawn hypothetical alignment",
                "originAccessKm":km(points[0],[src["lon"],src["lat"]]),"destinationAccessKm":km(points[-1],[dst["lon"],dst["lat"]])}
    sensitivity={"low":{"destinationDecayKm":9.0,"taxiWaitMinutes":5,"taxiEmptyRatio":.22},
                 "central":{},"high":{"destinationDecayKm":17.0,"taxiWaitMinutes":10,"taxiEmptyRatio":.50}}
    return zs,links,rail,active,edits,{**PARAMS,**sensitivity[s.get("assumption","central")],**s.get("parameters",{})}

def corridor_supply(links,period,edits,params,s):
    closed={e.get("linkId") for e in s["edits"] if e["type"]=="close_road" and e.get("value",1)>0 and e.get("effectiveYear",2025)<=s["year"]}
    free={}; caps={}; buses={}
    for e in links:
        k=e["id"];o=e["origin"];d=e["destination"]
        free[k]=math.inf if k in closed else e["km"]/e["freeKph"]*60
        lane=max(edits[o].get("bus_lane",0),edits[d].get("bus_lane",0))
        caps[k]=e["capacityPerHour"]*(1-.24*lane)
        buses[k]=0 if k in closed else 60/timetable(params,edits[o],period,"feeder")*(5 if o==d else 2.5)
    return free,caps,buses

def freight_rows(zones,period,params):
    f=PERIODS[period][1];total=sum(z["population"] for z in zones)*params["freightTonnesPerResident"]*f
    patterns=[("klang","shah-alam","lorry",.19),("klang","kajang","lorry",.18),
              ("klang","kuala-langat","lorry",.12),("sepang","kuala-lumpur","van",.10)]
    patterns.extend(("shah-alam",z["id"],"van",.41*z["population"]/sum(v["population"] for v in zones)) for z in zones)
    for o,d,veh,share in patterns:
        tonnes=total*share
        yield o,d,veh,tonnes/(8 if veh=="lorry" else .65),tonnes

def solve_period(period,s,context,tours):
    zones,links,rails,active,edits,params=context
    ids=[z["id"] for z in zones];zmap={z["id"]:z for z in zones};lookup={e["id"]:e for e in links}
    from .micromobility import available as available_micro
    micro_routes=available_micro(s)
    factors=defaultdict(dict)
    for factor in s.get("odModeFactors",[]):
        if factor["period"]==period:factors[factor["origin"],factor["destination"]][factor["mode"]]=factor["factor"]
    hours,day_frac,_=PERIODS[period]; free,caps,buses=corridor_supply(links,period,edits,params,s)
    times=free.copy()
    overrides={}
    for row in s.get("odOverrides",[]):
        if row["period"]==period:
            key=row["origin"],row["destination"],row["mode"]
            overrides[key]=overrides.get(key,0)+row["trips"]
    gateways=read_json(ROOT/"model/gateways.json",[])
    gateway_load=Counter()
    for group in gateways:
        gateway_load[group["entry"],group["exit"]]+=sum(z["population"] for z in zones)*day_frac*group["shareOfResidents"]
    fw={"am":.78,"pm":.5-.28*.22/.24,"offpeak":.5}[period]
    for it in range(params["routeIterations"]):
        paths=shortest(ids,links,times);flows=defaultdict(Counter); riders=Counter(); records={}
        for lid,n in buses.items():flows[lid]["bus"]=n*hours
        for o in ids:
            local_taxi=next((row for row in s.get("taxiByZonePeriod",[]) if row["period"]==period and row["zone"]==o),{})
            taxi_params={**params,**{k:v for k,v in local_taxi.items() if k in ("taxiWaitMinutes","taxiEmptyRatio")}}
            for d in ids:
                path=paths[o,d]; k=f"{o}--{d}"
                rd=sum(lookup[i]["km"] for i in path)
                t=sum(times[i] for i in path) if path else math.inf
                activekm=active.get(k,{}).get("km") or (km([zmap[o]["lon"],zmap[o]["lat"]],[zmap[d]["lon"],zmap[d]["lat"]])*1.25 if o!=d else 1.65)
                rail=rails.get(k)
                costs=mode_costs(o,d,period,max(.2,rd),t,activekm,rail,edits,taxi_params,active.get(k,{}))
                micro=micro_routes.get((o,d))
                if micro:
                    costs["micromobility"]={"minutes":micro["minutes"],"costRM":micro["costRM"],"km":micro["km"],"boardings":0,
                        "wait":micro["headwayMinutes"]/2,"walkMinutes":micro["accessMinutes"],"cycleMinutes":0,"busKm":0,"railKm":0}
                if not costs:continue
                n=2*day_frac*(fw*tours[o,d]+(1-fw)*tours[d,o])+gateway_load[o,d]
                local_params=dict(params)
                for name,field in (("carAvailability","householdCarPct"),("motorcycleAvailability","householdMotorcyclePct")):
                    if name not in s.get("parameters",{}) and zmap[o].get(field) is not None:
                        local_params[name]=zmap[o][field]/100
                dist=mode_distribution(costs,local_params,factors[o,d]);nums=Counter()
                for prob,choice in dist.values():
                    for mode,frac in choice.items():nums[mode]+=n*prob*frac
                for mode in MODES:
                    if (o,d,mode) in overrides:
                        if mode not in costs and overrides[o,d,mode]>0:
                            raise ValueError(f"Imported {mode} is infeasible on {o} to {d} in {period}")
                        nums[mode]=overrides[o,d,mode]
                veh={"car":nums["car"]/params["carOccupancy"],"motorcycle":nums["motorcycle"]/params["motorcycleOccupancy"],
                     "taxi":nums["taxi"],"emptyTaxi":nums["taxi"]*taxi_params["taxiEmptyRatio"]*(1-.35*edits[o].get("taxi_pickup",0))}
                return_path=paths[d,o]
                back_km=sum(lookup[lid]["km"] for lid in return_path)
                if o==d and return_path:back_km=length(lookup[return_path[0]].get("reverseCoordinates") or [])
                # Empty approaches approach the pickup from downstream and reposition away from the drop-off.
                # Weight a reverse flow by equivalent vehicle-km; distinct movement counts are tracked separately.
                empty_km=veh["emptyTaxi"]*rd
                if back_km>0:
                    for lid in return_path:flows[lid]["emptyTaxi"]+=empty_km/(lookup[lid]["km"] if o==d else back_km)
                for lid in path:
                    flows[lid].update({m:n for m,n in veh.items() if m!="emptyTaxi"})
                    riders[lid]+=sum(nums[m] for m in ("car","motorcycle","taxi","bus"))
                records[o,d]={"costs":costs,"numbers":nums,"distribution":dist,"path":path,"roadKm":rd,"total":n,
                              "vehicle":veh,"activeKm":activekm,"returnPath":return_path,"returnKm":back_km,"emptyTaxiKm":empty_km,"gatewayDemand":gateway_load[o,d],"micromobility":micro,"taxiEmptyRatio":taxi_params["taxiEmptyRatio"]*(1-.35*edits[o].get("taxi_pickup",0))}
        freight=list(freight_rows(zones,period,params))
        for o,d,vehicle,n,tonnes in freight:
            for lid in paths[o,d]:flows[lid][vehicle]+=n
        pcu={"car":1,"motorcycle":.45,"taxi":1,"emptyTaxi":1,"bus":2.3,"lorry":2.4,"van":1.2}
        new={lid:(ft*(1+.15*min(3.0,sum(pcu[c]*v for c,v in flows[lid].items())/hours/caps[lid])**4)) for lid,ft in free.items()}
        if it<params["routeIterations"]-1:
            times={lid:(t*.55+new[lid]*.45) for lid,t in times.items()}
    return records,flows,riders,freight,times,buses

def accum(t,mode,c,n):
    t["personJourneys"]+=n;t["passengerKm"]+=c["km"]*n;t["passengerMinutes"]+=c["minutes"]*n
    t["passengerCostRM"]+=c["costRM"]*n;t["transitBoardings"]+=n*c["boardings"]
    t["transferBoardings"]+=n*max(0,c["boardings"]-1)
    t["walkingMinutes"]+=c["walkMinutes"]*n;t["cyclingMinutes"]+=c["cycleMinutes"]*n
    t["waitingMinutes"]+=c["wait"]*n
    if mode in ("transit","bike_transit"):t["railJourneys"]+=n
    if mode in ("transit","bus","bike_transit"):t["transitJourneys"]+=n
    if mode=="taxi":t["taxiPickups"]+=n

def finish(t):
    t=dict(t);n=t.get("personJourneys",0);t["meanMinutes"]=t.get("passengerMinutes",0)/max(1,n)
    t["meanCostRM"]=t.get("passengerCostRM",0)/max(1,n)
    return {k:round(v,4) for k,v in t.items()}

def growth(zones,access,baseline_access,edits,params,years=(2025,2030,2035)):
    result=[]; p0=sum(z["population"] for z in zones)
    for year in years:
        dt=year-2025;goal=p0*(1+params["annualPopulationGrowth"])**dt
        for case in ("baseline","transport","rezoning","both"):
            for response,factor in (("low",.5),("central",1),("high",1.5)):
                desired=[];caps=[]
                for z in zones:
                    k=z["id"];a0=baseline_access[k];a=access[k] if case in ("both","transport") else a0
                    rez=edits[k].get("rezoning",0) if case in ("both","rezoning") else 0
                    # Housing supply capacity is an explicit scenario assumption; yearly baseline stock grows in all cases.
                    cap=z["population"]*(1+params["annualPopulationGrowth"])**dt*(1+.045+rez*factor*dt/10)
                    score=(a-a0)/max(10000,a0) if a0 else 0
                    attraction=z["population"]*(1+max(-.15,min(.3,.16*score*factor*dt/10))+.16*rez*factor*dt/10)
                    desired.append(attraction);caps.append(cap)
                weight=sum(desired);pop=[min(c,goal*w/weight) for c,w in zip(caps,desired)]
                for _ in range(len(zones)+1):
                    gap=goal-sum(pop);available=[i for i in range(len(zones)) if pop[i]+1e-5<caps[i]]
                    if gap<1e-6 or not available:break
                    w=sum(desired[i] for i in available)
                    for i in available:pop[i]=min(caps[i],pop[i]+gap*desired[i]/w)
                for i,z in enumerate(zones):
                    result.append({"year":year,"case":case,"assumption":response,"zone":z["id"],"population":round(pop[i],3),
                        "jobs":round(z["jobs"]*(1+params["annualJobGrowth"])**dt,3),
                        "occupiedDwellings":round(pop[i]/params["peoplePerDwelling"],3),
                        "dwellingCapacity":round(caps[i]/params["peoplePerDwelling"],3),
                        "residentsPerKm2":round(pop[i]/z["areaKm2"],3) if z.get("areaKm2") else None,
                        "jobs45":access[z["id"]] if case in ("transport","both") else baseline_access[z["id"]]})
    return result

@lru_cache(maxsize=6)
def solved(raw):
    s=json.loads(raw);context=effective(s)
    if controls:=s.get("landUseControls"):
        zones_by_id={v["zone"]:v for v in controls["zones"]}
        zoned=[{**z,"population":zones_by_id[z["id"]]["population"],"jobs":zones_by_id[z["id"]]["jobs"],
            "households":zones_by_id[z["id"]]["households"],"projectedYear":s["year"],"landUseRunId":controls["runId"]} for z in context[0]]
        context=(zoned,*context[1:])
    elif s["year"]>2025:
        prev_year=max(2025,s["year"]-5)
        prev_s={**s,"year":prev_year};prev_context,prev=solved(signature(prev_s))
        ref_context,ref=solved(signature({**prev_s,"id":"baseline","edits":[],"odOverrides":[]}))
        ac=access_table(prev_context[0],prev["am"][0]);ac0=access_table(ref_context[0],ref["am"][0])
        years=s["year"]-2025
        projected=growth(context[0],{k:v["no_car"]["45"] for k,v in ac.items()},
                         {k:v["no_car"]["45"] for k,v in ac0.items()},context[4],context[-1],years=[s["year"]])
        future={r["zone"]:r for r in projected if r["case"]=="both" and r["assumption"]==s.get("assumption","central")}
        zones=[{**z,"population":future[z["id"]]["population"],"jobs":future[z["id"]]["jobs"],"projectedYear":s["year"]} for z in context[0]]
        context=(zones,*context[1:])
    tours=tour_matrix(context[0],context[-1])
    return context,{p:solve_period(p,s,context,tours) for p in PERIODS}

def signature(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)

def scenario_key(supplied):
    zones,links,_,_=inputs()
    s=validate(supplied,[z["id"] for z in zones],[l["id"] for l in links])
    return s,signature(s)

def access_table(zs,records):
    result={}
    for z in zs:
        o=z["id"];row={}
        for name in (*MODES,"no_car","step_free_candidate"):
            limits={30:0,45:0,60:0}
            if name=="no_car":modes=("walk","cycle","transit","bus","bike_transit")
            elif name=="step_free_candidate":modes=("wheelchair","transit","bus")
            else:modes=(name,)
            for d in zs:
                rec=records.get((o,d["id"]),{})
                times=[rec["costs"][m]["minutes"]+(2.5 if name=="step_free_candidate" else 0) for m in modes if m in rec.get("costs",{})]
                if not times:continue
                for threshold in limits:
                    if min(times)<=threshold:limits[threshold]+=d["jobs"]
            row[name]={str(k):round(v) for k,v in limits.items()}
        result[o]=row
    return result

def shifts(records,base):
    # Intersect the two choice-probability partitions of a shared [0,1) within a household stratum.
    shifts=Counter()
    for key,r in records.items():
        ref=base.get(key)
        if not ref:continue
        for h,(weight,probs) in r["distribution"].items():
            if h not in ref["distribution"]:continue
            baseline=ref["distribution"][h][1];x=y=0.;a=b=0
            while a<len(MODES) and b<len(MODES):
                m,n=MODES[a],MODES[b];xx=x+baseline.get(m,0);yy=y+probs.get(n,0)
                overlap=max(0,min(xx,yy)-max(x,y));shifts[m,n]+=overlap*r["total"]*weight
                if xx<=yy:a+=1;x=xx
                if yy<=xx:b+=1;y=yy
    return shifts

def journey(originId,destinationId,mode="transit",period="am",scenario=None,step_free=False,start_minute=None):
    from .itinerary import build
    s,key=scenario_key(scenario);ctx,periods=solved(key)
    if period not in periods:raise ValueError("Unknown period")
    if originId not in {z["id"] for z in ctx[0]} or destinationId not in {z["id"] for z in ctx[0]}:raise ValueError("Unknown zone")
    if start_minute is not None:
        from .config import number
        number(start_minute,0,2879,"start minute")
    data=periods[period][0].get((originId,destinationId),{"costs":{},"path":[],"roadKm":0})
    return build(originId,destinationId,mode,period,s,ctx,data,step_free,start_minute)

def simulate(scenario=None):
    s,key=scenario_key(scenario)
    return _report(key)

@lru_cache(maxsize=4)
def _report(key):
    from .itinerary import build
    s=json.loads(key);ctx,assigned=solved(key);zs,links,rail,active,edit,params=ctx
    base={**s,"id":"baseline","edits":[],"odOverrides":[]};_,baseline=solved(signature(base))
    ids=[z["id"] for z in zs]; lookup={l["id"]:l for l in links}
    all_zones={z["id"]:{**z,"periods":{},"access":{}} for z in zs}; od=[];summary=Counter()
    linkout={l["id"]:{**l,"periods":{}} for l in links}
    mode_totals=Counter(); leg_totals=Counter();mode_km=Counter(); periodout={};service=[];coverage=[];shift_total=Counter()
    freight_out=[]; external_od=[]; population_groups=defaultdict(Counter); internal=Counter();external=Counter()
    for p,(records,flows,riders,freight,times,buses) in assigned.items():
        hours=PERIODS[p][0];tot=Counter(); modes=Counter();zones_p=defaultdict(Counter)
        for (o,d),r in records.items():
            for (income,car,motor),(share,choice) in r["distribution"].items():
                g=population_groups[(income,car)]
                for m,prop in choice.items():
                    count=share*prop*r["total"];g["personJourneys"]+=count
                    g["passengerMinutes"]+=count*r["costs"][m]["minutes"]
                    g["passengerCostRM"]+=count*r["costs"][m]["costRM"]
                    if m in ("bus","transit","bike_transit"):g["transitJourneys"]+=count
            for mode,n in r["numbers"].items():
                if n<=0 or mode not in r["costs"]:continue
                c=r["costs"][mode];accum(tot,mode,c,n);accum(zones_p[o],mode,c,n)
                modes[mode]+=n;mode_km[mode]+=n*c["km"]
                if o==d:internal[o]+=n
                else:external[o]+=n
                od.append({"origin":o,"destination":d,"period":p,"mode":mode,"journeys":round(n,4),"meanMinutes":round(c["minutes"],3),
                    "meanCostRM":round(c["costRM"],3),"distanceKm":round(c["km"],3),"units":"person_journeys"})
                if mode=="transit":
                    leg_totals["walk"]+=2*n;leg_totals["rail"]+=n;leg_totals["bus"]+=n*(c["boardings"]-1)
                elif mode=="bike_transit":
                    leg_totals["cycle"]+=n;leg_totals["rail"]+=n;leg_totals["walk"]+=n;leg_totals["bus"]+=n*(c["boardings"]-1)
                elif mode=="bus":leg_totals["walk"]+=2*n;leg_totals["bus"]+=n
                else:leg_totals[mode]+=n
            veh=r["vehicle"];occupied=sum(v for m,v in veh.items() if m!="emptyTaxi")
            empty_movements=2*veh["taxi"] if r["emptyTaxiKm"] and r["returnKm"] else 0
            unique=occupied+empty_movements;tot["roadVehicles"]+=unique;zones_p[o]["roadVehicles"]+=unique
            tot["emptyTaxiMovements"]+=empty_movements;zones_p[o]["emptyTaxiMovements"]+=empty_movements
            zones_p[o]["vehicleKm"]+=occupied*r["roadKm"]+r["emptyTaxiKm"]
        for o,d,veh,n,tonnes in freight:
            if not records.get((o,d),{}).get("path"):continue
            distance=records[o,d]["roadKm"];tot["freightTonnes"]+=tonnes;tot["freightTonneKm"]+=tonnes*distance
            tot["roadVehicles"]+=n;zones_p[o]["roadVehicles"]+=n;zones_p[o]["vehicleKm"]+=n*distance
            freight_out.append({"origin":o,"destination":d,"period":p,"vehicleClass":veh,"vehicleMovements":round(n,3),
                "tonnes":round(tonnes,3),"tonneKm":round(tonnes*distance,3),"loadingMinutesPerStop":8 if veh=="van" else 25})
        for l in links:
            lid=l["id"];counts=flows[lid];nt=sum(counts.values());nb=buses[lid]*hours
            tot["roadVehicles"]+=nb;zones_p[l["origin"]]["roadVehicles"]+=nb
            zones_p[l["origin"]]["vehicleKm"]+=nb*l["km"]
            tot["vehicleKm"]+=nt*l["km"];tot["taxiEmptyKm"]+=counts["emptyTaxi"]*l["km"]
            by_class={k:round(v/hours,4) for k,v in counts.items()}
            linkout[lid]["periods"][p]={"vehiclesPerHour":round(nt/hours,4),"byClass":by_class,
                "speedKph":round(l["km"]/times[lid]*60,3) if times[lid]>0 and math.isfinite(times[lid]) else 0,
                "personsPerHour":round(riders[lid]/hours,4),"vehicles":round(nt,4),"direction":f'{l["origin"]} → {l["destination"]}'}
        for group in read_json(ROOT/"model/gateways.json",[]):
            rec=records.get((group["entry"],group["exit"]))
            if rec is None:continue
            n=sum(z["population"] for z in zs)*PERIODS[p][1]*group["shareOfResidents"]
            for m,persons in rec["numbers"].items():
                if persons>0:
                    external_od.append({"gatewayId":group["id"],"origin":group["origin"],"destination":group["destination"],"purpose":group["purpose"],
                        "entryZone":group["entry"],"exitZone":group["exit"],"period":p,"mode":m,"journeys":round(n*persons/max(1,rec["total"]),4),
                        "units":"person_journeys","source":"explicit demand assumption","includedInRegionalOD":True,
                        "distanceBasis":"inside region between gateway zone anchors"})
        access=access_table(zs,records)
        for z in zs:
            o=z["id"];all_zones[o]["access"][p]=access[o]
            zp=zones_p[o];zp["jobs45"]=access[o]["no_car"]["45"];all_zones[o]["periods"][p]=finish(zp)
            service.append({"zone":o,"period":p,"headwayMinutes":round(timetable(params,edit[o],p,"feeder"),3),"type":"zonal feeder frequency assumption",
                            "departureMinutes":[round(PERIODS[p][2]+i*timetable(params,edit[o],p,"feeder"),3) for i in range(6)]})
            for m in (*MODES,"freight"):
                found=any(o==origin and m in r["costs"] for (origin,d),r in records.items())
                status="scenario proxied" if found or m=="freight" else "no matching feasible path"
                if m=="micromobility":status="dated permission sequence supplied" if found else "no effective permitted sequence"
                coverage.append({"zone":o,"period":p,"mode":m,"status":status,"evidence":"derived GTFS and access connectors" if m in ("transit","bike_transit") else "regional assignment",
                    "date":s["serviceDate"],"observations":"missing local mode-by-period calibration","uncertainty":"high"})
        tot["jobs45"]=sum(access[z["id"]]["no_car"]["45"]*z["population"] for z in zs)/max(1,sum(z["population"] for z in zs))
        summary.update({k:v for k,v in tot.items() if k!="jobs45"});mode_totals.update(modes)
        periodout[p]=finish(tot);periodout[p]["modeShares"]=[{"mode":m,"journeys":round(n,3),"share":round(n/max(1,sum(modes.values())),7)} for m,n in modes.items()]
        shift_total.update(shifts(records,baseline[p][0]))
    base_access=access_table(zs,baseline["am"][0])
    access0={k:v["no_car"]["45"] for k,v in base_access.items()}
    access1={k:all_zones[k]["access"]["am"]["no_car"]["45"] for k in all_zones}
    summary["jobs45"]=sum(periodout[p]["jobs45"]*periodout[p]["personJourneys"] for p in PERIODS)/max(1,summary["personJourneys"])
    samples=[("petaling-jaya","kuala-lumpur","transit"),("petaling-jaya","petaling-jaya","cycle"),
        ("kuala-lumpur","kuala-lumpur","walk"),("ampang-jaya","kuala-lumpur","motorcycle"),
        ("petaling-jaya","kuala-lumpur","taxi"),("klang","petaling-jaya","car"),
        ("klang","shah-alam","freight"),("kajang","kajang","wheelchair"),("selayang","putrajaya","bus"),
        ("kuala-langat","kuala-lumpur","car"),("petaling-jaya","kuala-lumpur","bike_transit"),("sepang","kuala-lumpur","transit")]
    examples=[build(o,d,m,"am",s,ctx,assigned["am"][0][o,d]) for o,d,m in samples if (o,d) in assigned["am"][0]]
    fingerprint=hashlib.sha256()
    for relative in ("config.py","demand.py","engine.py","geography.py","itinerary.py","landuse.py","micromobility.py","parameters.json","gateways.json"):
        fingerprint.update(relative.encode());fingerprint.update((ROOT/"model"/relative).read_bytes())
    for z in zs:fingerprint.update(signature(z).encode())
    for filename in ("connectors.json","transit.json","active.json","airport.json","feeder-matches.json"):
        path=ROOT/"model/derived"/filename
        if path.exists():fingerprint.update(path.read_bytes())
    runid="KV-"+hashlib.sha256((key+fingerprint.hexdigest()+"model-1.3").encode()).hexdigest()[:12].upper()
    for ex in examples:ex["runId"]=runid
    mode_shares=[{"mode":m,"journeys":round(mode_totals[m],3),"share":round(mode_totals[m]/max(1,sum(mode_totals.values())),7)} for m in MODES]
    return {"runId":runid,"scenario":s,"engineProducts":matching_products(s,fingerprint.hexdigest()),"summary":finish(summary),"periods":periodout,"zones":list(all_zones.values()),"links":list(linkout.values()),
        "od":od,"modeShares":mode_shares,"legShares":[{"mode":m,"legs":round(n,3),"share":round(n/sum(leg_totals.values()),7)} for m,n in leg_totals.items()],
        "distanceShares":[{"mode":m,"personKm":round(n,3),"share":round(n/sum(mode_km.values()),7)} for m,n in mode_km.items()],
        "growth":growth(inputs()[0],access1,access0,edit,params),"coverage":coverage,"service":service,"examples":examples,"freight":freight_out,
        "externalOD":external_od,
        "householdOutcomes":[{"incomeBand":a,"hasCar":b,"personJourneys":round(v["personJourneys"],3),
            "meanMinutes":round(v["passengerMinutes"]/max(1,v["personJourneys"]),3),"meanCostRM":round(v["passengerCostRM"]/max(1,v["personJourneys"]),3),
            "transitJourneys":round(v["transitJourneys"],3)} for (a,b),v in population_groups.items()],
        "personRoles":{"carDriverJourneys":round(mode_totals["car"]/params["carOccupancy"],3),
            "carPassengerJourneys":round(mode_totals["car"]*(1-1/params["carOccupancy"]),3),
            "motorcycleRiderJourneys":round(mode_totals["motorcycle"]/params["motorcycleOccupancy"],3),
            "pillionJourneys":round(mode_totals["motorcycle"]*(1-1/params["motorcycleOccupancy"]),3)},
        "modeTransitions":[{"from":a,"to":b,"journeys":round(v,4)} for (a,b),v in shift_total.items() if v>.001],
        "audit":[{"zone":z["id"],"areaKm2":z.get("areaKm2"),"residents":z["population"],"jobs":z["jobs"],
                "intrazonalJourneys":round(internal[z["id"]],3),"crossZonalDepartures":round(external[z["id"]],3),
                "outgoingLinks":sum(l["origin"]==z["id"] for l in links),"railDestinationZones":sum(k.startswith(z["id"]+"--") for k in rail)} for z in zs],
        "validation":{"population":sum(z["population"] for z in zs),"jobs":sum(z["jobs"] for z in zs),"activeOrigins":len({r["origin"] for r in od}),
            "activeDestinations":len({r["destination"] for r in od}),"modeShareSum":round(sum(m["share"] for m in mode_shares),6),
            "personConservationResidual":round(sum(mode_totals.values())-summary["personJourneys"],6),
            "heldOutCounts":"No compatible link-level observations fitted. Daily MOT point counts cannot validate bundled period corridors."},
        "provenance":{"engine":"Regional gravity, conditional logit and capacity-restraint assignment v1.3","seed":s["seed"],
            "populationSample":"weighted analytic household strata","journeyWeight":"fractional expanded person journeys",
            "capacityScaling":1,"serviceDate":s["serviceDate"],"timeZone":"Asia/Kuala_Lumpur","crs":"EPSG:4326",
            "currency":"2025 MYR assumptions","sourceType":"modelled","parameters":params,"dataDigest":fingerprint.hexdigest(),
            "primaryModeRule":"Rail takes priority over feeder bus and access modes; bus takes priority over walk. Bike-to-rail is displayed separately.",
            "limitations":["Projected opportunities represent zonal employment controls. Step-free accessibility is provisional.",
             "Coarse analytical delay and parallel-corridor capacities are not microscopic junction predictions.",
             "Transit feeds can postdate the baseline. Transfer walking, kerb time, taxi fleet and occupancy are assumptions.",
             "Growth is a capacity-constrained sensitivity experiment. Survey-calibrated relocation and land values are unavailable."]}}
