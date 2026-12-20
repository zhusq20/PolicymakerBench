"""Isolated, frozen 48-task evaluation using the verified real-response history."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
import uuid

from ... import study_analysis as analysis, study_formal as original
from ...office import ALL, scenario
from ...protocol import conduct
from ...study import ROOT, digest, exclusive, frozen_first_law, now, read, sources, write
from ...study_parallel import work_queue
from .. import native
from . import history_run as history

DEFAULT = Path(__file__).with_name("formal_results")
VALIDATION = Path(__file__).with_name("formal_validation.json")
MODULE = "governor_events_v2.interface_trial.structured_formula.history_formal"


def verify_files(root, fingerprints):
    for name, expected in fingerprints.items():
        path = root / name
        if not path.is_file() or digest(path) != expected:
            raise ValueError("Frozen file changed: " + str(path))


def check_pilot(pilot):
    batch, audit, summary = (read(pilot / name) for name in ("batch.json", "audit.json", "summary.json"))
    if not audit["passed"] or not summary["complete"] or summary["total_responses"] != 240:
        raise ValueError("Require all six verified 40-quarter pilot paths")
    if batch["version"] != history.VERSION or batch["models"] != native.MODELS:
        raise ValueError("Pilot interface or models changed")
    verify_files(ROOT, batch["source_sha256"])
    verify_files(Path("/"), batch["proxy_config_sha256"])
    verify_files(pilot, audit["sha256"])
    for model, config in batch["models"].items():
        for seed in batch["seeds"]:
            path = pilot / model / str(seed)
            result = history.run(path, config, seed, replay=True)
            if len(result["calls"]) != 40 or result != read(path / "result.json"):
                raise ValueError("Pilot replay failed")
    return batch


def freeze(out, old=original.DEFAULT, pilot=history.DEFAULT, validation=VALIDATION):
    out, old, pilot = (Path(p).resolve() for p in (out, old, pilot))
    if out == old or out in old.parents or old in out.parents or out == pilot or pilot in out.parents:
        raise ValueError("New results must be separate from all earlier results")
    if out.exists() and any(out.iterdir()):
        raise ValueError("Refusing to replace an existing experiment")
    tested = read(validation)
    if not tested["passed"]:
        raise ValueError("Offline validation did not pass")
    verify_files(ROOT, tested["source_sha256"])
    before = original.check_lock(old)
    batch = check_pilot(pilot)
    if before["models"] != native.MODELS or len(before["tasks"]) != 48:
        raise ValueError("Original task/model plan differs")
    tasks = before["tasks"]
    if len({t["id"] for t in tasks}) != 48 or len(before["selected_seeds"]) != 8:
        raise ValueError("Expected 48 unique tasks from eight seed groups")
    for seed in before["selected_seeds"]:
        group = {(t["axis"], t["side"]) for t in tasks if t["seed"] == seed}
        if group != {(axis, side) for axis in original.AXES for side in ("low", "high")}:
            raise ValueError("Missing paired region")
    # Snapshot earlier files, but copy no model answers into the new experiment.
    protected = {str(p.relative_to(ROOT)): digest(p) for p in sorted(old.rglob("*")) if p.is_file()}
    out.mkdir(parents=True, exist_ok=True)
    write(out / "previous_files.json", protected)
    shutil.copyfile(validation, out / "validation.json")
    shutil.copyfile(old / "baselines.json", out / "baselines.json")
    frozen = sources()
    archive = out / "source_snapshot.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name in frozen:
            tar.add(ROOT / name, arcname=name, recursive=False)
    design = dict(kind="formal_paired_48_visible_history", version=history.VERSION, created=now(),
        batch_id=str(uuid.uuid4()), models=batch["models"], tasks=tasks,
        selected_seeds=before["selected_seeds"], rejected_seed_groups=before["rejected_seed_groups"],
        tasks_per_model=48, horizon=40, maximum_model_calls=5760,
        primary_axes=before["primary_axes"], exploratory_axes=before["exploratory_axes"],
        references=before["references"], events=before["events"], entry=before["entry"],
        source_sha256=frozen, proxy_config_sha256=batch["proxy_config_sha256"],
        source_snapshot_sha256=digest(archive), validation_sha256=digest(out / "validation.json"),
        baselines_sha256=digest(out / "baselines.json"), previous_files_sha256=digest(out / "previous_files.json"),
        original_lock=str(old / "lock.json"), original_lock_sha256=digest(old / "lock.json"),
        pilot=str(pilot), pilot_audit_sha256=digest(pilot / "audit.json"),
        starting_quarter=1, old_answers_reused=False, automatic_retries=0,
        context="Own actual visible responses and calls in all previous quarters; no thinking/signatures; native formula submission.",
        sampling="One unmodified answer per decision; invalid policies remain outcomes, never repair or resample.",
        task_reuse="Reuse all original 48 prespecified regions and reference laws. Some regions were already used under the old protocol; this is a separate new-protocol run, not an untouched holdout.",
        score=before["score"], invalid_initial=before["invalid_initial"], dependence=before["dependence"],
        first_law_comparison=before["first_law_comparison"], reference_comparison=before["reference_comparison"],
        stop_rule=before["stop_rule"], concurrency_per_model=2,
        transport="On provider failure stop assigning new tasks for that provider; let in-flight tasks save. Never resend unanswered requests automatically.")
    write(out / "design.json", design)
    lock = design | dict(design_sha256=digest(out / "design.json"))
    write(out / "lock.json", lock)
    write(out / "control.json", dict(concurrency={m: 2 for m in lock["models"]}, stop_after_current_tasks=False))
    verify_files(ROOT, protected)
    print(json.dumps(dict(frozen=True, output=str(out), tasks_per_model=48, starting_quarter=1)), flush=True)
    return lock


def check_runtime(lock):
    verify_files(ROOT, lock["source_sha256"])
    verify_files(Path("/"), lock["proxy_config_sha256"])


def check_lock(out):
    lock = read(out / "lock.json")
    if lock["version"] != history.VERSION or lock["kind"] != "formal_paired_48_visible_history":
        raise ValueError("Wrong experiment protocol")
    check_runtime(lock)
    for name in ("design", "baselines", "validation", "previous_files"):
        if digest(out / (name + ".json")) != lock[name + "_sha256"]:
            raise ValueError("Frozen " + name + " changed")
    return lock


def replay(path, case, config):
    journal = history.Journal(path, config, replay=True)
    result = conduct(case, journal)
    journal.check_all_used()
    return result


def collect_task(out, model, task_id, sender=native.request):
    lock = check_lock(out)
    config = lock["models"][model]
    meta = next(t for t in lock["tasks"] if t["id"] == task_id)
    path = out / model / task_id
    with exclusive(path / "task.lock"):
        identity = dict(batch_id=lock["batch_id"], version=history.VERSION, task=meta, config=config)
        task_file = path / "task.json"
        if task_file.exists():
            if read(task_file) != identity:
                raise ValueError("Task belongs to a different experiment")
        else:
            if (path / "transport.json").exists() or list(path.glob("q*")) or (path / "result.json").exists():
                raise ValueError("Refusing imported answers without a matching task identity")
            write(task_file, identity)
        case = original.case_for(meta)
        if (path / "result.json").exists():
            result = replay(path, case, config)
            if result != read(path / "result.json"):
                raise ValueError("Completed result differs from replay")
            return result

        def checked_send(c, body, session):
            attempt = path / f"q{len(journal.turns) + 1:02}" / "attempt-001.json"
            started = dict(started=now())
            write(attempt, started | dict(state="pending"))
            try:
                check_runtime(lock)
                answer = sender(c, body, session)
            except Exception as exc:
                write(attempt, started | dict(state="transport_error", error_type=type(exc).__name__, finished=now()))
                raise
            write(attempt, started | dict(state="returned", finished=now()))
            return answer

        journal = history.Journal(path, config, sender=checked_send)

        def respond(messages):
            reply = journal(messages)
            q = len(journal.turns)
            attempt = path / f"q{q:02}" / "attempt-001.json"
            if attempt.exists() and read(attempt)["state"] != "saved":
                write(attempt, read(attempt) | dict(state="saved"))
            write(path / "progress.json", dict(updated=now(), saved_answers=q))
            print(f"{model} {task_id} q{q:02} saved", flush=True)
            return reply

        result = conduct(case, respond)
        journal.check_all_used()
        if replay(path, case, config) != result:
            raise ValueError("Independent saved-answer replay differed")
        served = {read(p)["served"] for p in path.glob("q*/answer.json")}
        if served != {config["model"]}:
            raise ValueError("Served model changed")
        write(path / "first_law_reference.json", frozen_first_law(case, result))
        write(path / "verification.json", dict(checked=now(), exact_replay=True, served=sorted(served),
            decisions=len(journal.turns), starting_quarter=1, old_answers_reused=False))
        write(path / "result.json", result)
        return result


def report(out, lock):
    models = {m: original.report_model(out, lock, m) for m in lock["models"]}
    totals = {}
    for model in lock["models"]:
        answers = [read(p) for p in (out / model).glob("*/q*/answer.json")]
        t = {k: sum(a["tokens"][k] for a in answers) for k in ("input", "output", "cached", "total")}
        totals[model] = dict(answers=len(answers), tokens=t,
            cached_input_fraction=t["cached"] / t["input"] if t["input"] else None,
            transport_errors=len(list((out / model).glob("*/q*/transport_error.json"))))
    result = dict(updated=now(), complete=all(m["completed_tasks"] == len(lock["tasks"]) for m in models.values()),
                  models=models, usage=totals)
    write(out / "summary.json", result)
    return result


def verify(out):
    lock = check_lock(out)
    if digest(out / "source_snapshot.tar.gz") != lock["source_snapshot_sha256"]:
        raise ValueError("Source snapshot changed")
    evidence = {}
    for model, config in lock["models"].items():
        for meta in lock["tasks"]:
            path = out / model / meta["id"]
            if not (path / "result.json").exists():
                continue
            result = replay(path, original.case_for(meta), config)
            if result != read(path / "result.json"):
                raise ValueError("Saved result differs from replay")
            if frozen_first_law(original.case_for(meta), result) != read(path / "first_law_reference.json"):
                raise ValueError("First-law reference differs from replay")
            if not read(path / "verification.json")["exact_replay"]:
                raise ValueError("Missing per-task verification")
            for file in path.rglob("*.json"):
                evidence[str(file.relative_to(out))] = digest(file)
    verify_files(ROOT, read(out / "previous_files.json"))
    result = report(out, lock)
    analysis.export(out)
    write(out / "verification.json", dict(checked=now(), complete=result["complete"],
        previous_files_unchanged=True, exact_replay=True, source_and_config_unchanged=True,
        sha256=evidence))
    return result


def read_control(out, models):
    control = read(out / "control.json")
    counts = control["concurrency"]
    if set(counts) != set(models) or any(type(v) is not int or not 1 <= v <= 2 for v in counts.values()):
        raise ValueError("Each model concurrency must be 1 or 2")
    if type(control["stop_after_current_tasks"]) is not bool:
        raise ValueError("Invalid stop control")
    return control


def schedule(out):
    with ExitStack() as stack:
        stack.enter_context(exclusive(out / "pipeline.lock"))
        lock = check_lock(out)
        for model in lock["models"]:
            stack.enter_context(exclusive(out / model / "collect.lock"))
        queues = {m: work_queue(out, m, lock) for m in lock["models"]}
        active = {m: {} for m in lock["models"]}
        failures = {}
        # An explicit inspection/recovery is required for an earlier unanswered call.
        for model, queue in queues.items():
            for meta in queue:
                path = out / model / meta["id"]
                pending = [str(p.relative_to(out)) for p in path.glob("q*/request.json") if not p.with_name("answer.json").exists()]
                if pending or (path / "worker_error.json").exists():
                    failures.setdefault(model, []).append(dict(task=meta["id"], pending=pending, reason="Inspect previous failure before recovery"))
        previous_control = None
        controls = []
        last_report = 0
        try:
            while True:
                control = read_control(out, lock["models"])
                if control != previous_control:
                    controls.append(dict(at=now(), **control))
                    write(out / "control_history.json", controls)
                    previous_control = control
                for model, jobs in active.items():
                    for task, proc in list(jobs.items()):
                        code = proc.poll()
                        if code is not None:
                            del jobs[task]
                            if code:
                                failures.setdefault(model, []).append(dict(task=task, exit_code=code, at=now()))
                    if model in failures or control["stop_after_current_tasks"]:
                        continue
                    while queues[model] and len(jobs) < control["concurrency"][model]:
                        meta = queues[model].pop(0)
                        logfile = out / model / meta["id"] / "worker.log"
                        logfile.parent.mkdir(parents=True, exist_ok=True)
                        with logfile.open("a") as stream:
                            proc = subprocess.Popen([sys.executable, "-u", "-B", "-m", MODULE, "task",
                                "--output", str(out), "--model", model, "--task", meta["id"]],
                                cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
                        jobs[meta["id"]] = proc
                running = any(active.values())
                available = not control["stop_after_current_tasks"] and any(queues[m] for m in queues if m not in failures)
                write(out / "status.json", dict(updated=now(), state="running" if running or available else "verifying",
                    concurrency=control["concurrency"], failures=failures, automatic_retry=False,
                    active={m: {t: p.pid for t, p in jobs.items()} for m, jobs in active.items()},
                    queued={m: len(q) for m, q in queues.items()}))
                if time.monotonic() - last_report >= 15:
                    result = report(out, lock)
                    print(json.dumps(dict(at=now(), completed={m: r["completed_tasks"] for m, r in result["models"].items()},
                        answers={m: r["answers"] for m, r in result["usage"].items()})), flush=True)
                    last_report = time.monotonic()
                if not running and not available:
                    break
                time.sleep(2)
        except BaseException:
            # Stop assigning new work, but preserve responses already in flight.
            for jobs in active.values():
                for proc in jobs.values():
                    proc.wait()
            raise
        result = verify(out)
        state = "complete" if result["complete"] else "stopped" if control["stop_after_current_tasks"] else "needs_inspection"
        write(out / "status.json", dict(updated=now(), state=state, failures=failures,
            completed={m: r["completed_tasks"] for m, r in result["models"].items()}, automatic_retry=False))
        if failures:
            raise RuntimeError("Provider failure; inspect saved errors before recovery")
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "task", "verify", "report"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--model", choices=native.MODELS)
    parser.add_argument("--task")
    args = parser.parse_args()
    out = args.output.resolve()
    if args.action == "freeze":
        freeze(out)
    elif args.action == "task":
        if not args.model or not args.task:
            parser.error("task requires --model and --task")
        try:
            collect_task(out, args.model, args.task)
        except Exception as exc:
            write(out / args.model / args.task / "worker_error.json", dict(at=now(), type=type(exc).__name__, detail=str(exc)[:2000]))
            raise
    elif args.action == "run":
        try:
            schedule(out)
        except Exception as exc:
            write(out / "supervisor_error.json", dict(at=now(), type=type(exc).__name__, detail=str(exc)[:2000]))
            raise
    elif args.action == "verify":
        verify(out)
    else:
        report(out, check_lock(out))


if __name__ == "__main__":
    main()
