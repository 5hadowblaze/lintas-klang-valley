"""Package the browser edition at a GitHub Pages project path."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist-pages"
BASE = os.environ.get("PAGES_BASE", "/lintas-klang-valley/")
PYTHON = ROOT / ".venv/bin/python"


def gallery(site):
    dest = site / "review"
    files = subprocess.check_output(["git", "ls-files", "-z", "evidence"], cwd=ROOT)
    for entry in files.split(b"\0"):
        if entry:
            src = Path(os.fsdecode(entry))
            out = dest / src.relative_to("evidence")
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / src, out)
    index = dest / "index.html"
    index.write_text(index.read_text().replace('href="/"', 'href="../"').replace(
        '</nav>', ' · <a href="../DATA-LICENSES.md">Map and recording credits</a></nav>'))
    review = dest / "REVIEW.md"
    review.write_text(review.read_text().replace("](/review/)", "](./)").replace("](/", "](../"))


def main():
    if not re.fullmatch(r"/(?:[a-zA-Z0-9._-]+/)*", BASE):
        raise SystemExit("Set PAGES_BASE to / or a project directory such as /lintas-klang-valley/.")
    python = str(PYTHON) if PYTHON.exists() else sys.executable
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".cache-pages-") as temp:
        site = Path(temp) / "site"
        subprocess.run([str(ROOT / "node_modules/.bin/vite"), "build", "--base", BASE,
                        "--outDir", str(site)], cwd=ROOT, env={**os.environ, "VITE_PAGES": "true"}, check=True)
        for script, args in (
            ("pages_publication.py", [site]),
            ("pages_snapshots.py", [site / "pages-data"]),
            ("build_pages_model.py", ["--output", site / "pages-model"]),
            ("pages_map.py", [site]),
        ):
            subprocess.run([python, str(ROOT / "scripts" / script), *map(str, args)], cwd=ROOT, check=True)
        shutil.copytree(ROOT / "sources/templates", site / "pages-data/templates")
        gallery(site)
        (site / ".nojekyll").touch()
        if OUTPUT.exists():
            shutil.rmtree(OUTPUT)
        site.rename(OUTPUT)
    print(f"GitHub Pages build ready at {OUTPUT} for {BASE}")


if __name__ == "__main__":
    main()
