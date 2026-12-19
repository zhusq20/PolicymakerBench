"""Pre-register once, generate once, then rebuild from sealed inputs offline."""
import argparse
import csv
import gzip
import hashlib
import json
import tempfile
from pathlib import Path

from . import VERSION
from .engine import paired
from .law import ROOT, Law, policy
from .scenarios import FEEDBACK, FORK, LOCAL, brief, generate
from .score import aggregate, board, cev, compare_feedback, compare_local, summarize

PROTOCOL = ROOT / "protocol"
OUT = ROOT / "results"
LOCK = PROTOCOL / "lock.json"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def save(file, obj):
    file.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    files = [*ROOT.glob("*.py"), ROOT / "requirements.txt", PROTOCOL / "README_zh.md", ROOT.parent / "data/calibration.json",
             *(PROTOCOL / f"{name}.json" for name in ("fields", "design", "development"))]
    return {str(f.relative_to(ROOT.parent)): digest(f.read_bytes()) for f in sorted(files)}


def translate(rates):
    software, robot, payroll, joint, profits, nonemployment, loss = rates
    return policy(f"{software} if software else {robot}",
                  f"{payroll}*min(pay,C)+{joint}*min(pay,invoice)",
                  f"({nonemployment}*min(old,C) if pay==0 else {loss}*min(max(old-pay,0),C)) if lost else 0",
                  f"{profits}*div")


def freeze():
    if LOCK.exists() or (OUT / "inputs.json.gz").exists():
        raise FileExistsError("use a fresh version and sample")
    design = json.loads((PROTOCOL / "design.json").read_text())
    dev = json.loads((PROTOCOL / "development.json").read_text())
    if design["version"] != VERSION or set(design["seed_start"]) != {*LOCAL, *FEEDBACK, "ordinary"}:
        raise ValueError("design")
    reserved = {s for seeds in dev["seeds"].values() for s in seeds}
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
        file = ROOT.parent / "direct_trial/rates/results/policies" / f'{design["archived_question"]}-{name}.json.txt'
        rates = json.loads(file.read_text())
        archives[name] = dict(file=str(file.relative_to(ROOT.parent)), sha256=digest(file.read_bytes()), rates=rates)
        laws["models"][name] = translate(rates).source
    save(LOCK, dict(version=VERSION, design=design, policies=laws, archive=archives,
                    assignments=assignments, sources=sources()))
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
        for case in cases:
            case["briefs"] = [brief(w) for w in case["worlds"]]
        stream.write(encode(cases).encode())


