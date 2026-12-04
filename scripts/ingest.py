"""Resolve exact public inputs, record content hashes and rebuild selected regional products."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
STAGES={"geography":["pbf","worldpop","pop","hies","district"],"network":["pbf"],
        "transit":["rkl","bus","feeder","ktmb"],"observations":["rapidod","komuterod","headline","mot25"],
        "operations":["kricity","krifeeder"],"context":["jpj","jpjcars"],"coverage":[],"audit":[]}
def digest(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def resolve(keys,cache,download):
    lock=json.loads((ROOT/"sources/inputs.lock.json").read_text());blobs=cache/"blobs";blobs.mkdir(parents=True,exist_ok=True)
    for key in sorted(set(keys)):
        row=lock[key];sha=row["sha256"];blob=blobs/sha;alias=cache/key
        if not blob.exists():
            if alias.is_file():candidate=alias
            elif "bundled" in row:candidate=ROOT/"sources/snapshots"/row["bundled"]
            elif not download:raise FileNotFoundError(f"{key} needs --download or exact input at {alias} (SHA-256 {sha})")
            else:candidate=None
            with tempfile.NamedTemporaryFile(dir=blobs,delete=False) as t: tmp=Path(t.name)
            try:
                if candidate:shutil.copyfile(candidate,tmp)
                else:subprocess.run(["curl","--fail","--location","--retry","2","--max-time","600","--silent","--show-error","-o",str(tmp),row["url"]],check=True)
                if digest(tmp)!=sha:raise ValueError(f"{key} source differs from the locked snapshot; supply the {sha} file from its archive")
                os.replace(tmp,blob)
            finally:tmp.unlink(missing_ok=True)
        if digest(blob)!=sha:raise ValueError("Damaged immutable cache blob "+str(blob))
        if alias.is_file() and digest(alias)!=sha:raise ValueError("Existing cache input differs: "+str(alias))
        if not alias.exists():alias.symlink_to(blob.resolve())
        print(key,sha[:16],row["bytes"],flush=True)
def run(stages,cache,out,download,verify):
    out.mkdir(parents=True,exist_ok=True)
    resolve([key for stage in stages for key in STAGES[stage]],cache,download)
    if verify:return
    for stage in STAGES:
        if stage not in stages:continue
        if stage=="geography":
            from ingest_geo import build
        elif stage=="network":
            from ingest_network import build
        elif stage=="transit":
            from ingest_transit import build
        elif stage=="observations":
            from ingest_observations import build
        elif stage=="operations":
            from ingest_observations import bus as build
        elif stage=="context":
            from ingest_context import build
        elif stage=="coverage":
            from ingest_coverage import build
            build(out);continue
        else:
            if download:
                import duckdb
                with duckdb.connect() as db:
                    db.execute("SET extension_directory=?", [str(cache/"duckdb-extensions")])
                    db.execute("SET custom_extension_repository='https://extensions.duckdb.org'")
                    db.execute("INSTALL spatial")
            from ingest_audit import build
        build(cache,out)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stages",nargs="*",choices=tuple(STAGES))
    p.add_argument("--cache",type=Path,default=ROOT/".cache/raw");p.add_argument("--out",type=Path,default=ROOT/"public/data")
    p.add_argument("--download",action="store_true");p.add_argument("--verify",action="store_true")
    args=p.parse_args();run(args.stages or list(STAGES),args.cache.resolve(),args.out.resolve(),args.download,args.verify)
