"""Execute the same native assignment service used by the background API worker."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.native import run_job
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--scenario",type=Path);p.add_argument("--work",required=True,type=Path)
    p.add_argument("--profile",choices=("regional","higher"),default="regional");p.add_argument("--road-only",action="store_true")
    p.add_argument("--silo",type=Path);p.add_argument("--year",type=int,default=2035);p.add_argument("--case",default="both");p.add_argument("--assumption",default="central")
    args=p.parse_args();doc=json.loads(args.scenario.read_text()) if args.scenario else None
    if args.silo:
        if args.scenario:p.error("Select a SILO result or a scenario document")
        from model.landuse import scenario_from_silo
        doc=scenario_from_silo(json.loads(args.silo.read_text()),args.year,args.case,args.assumption)
    result=run_job(doc,args.work,rate={"regional":.0005,"higher":.002}[args.profile],transit=not args.road_only)
    print(json.dumps({k:result[k] for k in ("runId","inputPlans","arrivals","stuck","quality")}))
    print(args.work/"result.json")
