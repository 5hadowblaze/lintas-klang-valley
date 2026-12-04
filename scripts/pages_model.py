"""Browser adapter around the unmodified regional model and observation normalizer."""
import csv
import io
import json
from model import default_scenario, journey, simulate
from model.landuse import scenario_from_silo
from server import evidence
from server.road_views import with_road_views
from sources.imports import normalize_import


def api_scenario(scenario):
    # Pydantic's Edit.value and parameters are floats at the local API boundary.
    # Preserving that convention also preserves the local API's input fingerprint.
    doc = {**default_scenario(), **{k:v for k,v in (scenario or {}).items() if v is not None}}
    if doc["year"] not in (2025,2030,2035) or doc["serviceDate"]!="2025-10-15" or doc["seed"]!=2025:
        raise ValueError("This release supports seed 2025, 15 October 2025 and horizons 2025, 2030 or 2035")
    if not isinstance(doc["id"],str) or not 1<=len(doc["id"])<=120:
        raise ValueError("A scenario needs a name of 1–120 characters")
    if not isinstance(doc["edits"],list) or len(doc["edits"])>100:
        raise ValueError("A scenario accepts at most 100 interventions")
    normalized=[]
    ranges={"toll":(-5,10),"parking":(-5,15),"rail_frequency":(.25,6),"feeder_frequency":(.25,6)}
    for edit in doc["edits"]:
        e={k:v for k,v in edit.items() if v is not None}
        e["value"]=float(e["value"])
        if set(e)-{"type","zoneId","value","geometry","linkId","effectiveYear"}:
            raise ValueError("Unknown intervention field")
        lo,hi=ranges.get(e["type"],(0,1))
        if not lo<=e["value"]<=hi:raise ValueError(f"Intervention value outside {lo}–{hi}")
        if e["type"] in ("rail_extension","feeder_route") and not e.get("geometry"):
            raise ValueError("Draw the route on the map first")
        normalized.append(e)
    doc["edits"]=normalized
    if "parameters" in doc:doc["parameters"]={k:float(v) for k,v in doc["parameters"].items()}
    return doc


def compatible_housing(housing, scenario):
    if not housing or not housing.get("runId") or not housing.get("scenario"):return False
    ignore={"year","id","assumption"}
    source={k:v for k,v in housing["scenario"].items() if k not in ignore}
    current={k:v for k,v in scenario.items() if k not in ignore}
    if not current.get("edits"):source={**source,"edits":[]}
    return source==current


def make_run(payload):
    doc=api_scenario(payload.get("scenario"))
    datasets=payload.get("datasets") or []
    if set(doc.get("evidenceIds",[]))-{ds["metadata"]["id"] for ds in datasets}:
        raise ValueError("This browser is missing a referenced evidence file. Import the original file again.")
    inputs=payload.get("effectiveScenario") or evidence.model_input(doc,datasets)
    year=doc["year"]
    reference_doc={**doc,"id":f"Baseline · {year}","edits":[]}
    reference_inputs=payload.get("referenceScenario") or {**inputs,"id":"baseline","edits":[]}
    housing=payload.get("housing")
    native=year>2025 and compatible_housing(housing,inputs)
    def report(original, spec, case):
        if native:
            spec=scenario_from_silo(housing,year,case,inputs.get("assumption","central"))
        run=with_road_views(simulate(spec))
        run.update(scenario=original,effectiveScenario=spec)
        if year>2025:
            if native:
                source=dict(engine=housing["engine"],runId=housing["runId"],sha256=housing.get("sha256"),
                            year=year,case=case,assumption=inputs.get("assumption","central"),
                            representativeDayRuns=housing["representativeDayRuns"],
                            regionalPopulation=run["validation"]["population"],regionalJobs=run["validation"]["jobs"])
                run.update(landUseSource=source,landUseAnnual=housing["annual"],landUseGroups=housing["groups"],growth=housing["growth"],
                           engineProducts={**run["engineProducts"],"silo":source})
            else:
                run["landUseSource"]=dict(engine="Regional accessibility and housing growth approximation",year=year,case=case,
                                          assumption=inputs.get("assumption","central"),regionalPopulation=run["validation"]["population"],
                                          regionalJobs=run["validation"]["jobs"],sourceType="browser projection",
                                          limitation="A native SILO result matching these inputs is unavailable.")
        return run
    result=report(doc,inputs,"both" if doc["edits"] else "baseline")
    reference=report(reference_doc,reference_inputs,"baseline")
    result["referenceRunId"]=result["comparisonRunId"]=reference["runId"]
    reference["referenceRunId"]=reference["runId"]
    if datasets:result["importedEvidence"]=evidence.compare(result,datasets)
    return {"result":result,"reference":reference}


def import_rows(payload):
    kind=payload["kind"]
    filename=payload.get("filename","input.csv")
    if "parquetRows" in payload:
        stream=io.StringIO(newline="")
        writer=csv.DictWriter(stream,fieldnames=payload["parquetColumns"])
        writer.writeheader();writer.writerows(payload["parquetRows"])
        data=normalize_import(kind,stream.getvalue().encode(),"converted.csv")
        digest=payload["originalSha256"]
        data["metadata"].update(id=kind+"-"+digest[:16],sha256=digest,filename=filename.rsplit("/",1)[-1])
    else:
        data=normalize_import(kind,payload["text"].encode("utf-8"),filename)
        if payload.get("originalSha256"):
            digest=payload["originalSha256"]
            data["metadata"].update(id=kind+"-"+digest[:16],sha256=digest)
    if kind=="diary":
        for row in data["rows"]:row.pop("person_id",None)
    return {**data,**data["metadata"]}


def dispatch(operation,payload):
    if operation=="run":return make_run(payload)
    if operation=="import":return import_rows(payload)
    # Effective inputs preserve SILO controls and the already-applied observation adjustments.
    scenario=payload.get("effectiveScenario")
    if scenario is None:
        scenario=evidence.model_input(api_scenario(payload.get("scenario")),payload.get("datasets") or [])
    if operation=="journey":
        return journey(payload["origin"],payload["destination"],payload.get("mode","transit"),payload.get("period","am"),scenario,
                       payload.get("stepFree",payload.get("step_free",False)),payload.get("startMinute"))
    if operation=="population":
        from engines.population import export_people
        return export_people(scenario,payload["runId"])
    raise ValueError("Unknown browser model operation")


def dispatch_json(operation,serialized):
    try:
        value=dispatch(operation,json.loads(serialized))
        if isinstance(value,bytes):return value
        return json.dumps({"value":value},allow_nan=False,separators=(",",":"))
    except (ValueError,TypeError,KeyError) as exc:
        return json.dumps({"error":str(exc)})
