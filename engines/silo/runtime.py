"""Install the published, SHA-256-locked SILO runtime and compile the KL event adapter."""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
CENTRAL="https://repo.maven.apache.org/maven2/"
SILO_VERSION="0.1.0-20251013.030032-22"
RESOURCES={
 "silo.jar":("https://dl.cloudsmith.io/public/msmobility/silo/maven/de/tum/bgu/msm/silo/siloCore/0.1.0-SNAPSHOT/siloCore-"+SILO_VERSION+".jar","7017cd5cda8371f21434ecca4e7833a685ae465edc749c4031822e6d61024b16"),
 "colt.jar":(CENTRAL+"net/sourceforge/parallelcolt/parallelcolt/0.10.1/parallelcolt-0.10.1.jar","55ef7949dc2728af53caa0f40a036458c8c860dee905dde7b13a5e7819dec907"),
 "guava.jar":(CENTRAL+"com/google/guava/guava/33.3.0-jre/guava-33.3.0-jre.jar","dfadc3bce3101eff1452aae47d7c833fee443b47bdf9ef13311b6c7cab663ddf"),
 "log-api.jar":(CENTRAL+"org/apache/logging/log4j/log4j-api/2.24.2/log4j-api-2.24.2.jar","0ca3ecbd4c315bdd5f2ef6af127712df718c78334cce5bf6fb7b4aa17fdab126"),
 "log-core.jar":(CENTRAL+"org/apache/logging/log4j/log4j-core/2.24.2/log4j-core-2.24.2.jar","7a7b90db866c86a1093b3fde758ca28398ebb2a533da0d79a30cc0a78506b9df"),
}
def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def classpath(project, *, fetch=False):
    import fcntl
    cache=Path(project)/".cache/silo-runtime";cache.mkdir(parents=True,exist_ok=True)
    with (cache/"build.lock").open("a+") as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        for name,(url,expected) in RESOURCES.items():
            path=cache/name
            if path.exists() and digest(path)==expected: continue
            if not fetch: raise FileNotFoundError("SILO runtime missing or changed. Run python engines/silo/run.py --install")
            with tempfile.NamedTemporaryFile(dir=cache) as tmp:
                subprocess.run(["curl","-fLsS","--retry","2","--max-time","90",url,"-o",tmp.name],check=True)
                if digest(tmp.name)!=expected:raise ValueError("Publisher checksum mismatch: "+name)
                # Keep the temporary file cleanup independent of the installed link.
                temp_path=path.with_suffix(".verified")
                import shutil
                shutil.copyfile(tmp.name,temp_path);os.replace(temp_path,path)
        adapter=HERE/"KlangHousing.java"
        classes=cache/("classes-"+digest(adapter)[:16])
        if not (classes/"ready").exists():
            classes.mkdir(exist_ok=True)
            subprocess.run(["javac","--release","17","-cp",str(cache/"silo.jar"),"-d",str(classes),str(adapter)],check=True)
            (classes/"ready").touch()
    return os.pathsep.join(map(str,[classes,*(cache/k for k in RESOURCES)]))
