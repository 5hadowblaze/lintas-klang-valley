"""Pair transport replays at the same SILO forecast horizon and regional growth control."""
import json
from functools import lru_cache
from pathlib import Path
from model import simulate
from model.landuse import scenario_from_silo

PROJECT=Path(__file__).resolve().parents[1]

@lru_cache(maxsize=3)
def _housing(serialized,project,years):
    from engines.silo.run import experiment
    return experiment(json.loads(serialized),project=Path(project),assumptions=("low","central","high"),years=years)

def build_pair(doc,inputs,*,project=PROJECT):
    """Keep the original editable document and the exact scenario actually assigned in both outputs."""
    year=inputs.get("year",2025);assumption=inputs.get("assumption","central")
    reference_doc={**doc,"id":f"Baseline · {year}","edits":[]}
    if year==2025:
        reference_inputs={**inputs,"edits":[],"id":"baseline"}
        result={**simulate(inputs),"scenario":dict(doc),"effectiveScenario":inputs}
        reference={**simulate(reference_inputs),"scenario":reference_doc,"effectiveScenario":reference_inputs}
    else:
        if year not in (2030,2035):raise ValueError("Supported forecast years are 2030 and 2035")
        base={**inputs,"year":2025}
        # The matched pair always comes from the same native experiment, with equal exogenous regional controls.
        housing=_housing(json.dumps(base,sort_keys=True,separators=(",",":")),str(Path(project).resolve()),year-2025)
        def transport(case,original):
            spec=scenario_from_silo(housing,year,case,assumption)
            run=simulate(spec)
            source={"engine":housing["engine"],"runId":housing["runId"],"sha256":housing.get("sha256"),"year":year,
                    "case":case,"assumption":assumption,"regionalPopulation":run["validation"]["population"],"regionalJobs":run["validation"]["jobs"],
                    "representativeDayRuns":housing["representativeDayRuns"]}
            return {**run,"scenario":original,"effectiveScenario":spec,"landUseSource":source,"growth":housing["growth"],
                    "landUseAnnual":housing["annual"],"landUseGroups":housing["groups"],
                    "engineProducts":{**run["engineProducts"],"silo":source}}
        reference=transport("baseline",reference_doc);result=transport("both",dict(doc))
        for k in ("population","jobs"):
            if abs(reference["validation"][k]-result["validation"][k])>.01:raise ValueError(f"Unequal future-year {k} controls")
    result["referenceRunId"]=reference["runId"];reference["referenceRunId"]=reference["runId"]
    return result,reference
