"""Normalize local, source-attributed CSV or Parquet observations without altering the baseline."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import math
from datetime import date, datetime
from pathlib import Path


FIELDS = {
    "od": ("origin","destination","period","purpose","mode","trips","units","date","source"),
    "diary": ("person_id","origin","destination","period","purpose","mode","trips","units","date","source","weight"),
    "walking_count": ("site","period","date","count","units","source"),
    "road_count": ("site","period","date","count","units","direction","vehicle_class","source"),
    "transit_gate": ("origin","destination","period","date","count","units","source"),
    "taxi_summary": ("zone","period","date","pickups","empty_km","occupied_km","mean_wait_minutes","source"),
}
MODES = {"walk","wheelchair","cycle","bike_transit","bus","transit","motorcycle","car","taxi"}
PERIODS = {"am","pm","offpeak"}
COUNTS = {"walking_count":{"pedestrians","pedestrians_per_hour"},
          "road_count":{"vehicles","vehicles_per_hour","vehicles_per_day","all_vehicle_adt"},
          "transit_gate":{"gate_trips"}}
SAMPLES = {
    "od": ["klang","petaling-jaya","am","work","car",120,"person_journeys","2025-10-15","Illustrative file"],
    "diary":["sample-001","klang","kuala-lumpur","am","work","transit",1,"person_journeys","2025-10-15","Illustrative diary",20],
    "walking_count":["crossing-A","am","2025-10-15",90,"pedestrians","Illustrative crossing tally"],
    "road_count":["site-A","am","2025-10-15",280,"vehicles_per_hour","eastbound","all","Illustrative road count"],
    "transit_gate":["KJ15","KJ10","daily","2025-10-15",210,"gate_trips","Illustrative gate table"],
    "taxi_summary":["petaling-jaya","am","2025-10-15",42,110.0,362.0,5.1,"Illustrative taxi summary"],
}


def normalize_import(kind, payload, filename="input.csv", zone_ids=None):
    if kind not in FIELDS: raise ValueError("Unknown import type "+str(kind))
    if not isinstance(payload,bytes): raise ValueError("Provide CSV or Parquet file bytes")
    if not payload: raise ValueError("File is empty")
    if payload[:4]==b"PAR1" or str(filename).lower().endswith(".parquet"):
        import pyarrow.parquet as pq
        try:
            tab=pq.read_table(io.BytesIO(payload)); headers=tab.column_names; source_rows=tab.to_pylist()
        except Exception as exc: raise ValueError("Invalid Parquet file: "+str(exc)) from exc
    else:
        try:
            reader=csv.DictReader(io.StringIO(payload.decode("utf-8-sig"),newline=""),strict=True)
            headers=reader.fieldnames or [];source_rows=list(reader)
        except (UnicodeError,csv.Error) as exc: raise ValueError("Invalid UTF-8 CSV: "+str(exc)) from exc
    if len(headers)!=len(set(headers)): raise ValueError("Duplicate column name in header")
    missing=[x for x in FIELDS[kind] if x not in headers]
    if missing: raise ValueError("Missing column(s): "+", ".join(missing))
    if not source_rows: raise ValueError("The file has a header but contains no data rows")
    if zone_ids is None:
        path=Path(__file__).resolve().parents[1]/"public/data/zones.json"
        zone_ids={r["id"] for r in json.loads(path.read_text())}
    rows=[]
    for num,record in enumerate(source_rows,2):
        try:
            if None in record: raise ValueError("too many CSV values")
            row={}
            for key in FIELDS[kind]:
                val=record[key]
                if val is None or not str(val).strip(): raise ValueError("missing "+key)
                row[key]=str(val).strip()
            if isinstance(record["date"],(datetime,date)):
                row["date"]=str(record["date"])[:10]
            row["date"]=date.fromisoformat(row["date"]).isoformat()
            if kind in {"od","diary","taxi_summary"}:
                keys=("zone",) if kind=="taxi_summary" else ("origin","destination")
                for k in keys:
                    if row[k] not in zone_ids: raise ValueError(f"unknown {k} zone '{row[k]}'")
                if row["period"] not in PERIODS: raise ValueError("period must be am, pm or offpeak")
            for key in ("count","trips","weight","pickups","empty_km","occupied_km","mean_wait_minutes"):
                if key not in row: continue
                parsed=float(row[key])
                if not math.isfinite(parsed) or parsed<0 or (key=="weight" and parsed==0): raise ValueError(key+" outside allowed range")
                row[key]=parsed
            if kind in {"od","diary"}:
                if row["units"]!="person_journeys": raise ValueError("units must be person_journeys")
                if row["mode"] not in MODES: raise ValueError("unknown journey mode "+row["mode"])
            if kind in COUNTS and row["units"] not in COUNTS[kind]:
                raise ValueError("expected units: "+", ".join(sorted(COUNTS[kind])))
            if kind=="road_count" and row["units"]=="all_vehicle_adt" and (row["vehicle_class"]!="all" or row["period"]!="daily"):
                raise ValueError("all_vehicle_adt requires vehicle_class all and period daily")
            for key in ("interval_minutes","longitude","latitude","link_id","direction","vehicle_class","use","capture_share","matched_origin","matched_destination","matched_mode","scope"):
                if key in row or key not in record or record[key] in (None,""): continue
                if key in {"interval_minutes","longitude","latitude","capture_share"}:
                    val=float(record[key])
                    if not math.isfinite(val) or (key=="capture_share" and not 0<val<=1) or (key=="interval_minutes" and val<=0) or (key=="longitude" and abs(val)>180) or (key=="latitude" and abs(val)>90):
                        raise ValueError("invalid "+key)
                    row[key]=val
                else:
                    row[key]=str(record[key]).strip()
                    if key=="use" and row[key] not in {"training","holdout"}:raise ValueError("use must be training or holdout")
                    if key in {"matched_origin","matched_destination"} and row[key] not in zone_ids:raise ValueError("unknown "+key)
                    if key=="matched_mode" and row[key] not in MODES:raise ValueError("unknown matched_mode")
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Row {num}: {exc}") from exc
        rows.append(row)
    digest=hashlib.sha256(payload).hexdigest()
    meta=dict(id=kind+"-"+digest[:16],sha256=digest,filename=Path(str(filename)).name,
            rowCount=len(rows),sources=sorted({r["source"] for r in rows}),
            referenceDates=sorted({r["date"] for r in rows}),schemaVersion=1)
    return {"kind":kind,"metadata":meta,"rows":rows}


def write_templates(dest):
    dest.mkdir(parents=True,exist_ok=True)
    for kind,fields in FIELDS.items():
        with (dest/(kind+".csv")).open("w",newline="") as f:
            writer=csv.writer(f);writer.writerow(fields);writer.writerow(SAMPLES[kind])


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("kind",choices=FIELDS);p.add_argument("file",type=Path);a=p.parse_args()
    print(json.dumps(normalize_import(a.kind,a.file.read_bytes(),a.file.name),indent=2))
