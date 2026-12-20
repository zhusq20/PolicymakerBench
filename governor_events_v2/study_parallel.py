"""Schedule independent frozen episodes concurrently; quarters stay sequential."""

import argparse
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import time

from . import study_formal as formal
from .study import Journal, ROOT, digest, exclusive, frozen_first_law, now, read, replay, write
from .protocol import conduct


def collect_task(out, model, task_id, sender=None):
    lock = formal.check_lock(out)
    config = lock["models"][model]
    meta = next(t for t in lock["tasks"] if t["id"] == task_id)
    path = out / model / task_id
    with exclusive(path / "task.lock"):
        case = formal.case_for(meta)
        if (path / "result.json").exists():
            result = read(path / "result.json")
            if replay(path, case, config) != result:
                raise ValueError("Completed task differs from saved-answer replay")
            return result
        kwargs = {} if sender is None else {"sender": sender}
        journal = Journal(path, config, **kwargs)
        result = conduct(case, journal)
        journal.check_all_used()
        if replay(path, case, config) != result:
            raise ValueError("Independent formal replay differed")
        served = {read(p)["served"] for p in path.glob("q*/answer.json")}
        if served != {config["model"]}:
            raise ValueError("Served model changed")
        write(path / "verification.json", dict(checked=now(), exact_replay=True, served=sorted(served)))
        write(path / "first_law_reference.json", frozen_first_law(case, result))
        write(path / "result.json", result)
        print(f"{model} {task_id}: {result['status']}, {len(result['calls'])} decisions; exact replay", flush=True)
        return result


def work_queue(out, model, lock):
    pending = [t for t in lock["tasks"] if not (out / model / t["id"] / "result.json").exists()]
    # Resume existing paths first, then retain the original deterministic task order.
    return sorted(pending, key=lambda t: not (out / model / t["id"] / "transport.json").exists())


def limits(control, models):
    value = read(control)["concurrency"]
    if set(value) != set(models) or any(type(n) is not int or not 1 <= n <= 4 for n in value.values()):
        raise ValueError("Concurrency must specify each model with an integer from one to four")
    return value


def run(out):
    root = out.parent
    control = root / "parallel_control.json"
    with ExitStack() as stack:
        stack.enter_context(exclusive(root / "pipeline.lock"))
        lock = formal.check_lock(out)
        for model in lock["models"]:
            stack.enter_context(exclusive(out / model / "collect.lock"))
        queues = {m:work_queue(out, m, lock) for m in lock["models"]}
        active = {m:{} for m in lock["models"]}
        failures = {}
        history = []
        previous_limits = None
        amendment = dict(started=now(), frozen_lock_sha256=digest(out / "lock.json"),
            scheduler_sha256=digest(Path(__file__)),
            task_order="Resume saved partial episodes first; then original frozen order",
            change="Independent episodes run in separate processes. All frozen native requests, scoring and single-sample rules are reused unchanged.",
            automatic_retry=False, concurrency_history=history)
        write(root / "parallel_execution.json", amendment)
        while True:
            desired = limits(control, lock["models"])
            if desired != previous_limits:
                history.append(dict(at=now(), concurrency=desired))
                write(root / "parallel_execution.json", amendment)
                previous_limits = dict(desired)
            for model, jobs in active.items():
                finished = [(task,proc.poll()) for task,proc in jobs.items() if proc.poll() is not None]
                for task, code in finished:
                    del jobs[task]
                    if code:
                        failures.setdefault(model, []).append(dict(task=task, exit_code=code, checked=now()))
                    formal.report_model(out, lock, model)
                if model in failures:
                    continue  # Other in-flight episodes finish; no new work for this provider.
                while queues[model] and len(jobs) < desired[model]:
                    task = queues[model].pop(0)["id"]
                    logfile = out / model / task / "worker.log"
                    logfile.parent.mkdir(parents=True, exist_ok=True)
                    with logfile.open("a") as stream:
                        proc = subprocess.Popen([sys.executable,"-u","-B","-m",
                            "governor_events_v2.study_parallel","task","--output",str(out),
                            "--model",model,"--task",task], cwd=ROOT,
                            stdout=stream, stderr=subprocess.STDOUT)
                    jobs[task] = proc
            running = any(active.values())
            available = any(queues[m] for m in queues if m not in failures)
            write(root / "pipeline_status.json", dict(updated=now(), stage="governor_events_v2.study_formal",
                scheduler="parallel independent episodes", output=str(out), concurrency=desired,
                state="running" if running or available else "verifying", failures=failures,
                processes={m:[dict(task=t,pid=p.pid,exit_code=p.poll()) for t,p in jobs.items()]
                           for m,jobs in active.items()},
                queued={m:len(q) for m,q in queues.items()}))
            if not running and not available:
                break
            time.sleep(2)
        completed = formal.verify(out)
        if failures or set(completed.values()) != {48}:
            write(root / "pipeline_status.json", dict(updated=now(), stage="governor_events_v2.study_formal",
                state="transport_or_execution_failure", failures=failures, completed_tasks=completed,
                automatic_retry=False))
            raise RuntimeError("Inspect failed episodes before explicit recovery")
        write(root / "pipeline_status.json", dict(updated=now(), state="complete", completed_tasks=completed))
        print(completed, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "task"))
    parser.add_argument("--output", type=Path, default=formal.DEFAULT)
    parser.add_argument("--model", choices=("gpt", "claude", "gemini"))
    parser.add_argument("--task")
    args = parser.parse_args()
    if args.action == "task":
        if not args.model or not args.task:
            parser.error("task requires model and task identifier")
        collect_task(args.output.resolve(), args.model, args.task)
    else:
        try:
            run(args.output.resolve())
        except Exception as exc:
            write(args.output.parent / "parallel_supervisor_error.json",
                  dict(at=now(), error_type=type(exc).__name__, detail=str(exc)))
            raise


if __name__ == "__main__":
    main()
