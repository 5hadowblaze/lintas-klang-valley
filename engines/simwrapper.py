"""Publish standard SimWrapper dashboard YAML and inputs for the regional replay."""

import csv
import json
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model import simulate

r = simulate()
folder = ROOT / "public/simwrapper"
folder.mkdir(parents=True, exist_ok=True)


def write(name, rows):
    with (folder / name).open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)


write(
    "mode-share.csv",
    [
        {
            "mode": x["mode"],
            "person_journeys": x["journeys"],
            "share_pct": round(x["share"] * 100, 4),
        }
        for x in r["modeShares"]
    ],
)
held = json.loads((ROOT / "public/diagnostics/validation.json").read_text())
write(
    "heldout.csv",
    [
        {
            "authority": k,
            "heldout_observed_gate_trips": v["observedGateTrips"],
            "heldout_modelled_gate_trips": v["modelled"],
            "mean_bias": v["meanBias"],
        }
        for k, v in held["heldoutByOriginAuthority"].items()
    ],
)
dashboard = {
    "header": {
        "title": "Klang Valley mobility",
        "description": "15 October 2025 · " + r["runId"],
    },
    "layout": {
        "modes": [
            {
                "type": "bar",
                "title": "Daily person journeys by primary mode",
                "dataset": "mode-share.csv",
                "x": "mode",
                "columns": ["person_journeys"],
            }
        ],
        "validation": [
            {
                "type": "table",
                "title": "Reserved Rapid Rail gate pairs by authority of entry",
                "dataset": "heldout.csv",
            }
        ],
    },
}
(folder / "dashboard-1.yaml").write_text(yaml.safe_dump(dashboard, sort_keys=False))
