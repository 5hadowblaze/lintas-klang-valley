"""Attach only prepared independent engine runs that match the behavioural scenario inputs."""
from functools import lru_cache
from .config import ROOT
from .geography import read_json

@lru_cache(maxsize=6)
def load(name):
    return read_json(ROOT/"model/derived"/(name+".json"),None)

def match(s,digest):
    if (s["serviceDate"]!="2025-10-15" or s["seed"]!=2025 or s["year"]!=2025 or s.get("assumption","central")!="central" or
        any(s.get(k) for k in ("odOverrides","parameters","taxiByZonePeriod","micromobilityRoutes","landUseControls","odModeFactors"))):return {}
    edits=s["edits"]
    if not edits:slug="baseline"
    elif len(edits)==1 and edits[0].get("type")=="feeder_frequency" and edits[0].get("value")==2 and not edits[0].get("geometry") and edits[0].get("effectiveYear",2025)==2025:
        slug={"kajang":"kajang-feeder","petaling-jaya":"double-feeder"}.get(edits[0].get("zoneId"))
    else:return {}
    if not slug:return {}
    result={}
    native=load("matsim-"+slug)
    if native and native.get("modelDigest")==digest:result["matsim"]=native
    if r5:=load("r5-"+slug):result["r5"]=r5
    return result
