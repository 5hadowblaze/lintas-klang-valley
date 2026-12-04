"""Evaluate a KL Sentral vicinity export from OSM2World 0.4.0 without shipping a large mesh."""
import argparse
import hashlib
import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument("distribution",type=Path,help="Unpacked OSM2World 0.4.0 binary distribution")
p.add_argument("--java",default="java",help="Tested on headless Java 21");p.add_argument("--report",type=Path,default=Path("sources/osm2world-evaluation.json"))
a=p.parse_args();source=Path(__file__).resolve().parents[1]/"sources/snapshots/kl-sentral-streets.osm";binary=a.distribution.resolve()/"OSM2World.jar"
with tempfile.TemporaryDirectory() as folder:
    work=Path(folder);style=work/"geometry-only.properties";style.touch();mesh=work/"station.glb"
    out=subprocess.run([a.java,"-Xmx1g","-Djava.awt.headless=true","-jar",str(binary),"--config",str(style),"-i",str(source),"-o",str(mesh)],cwd=binary.parent,capture_output=True,text=True,check=True)
    payload=mesh.read_bytes();magic,version,length,chunk,kind=struct.unpack("<4sIIII",payload[:20]);assert (magic,version,length,kind)==(b"glTF",2,len(payload),0x4e4f534a)
    doc=json.loads(payload[20:20+chunk]);log=out.stdout+"\n"+out.stderr
    result=dict(engine="OSM2World 0.4.0",engineUrl="https://osm2world.org/download/files/0.4.0/OSM2World-0.4.0-bin.zip",jarSha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
        input=source.name,inputSha256=hashlib.sha256(source.read_bytes()).hexdigest(),snapshot="2025-01-01 Geofabrik; OpenStreetMap contributors, ODbL 1.0",
        extent=[101.6857,3.1324,101.6867,3.1334],geometry="KL Sentral station vicinity, complete ways crossing extract bounds may extend beyond this extent",
        format="glTF 2.0 binary",bytes=len(payload),meshCount=len(doc["meshes"]),nodes=len(doc["nodes"]),materials=len(doc.get("materials",[])),
        warnings=sum("WARNING" in line for line in log.splitlines()),geometryErrors=sum(line.startswith("ERROR") for line in log.splitlines()),
        result="A single small complete-way area produces a large detailed mesh. The converter reports incomplete wall tops and empty geometry for individual objects. Keep the urban rendering on regional tiles and reuse compact station/landmark meshes. This diagnostic excludes style textures and is not a surveyed height reference.",
        verify="python scripts/ingest_osm2world.py PATH_TO_UNPACKED_OSM2WORLD --java PATH_TO_JAVA_21")
    a.report.parent.mkdir(parents=True,exist_ok=True);a.report.write_text(json.dumps(result,indent=2)+"\n");print(result)
