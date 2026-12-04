"""Translate source-matched training counts into bounded, local mode-choice odds."""
import math
from collections import defaultdict
from .config import PERIODS
from .engine import inputs,simulate

def gate_id(value):
    v=str(value)
    return v.rsplit(":",1)[-1].upper() if v.startswith(("rkl:","ktmb:")) else v.split(":")[0].strip().upper()

def apply_counts(doc,datasets):
    chosen=[ds for ds in datasets if ds.get("kind") in ("walking_count","transit_gate")]
    if not chosen:return dict(doc),[]
    # Fit against unedited reference costs. The same local odds are then applied to every compared intervention.
    reference={**doc,"edits":[],"year":2025,"id":"count-reference","odModeFactors":[]}
    reference.pop("landUseControls",None)
    prior=simulate(reference)
    predicted={(r["origin"],r["destination"],r["period"],r["mode"]):r["journeys"] for r in prior["od"]}
    rail=inputs()[2];samples=defaultdict(list);audit=[]
    for ds in chosen:
        for row in ds["rows"]:
            typ=ds["kind"];ref=ds.get("metadata",{}).get("id",row.get("source"))
            note={"dataset":ref,"kind":typ,"site":row.get("site") or f"{row.get('origin')} → {row.get('destination')}",
                  "date":row.get("date"),"period":row.get("period"),"updated":False}
            audit.append(note);mode=row.get("matched_mode","walk");period=row.get("period");periods=[period] if period in PERIODS else list(PERIODS)
            if row.get("date")!=doc.get("serviceDate","2025-10-15") or period not in (*PERIODS,"daily"):
                note["status"]="reference date or period mismatch";continue
            try:share=float(row.get("capture_share",1 if typ=="transit_gate" else 0))
            except (ValueError,TypeError):share=0
            if not math.isfinite(share) or not 0<share<=1:
                note["status"]="requires surveyed capture share in (0,1]";continue
            if typ=="walking_count":
                o=row.get("matched_origin");d=row.get("matched_destination")
                if row.get("scope")!="walk_only" or mode!="walk" or row.get("direction") not in (f"{o}->{d}",f"{o} → {d}") or not row.get("link_id"):
                    note["status"]="requires a walk-only directional count and documented site-to-OD path";continue
                if row["link_id"]!=f"{o}--{d}":
                    note["status"]="site-to-path crosswalk uses a different directed model path";continue
                cells=[(o,d,p,"walk") for p in periods if (o,d,p,"walk") in predicted]
                total_hours=sum(PERIODS[p][0] for p in periods)
                if float(row.get("interval_minutes") or 0)!=total_hours*60:
                    note["status"]="count interval does not cover the complete comparison period";continue
                if row["units"] not in ("pedestrians","pedestrians_per_hour"):
                    note["status"]="incompatible walking units";continue
                obs=row["count"]*(total_hours if row["units"]=="pedestrians_per_hour" else 1)
            else:
                if row.get("units")!="gate_trips":
                    note["status"]="requires station-pair gate trips";continue
                a,b=gate_id(row.get("origin")),gate_id(row.get("destination"))
                cells=[]
                for k,service in rail.items():
                    if a!=gate_id(service.get("fromId","")) or b!=gate_id(service.get("toId","")):continue
                    o,d=k.split("--")
                    if row.get("matched_origin") and row["matched_origin"]!=o:continue
                    if row.get("matched_destination") and row["matched_destination"]!=d:continue
                    cells.extend((o,d,p,m) for p in periods for m in ("transit","bike_transit") if (o,d,p,m) in predicted)
                obs=row["count"]
            estimate=sum(predicted[k] for k in cells)*share
            if not cells or estimate<.001:
                note["status"]="no positive matched model cohort";continue
            note.update(observed=round(obs,4),referencePrediction=round(estimate,4),units=row["units"],matchedCells=len(cells),captureShare=share)
            if str(row.get("use","holdout")).lower()!="training":
                note["status"]="held out for validation";continue
            factor=max(2/3,min(1.5,math.exp(.35*math.log((obs+1)/(estimate+1)))))
            for k in cells:samples[k].append(math.log(factor))
            note.update(updated=True,status="bounded mode-choice update",oddsFactor=round(factor,7))
    out=dict(doc)
    if samples:
        rows={(v["origin"],v["destination"],v["period"],v["mode"]):v for v in out.get("odModeFactors",[])}
        for (o,d,p,m),values in samples.items():
            rows[o,d,p,m]={"origin":o,"destination":d,"period":p,"mode":m,"factor":math.exp(sum(values)/len(values))}
        out["odModeFactors"]=list(rows.values())
    return out,audit
