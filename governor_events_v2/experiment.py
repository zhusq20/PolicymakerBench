"""Freeze, collect, resume and replay the two-path development pilot."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess

from .clients import request
from .office import ALL, scenario
from .protocol import DATA_MARKER, conduct

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path(__file__).with_name("pilot_results")
MODELS = {
    "gpt": dict(provider="codex", model="gpt-6.3-astra", effort="medium"),
    "claude": dict(provider="claude", model="sonnet", effort="medium"),
    "gemini": dict(provider="cliproxyapi", model="gemini-3-flash", effort="medium",
                   base_url="http://127.0.0.1:8794/v1", max_tokens=4096),
}
SEEDS = (6550100, 6550101)


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    paths = list(ROOT.rglob("*.py")) + [Path(__file__).with_name("TASK_en.md")]
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted(paths)
            if ".git" not in p.parts and "__pycache__" not in p.parts}


def freeze(out):
    if out.exists() and any(out.iterdir()):
        raise ValueError("Refusing to replace an existing run")
    lock = dict(kind="development_pilot", created=now(), seeds=list(SEEDS), models=MODELS,
                base_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                source_sha256=sources(), horizon=40, events=list(ALL), entry=True,
                context="fresh conversation each quarter; public history only",
                sampling="one response per decision; no repair of model answers",
                success="all saved prompts, replies, records and scores replay exactly; no score threshold",
                pending_policy="never silently resend an unanswered recorded request",
                formal_seeds_used=False,
                missing_provider=None)
    write(out / "lock.json", lock)
    return lock


def check_lock(out):
    lock = read(out / "lock.json")
    if sources() != lock["source_sha256"]:
        raise ValueError("Source files changed since freeze; use a new run directory")
    return lock


@contextmanager
def exclusive(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class Journal:
    def __init__(self, path, config, sender=request, replay=False, retry_pending=False):
        self.path, self.config, self.sender = path, config, sender
        self.replay, self.retry_pending = replay, retry_pending
        self.used = []

    def __call__(self, messages):
        q = json.loads(messages[1]["content"].split(DATA_MARKER, 1)[1])["observation"]["quarter"]
        self.used.append(q)
        directory = self.path / f"q{q:02d}"
        inp, ans = directory / "request.json", directory / "answer.json"
        expected = dict(config=self.config, messages=messages)
        if inp.exists() and read(inp) != expected:
            raise ValueError(f"Prompt/config mismatch at quarter {q}")
        if ans.exists():
            if not inp.exists():
                raise ValueError("Answer without request")
            return read(ans)["output"]
        if self.replay:
            raise ValueError(f"Missing saved answer at quarter {q}")
        if inp.exists() and not self.retry_pending:
            raise ValueError(f"Unanswered request at quarter {q}; inspect before --retry-pending")
        write(inp, expected)
        attempts = sorted(directory.glob("attempt-*.json"))
        attempt = directory / f"attempt-{len(attempts) + 1:03d}.json"
        started = dict(started=now())
        write(attempt, started | dict(state="pending"))
        try:
            result = self.sender(self.config, messages)
        except Exception as exc:
            write(attempt, started | dict(state="transport_error", error=str(exc), finished=now()))
            raise
        write(ans, result)
        write(attempt, started | dict(state="saved", finished=now()))
        print(f"{self.path.name} q{q:02d} saved; model={result.get('served')}; seconds={result.get('elapsed_seconds', 0):.1f}", flush=True)
        return result["output"]

    def check_all_used(self):
        saved = sorted(int(p.parent.name[1:]) for p in self.path.glob("q*/answer.json"))
        if saved != self.used:
            raise ValueError("Unused or nonconsecutive saved answers")


def replay(path, case, config):
    journal = Journal(path, config, replay=True)
    result = conduct(case, journal)
    journal.check_all_used()
    return result


def collect(out, model, retry_pending=False):
    lock = check_lock(out)
    config = lock["models"][model]
    with exclusive(out / model / "collect.lock"):
        for seed in lock["seeds"]:
            path = out / model / str(seed)
            case = scenario(seed, ALL)
            if (path / "result.json").exists():
                if replay(path, case, config) != read(path / "result.json"):
                    raise ValueError("Completed run does not replay")
                print(f"{model} {seed}: already complete and verified", flush=True)
                continue
            journal = Journal(path, config, retry_pending=retry_pending)
            result = conduct(case, journal)
            journal.check_all_used()
            write(path / "result.json", result)
            if replay(path, case, config) != result:
                raise ValueError("Independent saved-answer replay differed")
            write(path / "verification.json", dict(exact_replay=True, checked=now(), decisions=len(result["calls"])))
            print(f"{model} {seed}: {result['status']}, {len(result['calls'])} decisions, exact replay", flush=True)


def verify(out):
    lock = check_lock(out)
    rows = []
    for model, config in lock["models"].items():
        for seed in lock["seeds"]:
            path = out / model / str(seed)
            if not (path / "result.json").exists():
                rows.append(dict(model=model, seed=seed, complete=False,
                                 saved_answers=len(list(path.glob("q*/answer.json")))))
                continue
            result = replay(path, scenario(seed, ALL), config)
            if result != read(path / "result.json"):
                raise ValueError("Saved result differs from replay")
            answers = [read(p) for p in sorted(path.glob("q*/answer.json"))]
            served = sorted(set(a["served"] for a in answers))
            rows.append(dict(model=model, seed=seed, complete=True, exact_replay=True,
                             served=served, single_model=len(served) == 1,
                             decisions=len(result["calls"]), status=result["status"], score=result["score"]))
    complete = all(r["complete"] for r in rows)
    consistent = all(len({m for r in rows if r["model"] == name for m in r.get("served", [])}) <= 1
                     for name in lock["models"])
    summary = dict(checked=now(), kind=lock["kind"], formal_seeds_used=False,
                   all_configured_runs_complete=complete, model_ids_consistent=consistent,
                   configured_pilot_passed=complete and consistent, missing_provider=lock["missing_provider"], runs=rows)
    write(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "collect", "verify"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--retry-pending", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if args.action == "freeze":
        freeze(out)
        print(f"Frozen development pilot: {out}")
    elif args.action == "collect":
        if not args.model:
            parser.error("collect requires --model")
        collect(out, args.model, args.retry_pending)
    else:
        print(json.dumps(verify(out), indent=2))


if __name__ == "__main__":
    main()
