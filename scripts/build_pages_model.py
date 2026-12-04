"""Build a self-contained same-origin regional model for static web deployment."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
VENDOR=ROOT/"sources/vendor"
PYODIDE="314.0.8"
ARCHIVES={
    "pyodide":("pages_model_pyodide_314.0.8.tgz","9a52704e0ae5b07aaacb8e4fed9f1658e8024694a078695ea45ac79dee4cefcb"),
    "hyparquet":("pages_model_hyparquet_1.34.1.tgz","8050b6ce8be0103c9495539334dad851fe68bbed815ad8cdf8da7d34965c47d9"),
    "codecs":("pages_model_hyparquet_compressors_1.1.3.tgz","8aa221143ee6a96631e8fa03c16a27a64da289f7c2892acabe0d8b77b16c00a7"),
    "fzstd":("pages_model_fzstd_0.1.1.tgz","5ed2ee2d3439067be211d0093292c708a831045372342c897437e5a4997c45c5")
}
RUNTIME={"pyodide.mjs","pyodide.asm.mjs","pyodide.asm.wasm","pyodide-lock.json","python_stdlib.zip","package.json"}
DERIVED=("connectors","transit","airport","feeder-matches","active","matsim-baseline","matsim-kajang-feeder","r5-baseline","r5-double-feeder")


def build(output):
    output.mkdir(parents=True,exist_ok=True)
    runtime=output/"runtime";runtime.mkdir(exist_ok=True)
    for name,(file,expected) in ARCHIVES.items():
        archive=VENDOR/file
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=expected:raise ValueError("Incorrect archive checksum: "+file)
        with tarfile.open(archive,"r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile() or not member.name.startswith("package/"):continue
                path=Path(member.name.removeprefix("package/"))
                if path.is_absolute() or ".." in path.parts:raise ValueError("Unexpected archive path")
                if name=="pyodide":
                    if str(path) not in RUNTIME:continue
                    target=runtime/path
                else:
                    if path.name!="LICENSE":continue
                    target=output/"parquet"/name/path
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open("wb") as dest:shutil.copyfileobj(tf.extractfile(member),dest)
    shutil.copyfile(VENDOR/"pages_model_pyodide_LICENSE",runtime/"LICENSE")
    shutil.copyfile(VENDOR/"pages_model_parquet.mjs",output/"parquet/reader.mjs")
    if any(not (runtime/f).is_file() for f in RUNTIME):raise ValueError("Missing Pyodide bootstrap file")
    modules=sorted(p for p in (ROOT/"model").glob("*.py") if p.name!="native.py")
    paths=modules+[ROOT/"model"/f for f in ("parameters.json","gateways.json")]
    paths.extend(ROOT/f"model/derived/{name}.json" for name in DERIVED)
    paths.extend(ROOT/path for path in ("scripts/pages_model.py","server/evidence.py","server/road_views.py","sources/imports.py","engines/population.py","public/data/zones.json"))
    package=output/"regional.zip"
    with ZipFile(package,"w",ZIP_DEFLATED,compresslevel=9) as z:
        for path in sorted(paths):
            entry=ZipInfo(path.relative_to(ROOT).as_posix(),date_time=(2025,10,15,0,0,0))
            entry.compress_type=ZIP_DEFLATED
            z.writestr(entry,path.read_bytes(),compresslevel=9)
    digest=hashlib.sha256(package.read_bytes()).hexdigest()
    manifest={"schema":1,"runtimeVersion":PYODIDE,"model":"regional.zip","modelSha256":digest,"modelBytes":package.stat().st_size,
              "files":[p.relative_to(ROOT).as_posix() for p in sorted(paths)],"runtimeFiles":sorted(RUNTIME),"runtimeLicense":"MPL-2.0",
              "runtimeSource":"https://github.com/pyodide/pyodide/tree/314.0.8","parquetReader":"hyparquet 1.34.1",
              "runtimeArchives":{name:{"file":file,"sha256":sha} for name,(file,sha) in ARCHIVES.items()}}
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(f"Browser model {digest} · {package.stat().st_size:,} bytes · Pyodide {PYODIDE}")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True,help="The pages-model directory under the deployed web root")
    build(p.parse_args().output)
