"""Pre-register once, generate once, then rebuild from sealed inputs offline."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from env_v2.score import (
    aggregate,
    board,
    cev,
    compare_feedback,
    compare_local,
    summarize,
)

from . import VERSION
from .baseline import bridge, mechanisms
from .engine import paired
from .law import ROOT, Law, policy
from .scenarios import FEEDBACK, FORK, LOCAL, brief, generate

PROTOCOL = ROOT / "protocol"
OUT = ROOT / "results"
LOCK = PROTOCOL / "lock.json"
C2 = ROOT.parent / "env_v2_1"


def history():
    previous = []
    for folder in (ROOT.parent / "env_v2", C2):
        previous.extend(
            json.loads((folder / "protocol/lock.json").read_text())["assignments"]
        )
        dev = json.loads((folder / "protocol/development.json").read_text())
        previous.extend((k, s) for k, seeds in dev["seeds"].items() for s in seeds)
    return previous


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def save(file, obj):
    file.write_text(
        json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
        + "\n"
    )


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    files = [
        *ROOT.glob("*.py"),
        ROOT / "requirements.txt",
        PROTOCOL / "README_zh.md",
        ROOT.parent / "data/calibration.json",
        *(PROTOCOL / f"{name}.json" for name in ("fields", "design", "development")),
    ]
    base = ROOT.parent / "env_v2"
    files += [
        base / name
        for name in (
            "__init__.py",
            "scenarios.py",
            "score.py",
            "market.py",
            "engine.py",
            "law.py",
            "protocol/fields.json",
            "protocol/lock.json",
            "protocol/development.json",
        )
    ]
    files += [
        PROTOCOL / "preflight.json",
        *C2.glob("*.py"),
        ROOT.parent / "data/dividends.json",
        *(
            C2 / "protocol" / f"{name}.json"
            for name in ("fields", "lock", "development")
        ),
    ]
    return {
        str(f.relative_to(ROOT.parent)): digest(f.read_bytes()) for f in sorted(files)
    }


def translate(rates):
    software, robot, payroll, joint, profits, nonemployment, loss = rates
    return policy(
        f"{software} if software else {robot}",
        f"{payroll}*min(pay,C)+{joint}*min(pay,invoice)",
        f"({nonemployment}*min(old,C) if pay==0 else {loss}*min(max(old-pay,0),C)) if lost else 0",
        f"{profits}*div",
    )


def freeze():
    if LOCK.exists() or (OUT / "inputs.json.gz").exists():
        raise FileExistsError("use a fresh version and sample")
    design = json.loads((PROTOCOL / "design.json").read_text())
    dev = json.loads((PROTOCOL / "development.json").read_text())
    if len(
        reserved_dev := {s for seeds in dev["seeds"].values() for s in seeds}
    ) != sum(map(len, dev["seeds"].values())):
        raise ValueError("duplicate dev seeds")
    if design["version"] != VERSION or set(design["seed_start"]) != {
        *LOCAL,
        *FEEDBACK,
        "ordinary",
    }:
        raise ValueError("design")
    reserved = reserved_dev
    old = json.loads((C2 / "protocol/lock.json").read_text())
    used = {s for _, s in history()}
    if not used.isdisjoint(reserved):
        raise ValueError("overlapping development cohorts")
    reserved.update(used)
    assignments = []
    for kind, start in design["seed_start"].items():
        for seed in range(start, start + design["sample_size"]):
            if seed in reserved:
                raise ValueError("sample leakage")
            reserved.add(seed)
            assignments.append([kind, seed])
    laws, archives = dev["policies"], {}
    laws["models"] = {}
    for name in design["models"]:
        file = (
            ROOT.parent
            / "direct_trial/rates/results/policies"
            / f"{design['archived_question']}-{name}.json.txt"
        )
        rates = json.loads(file.read_text())
        archives[name] = dict(
            file=str(file.relative_to(ROOT.parent)),
            sha256=digest(file.read_bytes()),
            rates=rates,
        )
        laws["models"][name] = translate(rates).source
    save(
        LOCK,
        dict(
            version=VERSION,
            design=design,
            policies=laws,
            archive=archives,
            assignments=assignments,
            sources=sources(),
            baseline=old["policies"],
        ),
    )
    print("Frozen", digest(LOCK.read_bytes()))


def read_lock():
    lock = json.loads(LOCK.read_text())
    if lock["sources"] != sources() or lock["version"] != VERSION:
        raise ValueError("source drift from protocol/lock.json")
    return lock


def compressed(file):
    return gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0, compresslevel=5)


def prepare(lock):
    with (OUT / "inputs.json.gz").open("xb") as raw, compressed(raw) as stream:
        cases = [generate(*item) for item in lock["assignments"]]
        SEEDS = json.loads((PROTOCOL / "development.json").read_text())["seeds"]
        from env_v2.scenarios import generate as old_generate

        seen = set()
        for kind, seed in history() + [
            (k, s) for k, seeds in SEEDS.items() for s in seeds
        ]:
            seen.add(tuple(old_generate(kind, seed)["worlds"][0]["old"]))
        for case in cases:
            cohort = tuple(case["worlds"][0]["old"])
            if cohort in seen:
                raise ValueError("overlapping cohorts")
            seen.add(cohort)
            case["briefs"] = [brief(w) for w in case["worlds"]]
        stream.write(encode(cases).encode())


def export_csv(file, rows):
    with file.open("w", newline="") as fp:
        writer = csv.DictWriter(
            fp,
            fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def triggers(rows, name):
    active, workers, firms, cost = [], set(), set(), 0
    for row in rows:
        # The outermost conditional on the person channel is the macro switch.
        if name != "constant" and any(
            k == "person" and trace and trace[0][1]
            for k, uid, trace, value in row["events"]
        ):
            active.append(row["q"])
        for channel, uid, delta in row["changes"]:
            if delta is None:
                raise ArithmeticError("undefined anchor payment")
            if delta > 0:
                (workers if channel in ("person", "owner") else firms).add(uid)
            cost += delta
    return dict(
        trigger_quarters=active,
        beneficiaries=len(workers),
        aided_firms=len(firms),
        direct_cost=cost,
        changed_quarters=[r["q"] for r in rows if r["changes"]],
    )


def one_case(job):
    case, lock = job
    design = lock["design"]
    weights = design["weights"]
    threshold = design["threshold_pct"]
    policies = {
        k: {name: Law(src) for name, src in v.items()}
        for k, v in lock["policies"].items()
    }
    controls = policies["controls"]
    tasks, paths, baseline, index = {}, [], [], {}
    block = io.BytesIO()
    with compressed(block) as stream:
        kind, seed = case["kind"], case["seed"]
        mandate = f"{kind}-{seed}"
        cache = {}

        def run(side, name, law, fixed=False, technology=True):
            key = (side, law.digest, fixed, technology)
            if key not in cache:
                pair = []
                for j, shocks in enumerate(case["paths"]):
                    uid = f"{mandate}/{side}/{name}/{int(technology)}/{j}"
                    r = paired(
                        case["worlds"][side],
                        shocks,
                        law,
                        path=uid,
                        freeze=FORK if fixed else None,
                        technology=technology,
                    )
                    rows = r.pop("rows")
                    if kind in FEEDBACK:
                        role = (
                            "constant"
                            if law.source == policies[kind]["constant"].source
                            else name
                        )
                        r.update(triggers(rows, role))
                    r.update(
                        id=uid,
                        quarters=len(rows),
                        technology=technology,
                        fiscal_cost=sum(row["budget"]["spend"] for row in rows),
                        machines=sum(row["machines"] for row in rows),
                        assisted=sum(row["assisted"] for row in rows),
                        first=sum(row["first"] for row in rows),
                        bonuses=sum(
                            p["bonus"] for row in rows for p in row["households"]
                        ),
                        consumption=sum(row["consumption"] for row in rows),
                        emergency=sum(row["fallback"] for row in rows),
                        tech_output=sum(row["tech_output"] for row in rows),
                        tech_rent=sum(row["rentals"] for row in rows),
                        training=sum(len(row["courses"]) for row in rows),
                        trained=rows[-1]["trained"] if rows else 0,
                        raises=sum(row["raises"] for row in rows),
                        unfilled=sum(len(row["unfilled"]) for row in rows),
                        mismatch=sum(len(row["mismatch"]) for row in rows),
                    )
                    payload = encode(dict(id=uid, rows=rows)).encode()
                    stream.write(payload + b"\n")
                    index[uid] = digest(payload)
                    pair.append(r)
                cache[key] = pair
            pair = cache[key]
            for j, r in enumerate(pair):
                paths.append((dict(mandate=mandate, side=side, role=name, future=j), r))
            return pair

        if kind in LOCAL:
            universal = controls | policies["grid"]
            laws = policies[kind] | universal
            scores, failures = [], []
            for side in range(2):
                scores.append({})
                for name, law in laws.items():
                    pair = run(side, name, law)
                    scores[-1][name] = aggregate(pair, weights)
                    if name in ("P", "Q"):
                        failures.extend(
                            [
                                f"{side}/{name}/{j}/{r['status']}"
                                for j, r in enumerate(pair)
                                if r["status"] != "FEASIBLE"
                            ]
                        )
            result = compare_local(scores, universal, threshold)
            result.update(
                failures=failures, fiscal_fit=any("DEBT_LIMIT" in x for x in failures)
            )
        elif kind in FEEDBACK:
            auto = policies[kind]["auto"]
            pairs = dict(
                auto=run(0, "auto", auto),
                frozen=run(0, "frozen", auto, fixed=True),
                constant=run(0, "constant", policies[kind]["constant"]),
            )
            scores = {name: aggregate(pair, weights) for name, pair in pairs.items()}
            result = compare_feedback(scores, threshold)
            result.update(
                events={
                    k: [
                        {
                            f: r[f]
                            for f in (
                                "trigger_quarters",
                                "beneficiaries",
                                "aided_firms",
                                "direct_cost",
                                "changed_quarters",
                                "fiscal_cost",
                                "status",
                            )
                        }
                        for r in pair
                    ]
                    for k, pair in pairs.items()
                }
            )
        else:
            for tech in (True, False):
                answers = {
                    k: run(0, k, law, technology=tech)
                    for k, law in (controls | policies["models"]).items()
                }
                if tech:
                    tasks[mandate] = answers
                for name, pair in answers.items():
                    ref = answers["current"]
                    for j, (r, base) in enumerate(zip(pair, ref)):
                        if "utility" in r and "utility" in base:
                            r.update(
                                cev=cev(r["utility"] - base["utility"]),
                                bottom_cev=cev(r["bottom"] - base["bottom"]),
                            )
                    if name in controls:
                        baseline.append(
                            dict(
                                task=mandate,
                                strategy=name,
                                technology=tech,
                                **metrics(pair, weights),
                            )
                        )
            result = None

    diagnosis = None if result is None else dict(seed=seed, scores=scores, **result)
    comparison = bridge(case, lock["baseline"], threshold)
    return (
        kind,
        mandate,
        diagnosis,
        comparison,
        tasks,
        paths,
        baseline,
        index,
        block.getvalue(),
    )


def build(lock, out):
    design = lock["design"]
    weights, models = design["weights"], design["models"]
    cases = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
    if [[c["kind"], c["seed"]] for c in cases] != lock["assignments"]:
        raise ValueError("sample mismatch")
    results = {k: [] for k in (*LOCAL, *FEEDBACK)}
    tasks, paths, baseline, index, comparison = {}, [], [], {}, {}
    with (
        (out / "ledger.jsonl.gz").open("wb") as raw,
        ProcessPoolExecutor(max_workers=8) as pool,
    ):
        for kind, mandate, diagnosis, compare, t, p, b, i, block in pool.map(
            one_case, [(c, lock) for c in cases]
        ):
            if diagnosis is not None:
                results[kind].append(diagnosis)
            comparison[mandate] = compare
            tasks.update(t)
            paths.extend(p)
            baseline.extend(b)
            index.update(i)
            raw.write(block)
    save(out / "bridge.json", comparison)
    save(out / "mechanisms.json", mechanisms(comparison, results, paths))
    summary = {
        k: summarize(v, ["a", "b", "common"] if k in LOCAL else ["frozen", "constant"])
        for k, v in results.items()
    }
    passed = {
        name: sum(summary[k]["majority"] for k in kinds)
        >= design["required_majorities"]
        for name, kinds in (("local", LOCAL), ("feedback", FEEDBACK))
    }
    save(
        out / "diagnostics.json", dict(passed=passed, summary=summary, samples=results)
    )
    save(
        out / "models.json",
        dict(
            main=board(tasks, models, weights),
            undisputed=board(tasks, models, weights, design["disputes"]),
            sensitivity=board(tasks, models, design["sensitivity"]),
            disputes=design["disputes"],
            metrics={
                t: {m: metrics(a[m], weights) for m in models} for t, a in tasks.items()
            },
        ),
    )
    export_csv(out / "baselines.csv", baseline)
    export_csv(out / "paths.csv", [dict(meta, **r) for meta, r in paths])
    save(out / "ledger_index.json", index)
    print(
        len(index),
        "unique paths;",
        {k: s["passed"] for k, s in summary.items()},
        passed,
    )


def metrics(pair, weights):
    score = aggregate(pair, weights)
    row = dict(feasible=score is not None, utility=score)
    if score is not None:
        for key in ("employment", "output", "debt", "cev", "bottom_cev"):
            if all(key in r for r in pair):
                row[key] = sum(w * r[key] for w, r in zip(weights, pair))
        row["worst_cev"] = min((r["cev"] for r in pair if "cev" in r), default=None)
    return row


def ledger_digest(folder):
    with gzip.open(folder / "ledger.jsonl.gz", "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def manifest(folder):
    names = [
        "bridge.json",
        "mechanisms.json",
        "diagnostics.json",
        "models.json",
        "baselines.csv",
        "paths.csv",
        "ledger_index.json",
    ]
    return dict(
        version=VERSION,
        lock=digest(LOCK.read_bytes()),
        inputs=digest(gzip.decompress((OUT / "inputs.json.gz").read_bytes())),
        ledger=ledger_digest(folder),
        files={name: digest((folder / name).read_bytes()) for name in names},
    )


def sample(lock):
    c = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
    case = next(x for x in c if x["kind"] == "technology")
    law = Law(lock["policies"]["technology"]["auto"])
    return paired(case["worlds"][0], case["paths"][1], law, detail=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["freeze", "accept", "sample", "verify", "rebuild"]
    )
    args = parser.parse_args()
    if args.action == "freeze":
        return freeze()
    lock = read_lock()
    if args.action == "sample":
        print(encode(sample(lock)))
        return
    if args.action == "accept":
        prepare(lock)
        build(lock, OUT)
        save(OUT / "manifest.json", manifest(OUT))
        return
    expected = json.loads((OUT / "manifest.json").read_text())
    if args.action == "verify" and manifest(OUT) != expected:
        raise ValueError("stored results differ from manifest")
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp)
        build(lock, target)
        if manifest(target) != expected:
            raise ValueError("recomputed ledger or scores differ from manifest")
        if args.action == "rebuild":
            for f in target.iterdir():
                (OUT / f.name).write_bytes(f.read_bytes())
    print("Verified all quarterly records, events, statuses, scores and ranks.")


if __name__ == "__main__":
    main()
