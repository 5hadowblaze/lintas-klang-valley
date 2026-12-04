"""Apply Lintas public-data rules to a staged public/ directory or built site."""

import argparse
import json
from pathlib import Path

KRI_TERMS = "https://www.krinstitute.org/term-of-services"
KRI_SOURCE = "https://www.krinstitute.org/publications/gklmob"


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                               allow_nan=False) + "\n", encoding="utf-8")


def aggregate_bus_analysis(value):
    for field in ("examples", "cherasKajangNamedStopExample", "dataFile"):
        value.pop(field, None)
    value["rowAccess"] = "The original held-out passage rows are excluded from this public snapshot."
    value["historicDataSource"] = KRI_SOURCE
    return value


def filter_public(directory):
    root = directory.resolve()
    def read(relative):
        return json.loads((root / relative).read_text(encoding="utf-8"))
    # Require known Lintas inputs before applying any changes to the supplied directory.
    register = read("data/sources.json")
    analysis = read("diagnostics/bus-holdout.json")
    archive = read("data/observed-20251015.json")
    if not {"kricity", "krifeeder"}.issubset({entry["id"] for entry in register}):
        raise ValueError("Expected a staged Lintas public data tree")
    for entry in register:
        if entry["id"] in {"kricity", "krifeeder"}:
            entry.update(
                status="aggregate analysis only",
                license="Original Rapid KL feed: CC BY 4.0. KRI archive: publisher permission required for redistribution.",
                publicationTerms=KRI_TERMS, publisherPage=KRI_SOURCE,
                transformation="The public app retains our aggregate moving-speed and held-out travel-time analysis.",
                limitations="The historical row archive is excluded. Missing coverage has no implication for service availability.",
                files=["bus-operations.json"]
            )
    compact = {key: archive[key] for key in ("source", "date", "timezone", "crs", "start", "endExclusive", "units")}
    compact.update(status="not redistributed", observations=[], publisherPage=KRI_SOURCE, publicationTerms=KRI_TERMS,
                   limits="The public site includes aggregated historical bus evidence. Row-level KRI records are unavailable here.")
    dump(root / "data/observed-20251015.json", compact)
    dump(root / "diagnostics/bus-holdout.json", aggregate_bus_analysis(analysis))
    dump(root / "data/sources.json", register)
    (root / "diagnostics/bus-holdout.parquet").unlink(missing_ok=True)
    snapshot = root / "pages-data/diagnostics.json"
    if snapshot.is_file():
        diagnostics = read("pages-data/diagnostics.json")
        if "bus-holdout" in diagnostics:
            cleaned = dict(diagnostics["bus-holdout"])
            aggregate_bus_analysis(cleaned)
            if cleaned != diagnostics["bus-holdout"]:
                raise ValueError("Regenerate pages-data with scripts/pages_snapshots.py before publishing.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path,
                        help="Staged public asset folder or Vite dist. Rewrites public metadata and drops restricted rows.")
    args = parser.parse_args()
    filter_public(args.directory)
    print("Public source register, historical availability and aggregate bus reports checked.")
