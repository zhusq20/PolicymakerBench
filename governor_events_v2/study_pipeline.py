"""Durable three-provider pilot -> verification -> formal evaluation pipeline."""

import json
from pathlib import Path
import subprocess
import sys
import time

from . import study, study_formal

ROOT = study.DEFAULT.parent


def stage(module, output):
    processes = {}
    for model in study.MODELS:
        logfile = output / f"{model}.log"
        logfile.parent.mkdir(parents=True, exist_ok=True)
        with logfile.open("a") as stream:
            proc = subprocess.Popen([sys.executable,"-u","-B","-m",module,"collect",
                "--output",str(output),"--model",model],stdout=stream,stderr=subprocess.STDOUT,
                cwd=study.ROOT)
        processes[model] = proc
    while any(proc.poll() is None for proc in processes.values()):
        study.write(ROOT / "pipeline_status.json",dict(updated=study.now(),stage=module,
            output=str(output),processes={name:dict(pid=proc.pid,exit_code=proc.poll()) for name,proc in processes.items()}))
        time.sleep(10)
    failures = {name:proc.returncode for name,proc in processes.items() if proc.returncode}
    if failures:
        study.write(ROOT / "pipeline_status.json",dict(updated=study.now(),stage=module,
            state="transport_or_execution_failure",failures=failures,automatic_retry=False))
        raise RuntimeError(f"Inspect failed workers before resuming: {failures}")


def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    with study.exclusive(ROOT / "pipeline.lock"):
        if not (study.DEFAULT / "lock.json").exists():
            study.freeze(study.DEFAULT)
        stage("governor_events_v2.study",study.DEFAULT)
        pilot = study.verify(study.DEFAULT)
        if not pilot["configured_pilot_passed"]:
            raise RuntimeError("Pilot acceptance failed")
        print("All six pilot paths passed exact replay; freezing formal evaluation",flush=True)
        if not (study_formal.DEFAULT / "lock.json").exists():
            study_formal.freeze(study_formal.DEFAULT,study.DEFAULT)
        stage("governor_events_v2.study_formal",study_formal.DEFAULT)
        completed = study_formal.verify(study_formal.DEFAULT)
        if set(completed.values()) != {48}:
            raise RuntimeError("Formal evaluation incomplete")
        study.write(ROOT / "pipeline_status.json",dict(updated=study.now(),state="complete",
                                                       completed_tasks=completed))
        print(json.dumps(completed),flush=True)


if __name__ == "__main__":
    main()
