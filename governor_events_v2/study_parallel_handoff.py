"""Hand off only at verified durable checkpoints, with no request in flight."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from . import study_formal as formal
from .study import ROOT, digest, now, read, write


def children(pid):
    return (Path(f"/proc/{pid}/task/{pid}/children").read_text().strip().split())


def state(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]


def durable(base):
    if any(base.rglob("*.tmp")):
        return False
    if any(not p.with_name("answer.json").exists() for p in base.glob("*/q*/request.json")):
        return False
    return all(read(p).get("state") == "saved" for p in base.glob("*/q*/attempt-*.json"))


def checkpoint(pid, base, timeout=120):
    deadline = time.monotonic() + timeout
    stopped = False
    try:
        while time.monotonic() < deadline:
            if children(pid):
                time.sleep(0.01)
                continue
            os.kill(pid, signal.SIGSTOP)
            stopped = True
            while state(pid) not in ("T", "t"):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Worker did not stop")
                time.sleep(0.002)
            # Check AFTER the worker has stopped, so the no-request condition cannot race.
            if not children(pid) and durable(base):
                return
            os.kill(pid, signal.SIGCONT)
            stopped = False
            time.sleep(0.005)
        raise TimeoutError("No safe saved-answer boundary observed")
    except BaseException:
        if stopped:
            os.kill(pid, signal.SIGCONT)
        raise


def validate_command(pid, required):
    words = Path(f"/proc/{pid}/cmdline").read_bytes().decode().split("\0")
    if any(word not in words for word in required):
        raise ValueError(f"PID {pid} is not the expected study process")


def main():
    out = formal.DEFAULT.resolve()
    root = out.parent
    formal.check_lock(out)
    status = read(root / "pipeline_status.json")
    if status.get("scheduler") or status.get("stage") != "governor_events_v2.study_formal":
        raise ValueError("Expected the original serial formal collectors")
    supervisor = read(root / "supervisor.json")["pid"]
    validate_command(supervisor, ["governor_events_v2.study_pipeline"])
    workers = {m:p["pid"] for m,p in status["processes"].items()}
    for model,pid in workers.items():
        validate_command(pid, ["governor_events_v2.study_formal", "collect", "--model", model])
    stopped = []
    os.kill(supervisor, signal.SIGSTOP)
    try:
        for model,pid in workers.items():
            checkpoint(pid, out / model)
            stopped.append(pid)
            print(f"{model}: durable checkpoint; no request in flight", flush=True)
        files = [p for model in workers for p in (out/model).rglob("*.json")]
        preserved = {str(p.relative_to(out)):digest(p) for p in files}
        record = dict(checked=now(), reason="User requested parallel independent episodes",
            original_supervisor=supervisor, original_workers=workers,
            all_workers_at_durable_checkpoints=True, unanswered_requests=0,
            frozen_lock_sha256=digest(out / "lock.json"), preserved_sha256=preserved)
        write(root / "parallel_handoff.json", record)
        # Termination happens only after every native response and attempt is saved.
        for pid in [supervisor, *stopped]:
            os.kill(pid, signal.SIGTERM)
            os.kill(pid, signal.SIGCONT)
        stopped.clear()
        time.sleep(0.5)
    except BaseException:
        for pid in stopped:
            os.kill(pid, signal.SIGCONT)
        os.kill(supervisor, signal.SIGCONT)
        raise
    write(root / "parallel_control.json", dict(concurrency={m:2 for m in workers}))
    with (root / "parallel_pipeline.log").open("a") as log:
        proc = subprocess.Popen([sys.executable,"-u","-B","-m","governor_events_v2.study_parallel","run"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, stdin=subprocess.DEVNULL)
    write(root / "supervisor.json", dict(pid=proc.pid, started=now(),
        command="python3.12 -u -B -m governor_events_v2.study_parallel run"))
    print(f"Parallel supervisor started: {proc.pid}", flush=True)


if __name__ == "__main__":
    main()
