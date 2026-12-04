"""Use one specific native SILO result as the next regional demand generator's controls."""
def scenario_from_silo(result,year,case="both",assumption="central"):
    if case not in ("baseline","transport","rezoning","both") or assumption not in ("low","central","high"):
        raise ValueError("Unsupported land-use comparison")
    if not str(result.get("engine","")).startswith("SILO") or not result.get("runId"):
        raise ValueError("A completed, identified SILO growth result is required")
    selected=[v for v in result["growth"] if v["year"]==year and v["case"]==case and v["assumption"]==assumption]
    if not selected:raise ValueError("Requested year, case or assumption is missing")
    doc=result["scenario"]
    edits=[e for e in doc["edits"] if (case=="both" or (case=="rezoning" and e["type"]=="rezoning") or (case=="transport" and e["type"]!="rezoning"))]
    return {**doc,"id":f"{result['runId']} {case} {year} {assumption}","year":year,"edits":edits,
        "landUseControls":{"runId":result["runId"],"source":result["engine"],"year":year,"case":case,"assumption":assumption,
            "zones":[{"zone":v["zone"],"population":v["population"],"jobs":v["jobs"],"households":v["households"]} for v in selected]}}
