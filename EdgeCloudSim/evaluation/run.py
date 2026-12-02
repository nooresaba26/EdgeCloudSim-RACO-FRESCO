"""Compile the supplied EdgeCloudSim scenario and run matched, isolated JVMs."""
import argparse
import csv
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MAIN = "edu.boun.edgecloudsim.applications.tutorial3.RacoScenario"
JAVA = ["java", "-XX:ActiveProcessorCount=1", "-XX:TieredStopAtLevel=1", "-Xms16m", "-Xmx160m"]
FULL, DEFAULT, TWO = "RACO", "FRESCO_k5", "FRESCO_k2"
SENS = {"FRESCO_k2_fallback", "FRESCO_k2_verified", "FRESCO_k1"}
POLICIES = {
    FULL: ["-Draco.policy=FULL"],
    DEFAULT: ["-Draco.policy=FRESCO", "-Dfresco.k=5"],
    TWO: ["-Draco.policy=FRESCO", "-Dfresco.k=2"],
    "FRESCO_k1": ["-Draco.policy=FRESCO", "-Dfresco.k=1"],
    "FRESCO_k2_fallback": ["-Draco.policy=FRESCO", "-Dfresco.k=2", "-Dfresco.fallback=true"],
    "FRESCO_k2_verified": ["-Draco.policy=FRESCO", "-Dfresco.k=2", "-Dfresco.requireCorrect=true"],
}
def design():
    cells = {(n, 3, "SEVERE") for n in (6, 12, 24, 36)}
    cells.update((12, d, "SEVERE") for d in (0, 1, 3, 6))
    cells.update((12, 3, f) for f in ("NORMAL", "MILD", "SEVERE"))
    for n, d, f in sorted(cells):
        for p in POLICIES:
            if p in SENS and (n != 12 or f != "SEVERE"): continue
            if p == "FRESCO_k1" and d != 3: continue
            yield p, n, d, f

def key(c):
    p,n,d,f = c
    return f"{p}_n{n}_d{d}_{f}"

def run_case(cp, out, c, seed):
    policy,n,d,f = c
    dest = out/"raw"/key(c)/f"seed-{seed}.csv.gz"
    if dest.is_file(): return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        trace = Path(tmp)/"tasks.csv"
        args = [*JAVA, *POLICIES[policy], f"-Dedgecloudsim.seed={seed}", f"-Draco.tasks={trace}",
                f"-Draco.devices={n}", f"-Draco.feedback={d}", f"-Draco.fault={f}", "-cp", cp, MAIN]
        proc = subprocess.run(args, cwd=REPO, capture_output=True, text=True)
        if proc.returncode or not trace.exists(): raise RuntimeError(proc.stderr + proc.stdout[-2000:])
        with trace.open(newline="") as fh: rows = list(csv.DictReader(fh))
        a = sum(r["host"] != "" for r in rows)
        ok = sum(r["terminal"] == "OK" for r in rows)
        cap = sum(r["terminal"] == "CAP_FULL" for r in rows)
        summary = (f"Offered={len(rows)} Assigned={a} Accepted={ok} Failed={a-ok} "
                   f"NoFeasible={len(rows)-a-cap} CapFull={cap} Pending=0")
        if summary not in proc.stdout.splitlines(): raise ValueError((key(c),seed,summary))
        compressed = Path(tmp)/"out.gz"
        with trace.open("rb") as src, compressed.open("wb") as out_stream:
            with gzip.GzipFile(filename="", fileobj=out_stream, mode="wb", compresslevel=5, mtime=0) as z:
                shutil.copyfileobj(src,z)
        compressed.replace(dest)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan","pilot","all"])
    parser.add_argument("--out", type=Path, default=REPO.parent/"rerun")
    parser.add_argument("--jobs", type=int, default=2)
    a = parser.parse_args()
    if a.jobs < 1: parser.error("jobs must be positive")
    cells = list(design())
    if a.mode=="plan":
        print(len(cells),"settings x 30 seeds =",30*len(cells),"runs")
        return
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jars = sorted((REPO/"lib").glob("*.jar"))
    cfg = sorted((REPO/"scripts/thesis_manual/config").glob("*"))
    inputs = sorted((REPO/"src").rglob("*.java")) + jars + cfg + [Path(__file__).resolve()]
    hashes = {}
    for path in inputs:
        data = path.read_bytes()
        if path.suffix != ".jar": data = data.replace(b"\r\n",b"\n")
        hashes[str(path.relative_to(REPO).as_posix())] = hashlib.sha256(data).hexdigest()
    version = subprocess.run(["java","-version"],capture_output=True,text=True,check=True).stderr.strip()
    signature = dict(java=version, hashes=hashes)
    stamp = out/"run_version.json"
    if stamp.exists() and signature != json.loads(stamp.read_text()):
        raise ValueError("Source or Java version changed. Choose a fresh output directory.")
    stamp.write_text(json.dumps(signature,indent=2))
    (out/"host.json").write_text(json.dumps(dict(platform=platform.platform(),python=sys.version),indent=2))
    build = out/".build"
    build.mkdir(exist_ok=True)
    cp = os.pathsep.join(map(str,[build,*jars]))
    subprocess.run([*JAVA,"-m","jdk.compiler/com.sun.tools.javac.Main","-encoding","UTF-8",
                    "-sourcepath",str(REPO/"src"),"-cp",cp,"-d",str(build),
                    str(REPO/"src"/(MAIN.replace(".","/")+".java"))],check=True,cwd=REPO)
    seeds = range(1001,1031)
    if a.mode=="pilot":
        cells = [(p,12,3,"SEVERE") for p in POLICIES]
        seeds = [42]
        out = out/"pilot"
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        jobs = [pool.submit(run_case,cp,out,c,s) for c in cells for s in seeds]
        for i,future in enumerate(as_completed(jobs),1):
            future.result()
            if i%100==0 or i==len(jobs): print(f"{i}/{len(jobs)}",flush=True)

if __name__ == "__main__": main()
