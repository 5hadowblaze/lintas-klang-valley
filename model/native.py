"""Run an isolated, version-pinned native assignment job. The web queue owns job state."""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from .config import ROOT

MATSIM_RELEASE="2025.0"
RUNTIME_URL="https://github.com/matsim-org/matsim-libs/releases/download/2025.0/matsim-2025.0-release.zip"

def runtime_info(jar=None,java=None):
    jar=Path(jar or os.environ.get("KV_MATSIM_JAR",ROOT/".runtime/matsim-2025.0/matsim-2025.0.jar")).expanduser().resolve()
    configured=os.environ.get("KV_JAVA") or (str(Path(os.environ["JAVA_HOME"])/"bin/java") if os.environ.get("JAVA_HOME") else None)
    java=java or configured or shutil.which("java")
    version="";compatible=False
    if java:
        try:
            check=subprocess.run([str(java),"-version"],capture_output=True,text=True,timeout=8)
            version=(check.stderr or check.stdout).splitlines()[0]
            import re
            match=re.search(r'version "(\d+)',version);compatible=bool(match and int(match[1])>=21 and check.returncode==0)
        except (OSError,subprocess.TimeoutExpired,IndexError):pass
    return {"available":bool(jar.is_file() and (jar.parent/"libs").is_dir() and compatible),"release":MATSIM_RELEASE,
            "jar":str(jar),"java":str(java) if java else None,"javaVersion":version,
            "requires":"MATSim 2025.0 JAR and adjacent libs, Java 21+","profiles":{"regional":.0005,"higher":.002}}

def run_job(scenario,work_dir,rate=.0005,*,jar=None,java=None,timeout=900,transit=True):
    """Create XML inputs, execute QSim, then atomically publish parsed native event products."""
    from scripts.model_matsim import build,extract
    if isinstance(rate,bool) or rate not in (.0005,.002):raise ValueError("Supported native rates are 0.0005 and 0.002")
    deps=runtime_info(jar,java)
    if not deps["available"]:raise RuntimeError("Native engine unavailable. "+deps["requires"]+". Set KV_MATSIM_JAR and KV_JAVA.")
    folder=Path(work_dir).expanduser().resolve();folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):raise FileExistsError(f"Native job directory is not empty: {folder}")
    build(scenario,folder,rate)
    if transit:
        from scripts.model_native_transit import attach_transit
        attach_transit(scenario,folder,rate)
    log=folder/"console.log"
    def execute():
        with log.open("w") as stream:
            try:
                ret=subprocess.run([deps["java"],"-Xmx1800m","-Dmatsim.preferLocalDtds=true","-cp",deps["jar"],
                                "org.matsim.core.controler.Controler","config.xml"],cwd=folder,stdout=stream,stderr=subprocess.STDOUT,timeout=timeout)
            except subprocess.TimeoutExpired as e:
                raise RuntimeError(f"MATSim exceeded {timeout} seconds. Inspect {log}.") from e
        if ret.returncode:
            raise RuntimeError(f"MATSim exited {ret.returncode}. Inspect {log}.")
    execute()
    recovery=[]
    if transit:
        from scripts.model_recover import recover
        for attempt in (1,2,3):
            changed=recover(folder,attempt)
            if not changed:break
            recovery.extend(changed);execute()
    pending=folder/"result.pending.json";extract(folder,pending)
    import json
    report=json.loads(pending.read_text())
    if report["stuck"] or report["arrivals"]<report["inputPlans"]:report["quality"]="incomplete arrivals"
    else:report["quality"]="all sampled road plans arrived"
    if transit:
        from scripts.model_native_transit import summarize_transit
        report["transit"]=summarize_transit(folder)
        from collections import Counter
        completed=report["transit"]["completedPassengerPlans"]
        report["transit"]["recovery"]={"decision":"After an unsuccessful native boarding, replay the completed stages on fixed supply; wait 20–35 minutes, then walk up to 2.2 km or use a priced ride within an assumed RM18/35/70 budget. Defer unaffordable destinations.",
            "persons":len(set(r["personId"] for r in recovery)),"dispositions":dict(Counter(r["mode"] for r in recovery)),
            "attempts":max((r["attempt"] for r in recovery),default=0),"estimatedRideFaresRM":round(sum(r["estimatedFareRM"] for r in recovery),2),"examples":recovery[:12],
            "evidence":"attempt-N/recovery.json and retained initial output events","limitation":"Recovery ride duration is an estimated door-to-door time. Linked native taxi drivers contribute road movements independently."}
        if report["stuck"]:report["quality"]="some sampled road plans did not arrive"
        elif report["transit"]["stuckPassengerPlans"]:report["quality"]="some sampled transit passengers remain waiting"
        elif completed<report["transit"]["passengerPlans"]:report["quality"]="some desired destinations were deferred after missed boardings"
        else:report["quality"]="all road and public transport passenger plans reached their destinations"
    report["runtime"]={"release":deps["release"],"javaVersion":deps["javaVersion"],"jarSHA256":hashlib.sha256(Path(deps["jar"]).read_bytes()).hexdigest()}
    pending.write_text(json.dumps(report,separators=(",",":")));pending.replace(folder/"result.json")
    return report
