"""Doubly-constrained tour generation, mode costs and conditional logit allocation."""
import math
from .config import MODES
from .geography import km, nearest

def tour_matrix(zones,params):
    ids=[z["id"] for z in zones]
    prod={z["id"]:z["population"]*params["tripsPerResident"]/2 for z in zones}
    raw={z["id"]:.72*z["jobs"]+.28*z["population"]*.46 for z in zones}
    attr={z:sum(prod.values())*v/sum(raw.values()) for z,v in raw.items()}
    m={}
    for o in zones:
        for d in zones:
            dist=km([o["lon"],o["lat"]],[d["lon"],d["lat"]])
            m[o["id"],d["id"]]=math.exp(-dist/params["destinationDecayKm"])*(1.5 if o==d else 1)*attr[d["id"]]
    for _ in range(80):
        for o in ids:
            f=prod[o]/sum(m[o,d] for d in ids)
            for d in ids:m[o,d]*=f
        for d in ids:
            f=attr[d]/sum(m[o,d] for o in ids)
            for o in ids:m[o,d]*=f
    return m

def interventions(s,zones):
    by={z["id"]:{} for z in zones}
    for edit in s["edits"]:
        if edit.get("effectiveYear",2025)>s["year"]:continue
        kind=edit["type"];value=edit.get("value",1)
        zone=edit.get("zoneId","all")
        targets=set(by) if zone=="all" else {zone}
        if geo:=edit.get("geometry"):
            pts=geo["coordinates"]
            if geo["type"]=="Point":pts=[pts]
            elif geo["type"]=="Polygon":pts=pts[0]
            near={nearest(pt,zones) for pt in pts}
            targets=near if zone=="all" else near|{zone}
        for zid in targets:
            if kind in {"feeder_frequency","rail_frequency"}: by[zid][kind]=by[zid].get(kind,1)*value
            elif kind in {"parking","toll","rezoning"}:by[zid][kind]=by[zid].get(kind,0)+value
            else:by[zid][kind]=max(by[zid].get(kind,0),value)
    return by

def timetable(params,edit,period,kind,proxy=None):
    base=proxy or params["feederHeadway" if kind=="feeder" else "railHeadway"]*(1.4 if period=="offpeak" else 1.)
    mult=edit.get(kind+"_frequency",1.)
    if kind=="feeder":mult+=edit.get("feeder_route",0)*.5
    return max(1.,base/mult)

def mode_costs(o,d,period,road_km,road_min,active_km,rail,edits,params,active):
    orig=edits[o];dest=edits[d]
    # minutes combine travel, access, schedule wait, transfer and dwell. Costs in 2025 MYR.
    cross=max(0,1.4*(1-orig.get("crossing",0)))
    lane=max(orig.get("bus_lane",0),dest.get("bus_lane",0))
    walk_k=active.get("walkKm",active_km);chair_k=active.get("wheelchairKm",walk_k);cycle_k=active.get("cycleKm",active_km)
    head=timetable(params,orig,period,"feeder")
    taxi_wait=params["taxiWaitMinutes"]*(.7 if period=="offpeak" else 1)*(1-.45*orig.get("taxi_pickup",0))
    ans={}
    def add(mode,time,money,k,board=0,wait=0,walk=0,cycle=0,bus=0,rail_k=0):
        ans[mode]={"minutes":time,"costRM":max(0,money),"km":k,"boardings":board,"wait":wait,
                   "walkMinutes":walk,"cycleMinutes":cycle,"busKm":bus,"railKm":rail_k}
    if walk_k<=8:add("walk",walk_k/4.7*60+cross,0,walk_k,walk=walk_k/4.7*60+cross)
    if chair_k<=5:add("wheelchair",chair_k/3.3*60+cross+2*(1-orig.get("step_free",0)),0,chair_k,walk=chair_k/3.3*60+cross)
    if cycle_k<=35:add("cycle",cycle_k/(15+3*orig.get("cycle_route",0))*60+2,.02*cycle_k,cycle_k,cycle=cycle_k/(15+3*orig.get("cycle_route",0))*60)
    if math.isfinite(road_min):
        price=max(0,2+dest.get("parking",0));toll=max(0,.07*road_km+dest.get("toll",0))
        add("car",road_min+4.5,.20*road_km+toll+price,road_km,walk=2)
        add("motorcycle",road_min*.88+2,.075*road_km+.25*price,road_km,walk=1)
        add("taxi",road_min+taxi_wait+1.5,3.5+1.25*road_km+toll,road_km,wait=taxi_wait)
        bus_walk=min(.7,road_km*.20)
        bus_km=max(.2,road_km-bus_walk)
        bt=road_min*(bus_km/road_km)*1.18*(1-.24*lane)+1.25
        wt=bus_walk/4.7*60+cross
        add("bus",wt+head/2+bt,.8+.07*bus_km,bus_km+bus_walk,1,head/2,wt,bus=bus_km)
    if rail:
        a=rail["originAccessKm"];e=rail["destinationAccessKm"];r=rail["km"]
        # Endpoint walking service areas above 1.4 km require an additional outbound feeder.
        feeder_k=max(.3,a*.8);access_k=max(.15,a-feeder_k)
        egress_bus=max(0,e-.45) if e>1.4 else 0
        walk_m=(access_k+e-egress_bus)/4.7*60+cross
        trainhead=timetable(params,orig,period,"rail",rail["headways"].get(period))
        improvements=.75*max(orig.get("new_station",0),orig.get("rail_extension",0))
        extra_head=timetable(params,dest,period,"feeder") if egress_bus else 0
        wait=(head+trainhead+extra_head)/2
        travel=rail["minutes"]+(feeder_k+egress_bus)/24*60*(1-.2*lane)+2.0
        total=walk_m+travel+wait
        add("transit",max(3,total-improvements*min(9,total*.12)),2.0+.10*r,a+e+r,2+bool(egress_bus),wait,walk_m,bus=feeder_k+egress_bus,rail_k=r)
        if a<9:
            cyc=a/(15+3*orig.get("cycle_route",0))*60
            w=(trainhead+extra_head)/2
            walking=(e-egress_bus)/4.7*60
            add("bike_transit",cyc+2+walking+w+rail["minutes"]+egress_bus*2.5,1.7+.10*r,a+e+r,1+bool(egress_bus),w,walking,cyc,bus=egress_bus,rail_k=r)
    return ans

def mode_distribution(costs,params,factors=None):
    # Income bands have distinct values of time. Conditional households omit unavailable vehicles.
    constants={"walk":.05,"wheelchair":-4,"cycle":-1.38,"bike_transit":-2.25,
               "bus":-.55,"transit":.15,"motorcycle":-.6,"car":1.03,"taxi":-1.7,"micromobility":-1.8}
    parts={}
    for band,share,vot,adjust in (("low",.4,8,-.17),("middle",.4,16,.0),("high",.2,30,.16)):
        c=max(0,min(1,params["carAvailability"]+adjust));m=params["motorcycleAvailability"]
        for owns_car,owns_motor,prob in ((True,True,c*m),(True,False,c*(1-m)),(False,True,(1-c)*m),(False,False,(1-c)*(1-m))):
            feasible={k:v for k,v in costs.items() if (k!="car" or owns_car) and (k!="motorcycle" or owns_motor)}
            weights={k:(factors or {}).get(k,1)*math.exp(max(-70, constants[k]-(v["minutes"]+v["costRM"]*60/vot)/20)) for k,v in feasible.items()}
            total=sum(weights.values())
            if total:parts[(band,owns_car,owns_motor)]=(share*prob,{k:v/total for k,v in weights.items()})
    return parts
