#!/usr/bin/env bash
set -euo pipefail
# Run from the project root with go-pmtiles 1.31.2 on PATH.
mkdir -p public/city
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
pmtiles extract https://build.protomaps.com/20250602.pmtiles "$scratch/klang-valley.pmtiles" --bbox=100.95,2.43,102.10,3.65 --maxzoom=15 --download-threads=6
pmtiles extract https://download.mapterhorn.com/planet.pmtiles "$scratch/relief.pmtiles" --bbox=100.91,2.42,102.11,3.67 --maxzoom=11 --download-threads=3
for archive in klang-valley relief; do
  pmtiles verify "$scratch/$archive.pmtiles"
done
python3 - "$scratch" <<'PY'
from pathlib import Path
import hashlib, json, sys
manifest=json.loads(Path("public/city/manifest.json").read_text())
scratch=Path(sys.argv[1])
for name in ["klang-valley.pmtiles","relief.pmtiles"]:
    sha=hashlib.sha256((scratch/name).read_bytes()).hexdigest()
    if sha != manifest["assets"][name]["sha256"]:
        raise SystemExit(f"{name}: changed publisher snapshot ({sha}); review vintage before replacing the local archive")
for name in ["klang-valley.pmtiles","relief.pmtiles"]:
    (scratch/name).replace(Path("public/city")/name)
PY
