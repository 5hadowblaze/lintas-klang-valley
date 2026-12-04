"""Decode whole-shot overviews plus adjacent frames around each logged event."""

import argparse
import json
import math
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("shots", nargs="*")
args = parser.parse_args()
base = args.folder
out = base / "frames"
out.mkdir(exist_ok=True)
for meta_file in sorted(base.glob("*.json")):
    meta = json.loads(meta_file.read_text())
    if "video" not in meta or (args.shots and meta_file.stem not in args.shots):
        continue
    video = base / meta["video"]
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=avg_frame_rate,nb_frames",
                "-of",
                "json",
                str(video),
            ]
        )
    )
    duration = float(probe["format"]["duration"])
    fps = probe["streams"][0]["avg_frame_rate"]

    def render(times, label, width=330, cols=4):
        h = round(width * meta["viewport"]["height"] / meta["viewport"]["width"])
        canvas = Image.new(
            "RGB", (width * cols, (h + 19) * math.ceil(len(times) / cols)), "#f4f5ef"
        )
        draw = ImageDraw.Draw(canvas)
        for i, t in enumerate(times):
            raw = subprocess.check_output(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-ss",
                    str(t),
                    "-i",
                    str(video),
                    "-vf",
                    f"scale={width}:{h}",
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            if len(raw) != width * h * 3:
                continue
            x = i % cols * width
            y = i // cols * (h + 19)
            canvas.paste(Image.frombytes("RGB", (width, h), raw), (x, y))
            draw.text((x + 4, y + h + 2), f"{t:06.2f} s", fill="#18251a")
        canvas.save(out / (video.stem + "-" + label + ".jpg"), quality=86)

    times = [float(t) for t in range(math.ceil(duration))] + [max(0, duration - 0.08)]
    render(times, "sequence")
    moments = []
    for event in meta["events"]:
        if event["event"] in ("End", "Regional opening", "Map and model ready"):
            continue
        # Contiguous 25 fps capture frames after the logged event, independent of rAF timings.
        t = min(duration - 0.2, max(0, event["seconds"]))
        moments.extend([t + j * 0.04 for j in range(4)])
    if moments:
        render(moments, "events", 280, 4)
    (out / (video.stem + "-timing.json")).write_text(
        json.dumps(
            {
                "durationSeconds": duration,
                "captureFrameRate": fps,
                "wholeShotSampleSeconds": times,
                "eventFrameSeconds": moments,
                "log": meta["events"],
            },
            indent=2,
        )
    )
