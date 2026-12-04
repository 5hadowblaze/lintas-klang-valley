"""Offline smoke-check the stored upstream handoffs. Build instructions are in each stage entry."""
import argparse
import json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument("--repo");p.add_argument("--project",type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument("--manifest",type=Path);a=p.parse_args()
root=a.project;manifest=json.loads((a.manifest or root/"public/data/upstream-reuse.json").read_text());rows=manifest["repositories"]
if a.repo:rows=[r for r in rows if r["repository"].endswith("/"+a.repo)]
if not rows:raise SystemExit("No matching repository")
stages={s["id"] for s in manifest["packages"]};missing=[]
for row in rows:
    if not all(row.get(k) for k in ("repository","version","license","stage","role","capability","files","attribution")) or row['stage'] not in stages:
        missing.append(row["repository"]+": incomplete manifest entry");continue
    for f in row["files"]:
        if not(root/f).is_file() or (root/f).stat().st_size==0:missing.append(row["repository"]+": "+f)
if missing:raise SystemExit("\n".join(missing))
print(f"{len(rows)} repository handoffs checked across {len({r['stage'] for r in rows})} stages")
