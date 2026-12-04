"""Feedback between the native SILO event lifecycle and the KL multimodal representative day."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE))
if __package__:
    from .runtime import classpath, SILO_VERSION, RESOURCES, digest
else:
    from runtime import classpath, SILO_VERSION, RESOURCES, digest

CASES=("baseline","transport","rezoning","both")
RESPONSES={"low":.75,"central":1.,"high":1.25}
FIELDS=("occupiedBudget","occupiedMarket","stockBudget","stockMarket","permittedRemaining","completions",
        "movedIn","movedOut","unsuccessfulSearches","unhousedHouseholds","burdenedIncumbents","budgetRentRM","marketRentRM")
GROUPS=("lowerNoCar","lowerCar","middleNoCar","middleCar","higherNoCar","higherCar")
DEFAULT={"version":1,"id":"Kajang feeder and housing","year":2025,"seed":2025,"serviceDate":"2025-10-15",
         "edits":[{"type":"feeder_frequency","zoneId":"kajang","value":2},{"type":"rezoning","zoneId":"kajang","value":1}]}

def housing_controls(project,zones,housing_csv):
    with (HERE/"census2020.csv").open() as f: census={r["zone"]:r for r in csv.DictReader(f)}
    overrides={}
    if housing_csv:
        with Path(housing_csv).open() as f:
            for i,row in enumerate(csv.DictReader(f),start=2):
                key=row.get("zone")
                if key not in census or key in overrides:raise ValueError(f"Housing row {i}: duplicate or unknown zone")
                if not row.get("source") or not row.get("referenceYear"):raise ValueError(f"Housing row {i}: source and referenceYear required")
                overrides[key]=row
    controls=[]
    for z in zones:
        k=z["id"];raw=census[k];scale=z["population"]/int(raw["residents"])
        hh=round(int(raw["households"])*scale);stock=round(int(raw["livingQuarters"])*scale)
        med=z["householdMedianIncomeMYR"];r=overrides.get(k,{})
        def value(name,default,low,high=None):
            v=float(r.get(name) or default)
            if not math.isfinite(v) or v<low or high is not None and v>high: raise ValueError(f"Invalid housing {name} for {k}")
            return v
        hh=round(value("households",hh,1));stock=round(value("livingQuarters",stock,hh))
        item=dict(zone=k,households=hh,livingQuarters=stock,medianIncomeRM=med,
              carAccess=value("carAccess",min(.92,z["householdCarPct"]/100*.77),0,1),
              budgetRentRM=value("budgetRentRM",round(.145*med),1),marketRentRM=value("marketRentRM",round(.24*med),1),
              permittedAdditionalShare=value("permittedAdditionalShare",.07,0,3),marketableSurplusShare=value("marketableSurplusShare",.5,0,1),
              source=r.get("source") or "DOSM 2020 census authority stock/household ratios applied to 2025 resident controls",
              referenceYear=r.get("referenceYear") or "2020/2025",census2020=raw)
        if item["budgetRentRM"]>item["marketRentRM"]:raise ValueError("Budget rent exceeds market rent for "+k)
        controls.append(item)
    return controls

def apportion(values,total):
    shares=[total*x/sum(values) for x in values];base=[math.floor(x) for x in shares]
    for i in sorted(range(len(values)),key=lambda i: shares[i]-base[i],reverse=True)[:total-sum(base)]:base[i]+=1
    return base

def solve_day(engine,scenario,zones,year):
    annual={**scenario,"year":year}
    # The public scenario schema offers 5-year horizons; the already validated
    # transport adapter accepts each internal annual update and effective year.
    context=engine.effective(annual)
    ctx=(zones,*context[1:]);tours=engine.tour_matrix(zones,ctx[-1]);travel=Counter();am=None
    for period in engine.PERIODS:
        records=engine.solve_period(period,annual,ctx,tours)[0]
        if period=="am":am=records
        for record in records.values():travel.update(record["numbers"])
    access=engine.access_table(zones,am)
    return access,{k:round(v,2) for k,v in travel.items()}

def receive(proc):
    parsed={}
    for line in proc.stdout:
        vals=line.rstrip().split("\t")
        if vals[0]=="END": return parsed
        if vals[0]=="ZONE":
            if len(vals)!=2+len(FIELDS)+len(GROUPS):raise RuntimeError("Unexpected SILO row: "+line)
            parsed[vals[1]]=dict(zip((*FIELDS,*GROUPS),map(int,vals[2:])))
    raise RuntimeError(f"SILO process stopped before finishing its year, exit {proc.wait()}")

def send(proc,lines):
    proc.stdin.write("".join(line+"\n" for line in lines));proc.stdin.flush()

def experiment(scenario=None,*,project=ROOT,assumptions=("low","central","high"),years=10,packet=250,housing_csv=None,install=False):
    project=Path(project).resolve();sys.path.insert(0,str(project))
    from model import engine
    initial,_=engine.scenario_key(scenario if scenario is not None else DEFAULT)
    cp=classpath(project,fetch=install);zones=engine.inputs()[0];control=housing_controls(project,zones,housing_csv)
    params={**engine.PARAMS,**initial.get("parameters",{})};base_population=sum(z["population"] for z in zones)
    base_jobs=sum(z["jobs"] for z in zones);base_hh=sum(z["households"] for z in control)
    if not 1<=packet<=10000 or not 1<=years<=30:raise ValueError("Expected packet in 1–10000 and years in 1–30")
    forecast=[];annual=[];groups=[];runs=0
    for response in assumptions:
        factor=RESPONSES[response]
        for case in CASES:
            edits=[e for e in initial["edits"] if (e["type"]=="rezoning" and case in {"rezoning","both"}) or (e["type"]!="rezoning" and case in {"transport","both"})]
            config={**initial,"edits":edits}
            proc=subprocess.Popen(["java","-Xmx240m","-cp",cp,"KlangHousing",str(initial["seed"]),str(factor),str(packet)],
                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                send(proc,[str(len(control)),*["\t".join(str(r[k]) for k in ("zone","households","livingQuarters","medianIncomeRM","carAccess","budgetRentRM","marketRentRM","permittedAdditionalShare","marketableSurplusShare")) for r in control]])
                for dt in range(years+1):
                    year=2025+dt;state=receive(proc)
                    pop_target=round(base_population*(1+params["annualPopulationGrowth"])**dt)
                    hh_target=round(base_hh*(1+params["annualPopulationGrowth"])**dt)
                    job_target=round(base_jobs*(1+params["annualJobGrowth"])**dt)
                    households=[sum(state[z["id"]][g] for g in GROUPS) for z in zones]
                    if sum(households)!=hh_target: raise ValueError("Regional household control mismatch")
                    # Apply fixed 2025 person/household ratios, balance to the explicit regional person control.
                    population=apportion([n*z["population"]/r["households"] for n,z,r in zip(households,zones,control)],pop_target)
                    jobs=apportion([z["jobs"] for z in zones],job_target)
                    current=[{**z,"population":pop,"jobs":j} for z,pop,j in zip(zones,population,jobs)]
                    access,travel=solve_day(engine,config,current,year);runs+=1
                    group_totals={g:{"households":0,"jobs45Sum":0} for g in GROUPS}
                    for z,hh in zip(current,households):
                        k=z["id"];row=state[k];acc=access[k];occupied=row["occupiedBudget"]+row["occupiedMarket"]
                        if occupied+row["unhousedHouseholds"]!=hh:raise ValueError("Household occupancy mismatch in "+k)
                        for g in GROUPS:
                            group_totals[g]["households"]+=row[g]
                            group_totals[g]["jobs45Sum"]+=row[g]*acc["no_car" if g.endswith("NoCar") else "car"]["45"]
                        if dt in {0,5,10,years}:
                            forecast.append(dict(zone=k,year=year,case=case,assumption=response,population=z["population"],jobs=z["jobs"],households=hh,occupiedDwellings=occupied,
                              dwellingCapacity=row["stockBudget"]+row["stockMarket"]+row["permittedRemaining"],
                              standingDwellings=row["stockBudget"]+row["stockMarket"],residentsPerKm2=round(z["population"]/z["areaKm2"],2),
                              jobs45=acc["no_car"]["45"],jobs45Car=acc["car"]["45"],**row))
                    for g,v in group_totals.items():
                        groups.append(dict(year=year,case=case,assumption=response,group=g,households=v["households"],
                                          meanReachableJobs45=round(v["jobs45Sum"]/max(1,v["households"]))))
                    annual.append(dict(year=year,case=case,assumption=response,population=pop_target,jobs=job_target,households=hh_target,
                        standingDwellings=sum(r["stockBudget"]+r["stockMarket"] for r in state.values()),unhousedHouseholds=sum(r["unhousedHouseholds"] for r in state.values()),
                        completions=sum(r["completions"] for r in state.values()),unsuccessfulSearches=sum(r["unsuccessfulSearches"] for r in state.values()),
                        burdenedIncumbents=sum(r["burdenedIncumbents"] for r in state.values()),dailyPersonJourneysByMode=travel))
                    if dt<years:
                        next_year=year+1;goal=round(base_hh*(1+params["annualPopulationGrowth"])**(dt+1))
                        zoning=engine.interventions({**config,"year":next_year},current)
                        send(proc,[f"{next_year}\t{goal}",*[f"{access[z['id']]['no_car']['45']}\t{access[z['id']]['car']['45']}\t{zoning[z['id']].get('rezoning',0)}" for z in current]])
                send(proc,["DONE"]);proc.stdin.close()
                if proc.wait(timeout=8)!=0:raise RuntimeError("SILO exited unsuccessfully")
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
                proc.stdout.close()
    normalized={**initial,"year":2025}
    manifest=dict(scenario=normalized,assumptions=list(assumptions),years=years,packet=packet,housingControls=control,
                  adapter=digest(HERE/"KlangHousing.java"),coupler=digest(__file__),runtime=RESOURCES["silo.jar"][1],
                  modelFiles={str(p.relative_to(project)):digest(p) for p in sorted((project/"model").rglob("*")) if p.suffix in {".py",".json"}})
    fingerprint=hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    checks=[]
    # 2024 test inputs are withheld from model fitting. These two federal
    # territories share the exact boundary of their census controls.
    for zone,pop24,observed in (("kuala-lumpur",2067500,615800),("putrajaya",120300,33600)):
        census=next(z["census2020"] for z in control if z["zone"]==zone)
        estimate=round(pop24*int(census["households"])/int(census["residents"]))
        checks.append(dict(zone=zone,year=2024,population=pop24,observedHouseholds=observed,estimatedHouseholds=estimate,
                    relativeErrorPct=round(100*(estimate-observed)/observed,2)))
    return dict(validation=dict(householdHoldout2024=checks,
        method="Apply 2020 census household/resident ratios to 2024 DOSM district populations. Compare to DOSM Household Expenditure Survey 2024 Table 1.1, rounded to 100 households. Survey and census coverage differ. These tests constrain household totals; empirical validation of location choices, rental prices, construction and moves requires local longitudinal observations.",
        source="https://www.dosm.gov.my/uploads/release-content/file_20260312090753.pdf#page=47"), engine="SILO "+SILO_VERSION,engineScope="Native SILO Simulator event lifecycle with KL weighted housing-search events, upstream construction, pricing, development capacity and move strategies",
          runId="SILO-"+fingerprint[:16].upper(),sha256=fingerprint,scenario=normalized,baseYear=2025,years=years,representativeDayRuns=runs,
          sensitivity=dict(RESPONSES),seed=initial["seed"],householdsPerSample=packet,inputs=control,annual=annual,groups=groups,growth=forecast,
          limits="2020 census dwelling/household ratios extrapolated to 2025 resident controls; one dwelling per housed household assumed. Two rent bands, budget share, marketable surplus, capacity, income growth and moving response are scenario assumptions. Census totals do not identify actual vacancy or rents. Groups are synthetic income/car-access strata. No demographic marriage/death events. Household packets search together; unmet demand is retained in regional controls. Annual travel and access use the regional demand adapter and its coarse zones.",
          sources=["https://www.dosm.gov.my/uploads/publications/20221013110153.pdf#page=122","https://www.dosm.gov.my/uploads/publications/20221018093340.pdf#page=105","https://silo.zone/modules.html",RESOURCES["silo.jar"][0]])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--project",type=Path,default=ROOT);p.add_argument("--install",action="store_true")
    p.add_argument("--scenario",type=Path);p.add_argument("--housing",type=Path);p.add_argument("--packet",type=int,default=250);p.add_argument("--years",type=int,default=10)
    p.add_argument("--response",choices=(*RESPONSES,"all"),default="all");p.add_argument("--out",type=Path);args=p.parse_args()
    res=experiment(json.loads(args.scenario.read_text()) if args.scenario else None,project=args.project,install=args.install,packet=args.packet,years=args.years,
                   housing_csv=args.housing,assumptions=tuple(RESPONSES) if args.response=="all" else (args.response,))
    out=args.out or args.project/"public/diagnostics/silo-growth.json";out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=out.parent,mode="w",delete=False) as f:json.dump(res,f,ensure_ascii=False,separators=(",",":"));temp=f.name
    os.replace(temp,out);print(res["runId"],res["representativeDayRuns"],"annual representative days",out)
