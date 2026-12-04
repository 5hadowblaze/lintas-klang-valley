"""Install the pinned public MATSim binary distribution into a project-local runtime."""
import argparse, hashlib, os, shutil, sys, tempfile, urllib.request, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.config import ROOT
from model.native import RUNTIME_URL
SHA256="ca7f0182324bb2c9e63a73a260599f94ed0fc473384d1b0793744f5bca84ff5b"
def install(target,archive=None):
    target.mkdir(parents=True,exist_ok=True)
    install_dir=target/"matsim-2025.0"
    if install_dir.exists():
        if (install_dir/"matsim-2025.0.jar").is_file() and (install_dir/"libs").is_dir():return install_dir
        raise FileExistsError(f"Existing incomplete runtime at {install_dir}")
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        work=Path(tmp)
        if archive is None:
            archive=work/"release.zip"
            with urllib.request.urlopen(RUNTIME_URL,timeout=120) as response,archive.open("wb") as dest:shutil.copyfileobj(response,dest)
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=SHA256:raise ValueError("MATSim release checksum mismatch")
        with zipfile.ZipFile(archive) as z:
            for entry in z.namelist():
                p=Path(entry)
                if p.is_absolute() or ".." in p.parts:raise ValueError("Invalid release archive member")
                if not p.parts or p.parts[0]!="matsim-2025.0":continue
                if p.name in ("matsim-2025.0.jar","COPYING","LICENSE","WARRANTY","README.txt") or "libs" in p.parts:z.extract(entry,work)
        (work/"matsim-2025.0").rename(install_dir)
    return install_dir
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--target",type=Path,default=ROOT/".runtime");p.add_argument("--archive",type=Path)
    a=p.parse_args();print(install(a.target,a.archive))