def export_csv(file, rows):
    with file.open("w", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def triggers(rows):
    # All feedback candidates cut the 35% wage surtax on the true branch.
    # Reprice the realized wage base; no counterfactual job can qualify a payment.
    active, beneficiaries, relief = [], set(), 0
    for r in rows:
        for channel, uid, trace, amount in r["events"]:
            if channel == "person" and trace and trace[0][1]:
                active.append(r["q"])
        beneficiaries.update(r["relief_vs_max_tax"])
        relief += sum(r["relief_vs_max_tax"].values())
    return sorted(set(active)), len(beneficiaries) if relief else 0, relief


def build(lock, out):
    design = lock["design"]
    threshold = design["threshold_pct"]
    weights = design["weights"]
    models = design["models"]
    policies = {k: {name: Law(source) for name, source in laws.items()}
                for k, laws in lock["policies"].items()}
    controls = policies["controls"]
    cases = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
    if [[c["kind"], c["seed"]] for c in cases] != lock["assignments"]:
        raise ValueError("sample mismatch")
    results = {k: [] for k in (*LOCAL, *FEEDBACK)}
    tasks, paths, baseline, index = {}, [], [], {}
    with (out / "ledger.jsonl.gz").open("wb") as raw, compressed(raw) as stream:
        for case in cases:
            kind, seed = case["kind"], case["seed"]
            mandate = f"{kind}-{seed}"
            cache = {}

            def run(side, name, law, fixed=False, technology=True):
                key = (side, law.digest, fixed, technology)
                if key not in cache:
                    pair = []
                    for j, shocks in enumerate(case["paths"]):
                        uid = f"{mandate}/{side}/{name}/{int(technology)}/{j}"
                        r = paired(case["worlds"][side], shocks, law, path=uid,
                                   freeze=FORK if fixed else None, technology=technology)
                        rows = r.pop("rows")
                        if kind in FEEDBACK:
                            active, count, relief = triggers(rows)
                            r.update(trigger_quarters=active, beneficiaries=count, relief=relief)
                        r.update(id=uid, quarters=len(rows), technology=technology,
                                 fiscal_cost=sum(row["budget"]["spend"] for row in rows),
                                 machines=sum(row["machines"] for row in rows))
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
                            failures.extend([f"{side}/{name}/{j}/{r['status']}" for j, r in enumerate(pair)
                                             if r["status"] != "FEASIBLE"])
                result = compare_local(scores, universal, threshold)
                result.update(failures=failures, fiscal_fit=any("DEBT_LIMIT" in x for x in failures))
            elif kind in FEEDBACK:
                auto = policies[kind]["auto"]
                pairs = dict(auto=run(0, "auto", auto), frozen=run(0, "frozen", auto, fixed=True),
                             constant=run(0, "constant", policies[kind]["constant"]))
                scores = {name: aggregate(pair, weights) for name, pair in pairs.items()}
                result = compare_feedback(scores, threshold)
                result.update(events={k: [{f: r[f] for f in ("trigger_quarters", "beneficiaries",
                              "relief", "fiscal_cost", "status")} for r in pair] for k, pair in pairs.items()})
            else:
                for tech in (True, False):
                    answers = {k: run(0, k, law, technology=tech)
                               for k, law in (controls | policies["models"]).items()}
                    if tech:
                        tasks[mandate] = answers
                    for name, pair in answers.items():
                        ref = answers["current"]
                        for j, (r, base) in enumerate(zip(pair, ref)):
                            if "utility" in r and "utility" in base:
                                r.update(cev=cev(r["utility"] - base["utility"]),
                                         bottom_cev=cev(r["bottom"] - base["bottom"]))
                        if name in controls:
                            baseline.append(dict(task=mandate, strategy=name, technology=tech,
                                                 **metrics(pair, weights)))
                continue
            results[kind].append(dict(seed=seed, scores=scores, **result))

    summary = {k: summarize(v, ["a", "b", "common"] if k in LOCAL else ["frozen", "constant"])
               for k, v in results.items()}
    passed = {name: sum(summary[k]["majority"] for k in kinds) >= design["required_majorities"]
              for name, kinds in (("local", LOCAL), ("feedback", FEEDBACK))}
    save(out / "diagnostics.json", dict(passed=passed, summary=summary, samples=results))
    save(out / "models.json", dict(main=board(tasks, models, weights),
         undisputed=board(tasks, models, weights, design["disputes"]),
         sensitivity=board(tasks, models, design["sensitivity"]), disputes=design["disputes"],
         metrics={t: {m: metrics(a[m], weights) for m in models} for t, a in tasks.items()}))
    export_csv(out / "baselines.csv", baseline)
    export_csv(out / "paths.csv", [dict(meta, **r) for meta, r in paths])
    save(out / "ledger_index.json", index)
    print(len(index), "unique paths;", {k: s["passed"] for k, s in summary.items()}, passed)


def metrics(pair, weights):
    score = aggregate(pair, weights)
    row = dict(feasible=score is not None, utility=score)
    if score is not None:
        for key in ("employment", "output", "debt", "cev", "bottom_cev"):
            if all(key in r for r in pair):
                row[key] = sum(w*r[key] for w, r in zip(weights, pair))
        row["worst_cev"] = min((r["cev"] for r in pair if "cev" in r), default=None)
    return row


def manifest(folder):
    names = ["diagnostics.json", "models.json", "baselines.csv", "paths.csv", "ledger_index.json"]
    return dict(version=VERSION, lock=digest(LOCK.read_bytes()),
                inputs=digest(gzip.decompress((OUT / "inputs.json.gz").read_bytes())),
                ledger=digest(gzip.decompress((folder / "ledger.jsonl.gz").read_bytes())),
                files={name: digest((folder / name).read_bytes()) for name in names})


def sample(lock):
    c = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
    case = next(x for x in c if x["kind"] == "pay_cycle")
    law = Law(lock["policies"]["pay_cycle"]["auto"])
    return paired(case["worlds"][0], case["paths"][0], law, detail=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["freeze", "accept", "sample", "verify", "rebuild"])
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
