"""Check the nine recorded sequences and write findings next to their source evidence."""

import argparse
import json
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("series", type=Path)
args = parser.parse_args()
root = args.series
movies = sorted(root.glob("0*.mp4"))
if len(movies) != 9:
    raise ValueError("Expected eight desktop sequences and one native portrait sequence")

records = []
for movie in movies:
    metadata = json.loads(movie.with_suffix(".json").read_text())
    trace = json.loads(movie.with_suffix(".frames.json").read_text())
    if metadata["issue"] or metadata["errors"]:
        raise ValueError(f"{movie.name}: browser/recording error")
    media = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height:format=duration",
        "-of", "json", str(movie),
    ]))
    stream = media["streams"][0]
    dimensions = [metadata["viewport"][axis] for axis in ("width", "height")]
    assert [stream["width"], stream["height"]] == dimensions
    assert stream["codec_name"] == "h264"
    probes = [p for p in trace["followed"] if p["t"] + trace["offsetFromClipMs"] >= 0]
    outside = [p for p in probes if not p["safeFrame"]]
    assert not outside, (movie.name, outside[:2])
    events = {e["event"]: e["view"] for e in metadata["events"]}
    if movie.stem == "02-transfers":
        assert events["Board train"]["map"]["followed"]["mode"] == "rail"
        destination = events["Destination"]["map"]["followed"]
        assert destination["phase"] == "arrived"
        entrance = [101.6954105, 3.1451617]
        assert max(abs(a-b) for a,b in zip(destination["coordinates"], entrance)) < 0.00001
    if movie.stem == "07-comparison":
        for state in events.values():
            if state.get("compare"):
                first, second = state["camera"], state["otherCamera"]
                for field in ("elevation", "zoom", "pitch", "bearing"):
                    assert abs(first[field] - second[field]) < 0.025, (movie.name, field)
                assert max(abs(a-b) for a,b in zip(first["center"],second["center"])) < 0.00001
        assert events["Evening peak"]["period"] == "pm"
        assert events["Scrub backward"]["period"] == "am"
    if movie.stem == "08-recovery":
        assert "Desktop restored" in events
        before, after = (events[k]["map"] for k in ("Saved GPS snapshot", "Interrupted refresh retains positions"))
        assert before["observedVehicles"] == after["observedVehicles"] > 0
        for field in ("id", "coordinates"):
            assert before["followed"][field] == after["followed"][field]
    records.append({
        "movie": movie.name, "build": metadata["build"], "runId": metadata["runId"],
        "durationSeconds": float(media["format"]["duration"]), "size": dimensions,
        "followedSamples": len(probes), "outsideSafeFrame": len(outside),
        "capturedSourceFrames": metadata["capturedSourceFrames"],
    })

assert len({r["build"] for r in records}) == len({r["runId"] for r in records}) == 1
print(json.dumps(records, indent=2))
