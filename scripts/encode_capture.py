"""Encode clocked browser screenshots and preserve the complete viewport through desktop/mobile resize."""

import argparse
import json
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("movie", type=Path)
args = parser.parse_args()
spec = json.loads((args.folder / "capture.json").read_text())
frames = spec["frames"]
w = spec["viewport"]["width"]
h = spec["viewport"]["height"]
commands = ["ffconcat version 1.0"]
backdrop = None
for i, record in enumerate(frames):
    source = args.folder / record["file"]
    with Image.open(source) as im:
        if im.size != (w, h) and im.size != (420, 800):
            raise ValueError(
                f"Unexpected viewport {im.size}, expected {(w, h)} or the scripted 420×800 resize"
            )
        if im.size != (w, h):
            if backdrop is None:
                backdrop = Image.new("RGB", (w, h), "#263832")
                if i:
                    with Image.open(args.folder / frames[i - 1]["file"]) as last:
                        if last.size == (w, h):
                            backdrop = ImageEnhance.Brightness(
                                last.filter(ImageFilter.GaussianBlur(14))
                            ).enhance(0.3)
            canvas = backdrop.copy()
            x = (w - im.width) // 2
            y = (h - im.height) // 2
            canvas.paste(im, (x, y))
            ImageDraw.Draw(canvas).text(
                (x, y + im.height + 8),
                f"Browser resized to {im.width} × {im.height} · recorded viewport",
                fill="#f4f8f1",
            )
            canvas.save(source, quality=92)
        else:
            backdrop = None
    end = frames[i + 1]["ms"] if i + 1 < len(frames) else spec["endMs"]
    commands.extend(
        [
            f"file '{source.name}'",
            f"duration {max(0.001, (end - record['ms']) / 1000):.5f}",
        ]
    )
commands.append(f"file '{frames[-1]['file']}'")
sequence = args.folder / "frames.txt"
sequence.write_text("\n".join(commands) + "\n")
subprocess.run(
    [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(sequence),
        "-vf",
        "fps=25,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-movflags",
        "+faststart",
        str(args.movie),
    ],
    check=True,
)
