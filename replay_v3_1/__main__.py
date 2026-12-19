"""With no remote calls: check the released ledger, or fully rerun to a fresh directory."""
import argparse
import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from blind_v3.trial import TASKS, MODELS, read as archive
from env_v3_1.audit import audit
from env_v3_1.score import evaluate
from . import trial, calibrate, challenge, witness, develop
from .common import HERE, ROOT, digest, dump, read, require
from .analyze import analyze

OUT = HERE/"results"


def run_all(dest):
    trial.check_source()
    dest.mkdir(exist_ok=False)
    with ProcessPoolExecutor(max_workers=3) as pool:
        extra = pool.submit(calibrate.build,dest)
        regression = pool.submit(witness.build,dest)
        choices = develop.fit(dest)
        trial_job = pool.submit(trial.build,dest,choices)
        stress = pool.submit(challenge.build,dest,choices)
        for job in (regression,extra,trial_job,stress):
            job.result()
    analyze(dest)
    check_ledger(dest)


def check_ledger(dest):
    trial.check_source()
    data = archive("inputs.json")
    lookup = {(x["task"],x["model"]):x for x in read(dest/"runs.csv") if x["mode"]=="normal"}
    require(set(lookup)=={(t,m) for t in TASKS for m in MODELS}, "incomplete runs")
    with gzip.open(dest/"ledger.jsonl.gz") as f:
        for line in f:
            x = json.loads(line)
            task, paths = x["task"], x["paths"]
            s,o,p = TASKS[task]
            w = data[s][o]["worlds"][0]
            expected = lookup.pop((task,x["model"]))
            require(digest(paths)==expected["trace"], "changed trace")
            require([r["status"] for r in paths]==[expected["slow"],expected["fast"]], "status")
            for r in paths:
                audit(w,r,p)
            observed = evaluate(w,paths,p)
            require(bool(observed)==bool(int(expected["valid"])), "feasibility")
            if observed:
                require(all(v==float(expected[k]) for k,v in observed.items()), "welfare")
    require(not lookup, "missing ledger")


def manifest(dest):
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    inputs = [HERE/"PLAN_zh.md", HERE/"CALIBRATION_zh.md", ROOT/"blind_v3/results/manifest.json",
              ROOT/"blind_v3/answers.json",ROOT/"blind_v3/sample.json",ROOT/"blind_v3/lock.json"]
    for folder in (HERE, ROOT/"env_v3_1",ROOT/"blind_v3"):
        inputs.extend(folder.glob("*.py"))
    return dict(inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                files={p.name:sha(p) for p in dest.iterdir() if p.is_file() and p.name!="manifest.json"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("check","verify","build"))
    parser.add_argument("--out",type=Path,help="Nonexistent output folder for build")
    args = parser.parse_args()
    if args.action=="build":
        if args.out is None:
            parser.error("build needs --out PATH")
        run_all(args.out)
        dump(args.out/"manifest.json",manifest(args.out))
    else:
        expected = json.loads((OUT/"manifest.json").read_text())
        require(manifest(OUT)==expected,"release drift")
        check_ledger(OUT)
        if args.action=="verify":
            with TemporaryDirectory() as tmp:
                target = Path(tmp)/"results"
                run_all(target)
                require(manifest(target)==expected,"replay mismatch")
    print(args.action, "OK")


if __name__=="__main__":
    main()
