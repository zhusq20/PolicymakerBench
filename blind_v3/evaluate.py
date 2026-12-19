"""Offline evaluation of sealed v3 submissions. No policy repair or generation."""

import csv
import gzip
import json
import sys
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import fmean

from env_v2.score import ranks
from env_v3.audit import audit, require
from env_v3.design import CURRENT, RULES
from env_v3.engine import submission, settle
from env_v3.law import DEFAULTS, InvalidLaw, Law
from env_v3.score import evaluate
from env_v3.welfare import low_ids
from .trial import (
    HERE,
    MODELS,
    DRAW,
    OWN,
    TARGETS,
    TASKS,
    PROFILES,
    check,
    read,
    old,
    hashof,
)

OUT = HERE / "results"
INDEX = {v: k for k, v in TASKS.items()}
CONTROLS = {"current": CURRENT.source, "c3_auto": RULES["c3_auto"].source}
METRICS = (
    "jobs",
    "hours",
    "output",
    "ai_fte",
    "consumption",
    "low_consumption",
    "subscription",
    "public_share",
    "levy",
    "employer_aid",
    "grants",
    "payroll_tax",
    "dividend_extra",
    "rebate",
)


def save(dest, name, rows):
    with (dest / (name + ".csv")).open("w", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for x in rows for k in x)))
        writer.writeheader()
        writer.writerows(rows)


def probes(src):
    """Hypothetical offers. Keep compilation and probe failure separate."""
    try:
        law = Law(src)
    except InvalidLaw as exc:
        return dict(compiled=0, reason=str(exc))
    out = dict(compiled=1, reason="")
    for phase, stats in (("", DEFAULTS), ("fast_", dict(DEFAULTS, ai_eff=1.38 / 0.76))):
        for key, channel, args, scale in (
            ("machine", "purchase", (1100, 0, 0, 1000000), 10000),
            ("tool", "purchase", (1100, 0, 1, 1000000), 10000),
            ("hire", "employer", (1100, 1, 0, 0, 0), 1300),
            ("retain", "employer", (1100, 0, 0, 0, 0), 1300),
            ("assist", "employer", (1100, 0, 200, 0, 1), 1300),
            ("course", "course", (200,), 1300),
            ("jobless", "person", (1100, 0, 1), 1300),
            ("work", "person", (1100, 1100, 0), 1300),
            ("div2000", "owner", (2000,), 26000),
            ("div100", "owner", (100,), 1300),
            ("fund_pct", "fund", (2860000, 2860000, 22), 28600),
        ):
            try:
                out[phase + key] = settle(law, stats, channel, args) / scale
            except InvalidLaw:
                out[phase + key] = None
    return out


def path_metrics(w, r):
    rows = r["rows"]
    low = low_ids(w)
    return dict(
        jobs=r["employment"],
        output=r["output"] / 100,
        hours=fmean(p["hours"] for x in rows for p in x["households"][:20]),
        ai_fte=fmean(x["ai"]["used"] / 13 for x in rows),
        consumption=fmean(x["consumption"] / (1300 * 22) for x in rows),
        low_consumption=fmean(
            x["households"][i]["consumption"] / 1300 for x in rows for i in low
        ),
        subscription=fmean(x["budget"]["subscription"] / 100 for x in rows),
        public_share=100 * rows[-1]["published"]["public_share"],
        levy=fmean(x["groups"]["firms"]["levy"] / 100 for x in rows),
        employer_aid=fmean(x["groups"]["firms"]["subsidy"] / 100 for x in rows),
        grants=fmean(
            sum(max(0, p["transfer"]) for p in x["households"]) / 100 for x in rows
        ),
        payroll_tax=fmean(
            sum(max(0, -p["transfer"]) for p in x["households"]) / 100 for x in rows
        ),
        dividend_extra=fmean(
            sum(p["dividend_tax"] - round(0.1 * p["dividend"]) for p in x["households"])
            / 100
            for x in rows
        ),
        rebate=fmean(x["budget"]["rebate"] / 100 for x in rows),
    )


def simulate(case, src, profiles, *, ledger=None, key=None):
    w = case["worlds"][0]
    paths = submission(src, w, case["paths"])
    details = []
    for title, r in zip(("slow", "fast"), paths, strict=True):
        audit(w, r)
        row = dict(future=title, status=r["status"], q=r.get("q"), trace=hashof(r))
        if r["status"] == "FEASIBLE":
            row.update(path_metrics(w, r))
        if ledger is not None:
            ledger.write(
                (old.encode(dict(**key, future=title, result=r)) + "\n").encode()
            )
        details.append(row)
    ok = all(r["status"] == "FEASIBLE" for r in paths)
    common = dict(valid=int(ok), slow=details[0]["status"], fast=details[1]["status"])
    if ok:
        common.update({k: fmean(x[k] for x in details) for k in METRICS})
    values = {}
    for name in profiles:
        value = evaluate(w, paths, PROFILES[name], liquidation=name != "flow_only")
        require(bool(value) == ok, "feasibility")
        values[name] = common | (value or {})
    return values, details


def effect(pairs, profile):
    """Aggregate utilities and matching reference moments before converting."""
    if not pairs or profile == "all":
        return {}
    pref = PROFILES[profile]
    return {
        k + "_cev": pref.cev(
            fmean(a[k] - b[k] for a, b in pairs), fmean(b[m] for a, b in pairs)
        )
        for k, m in (("utility", "moment"), ("bottom", "bottom_moment"))
    }


def compare(a, b):
    if not (a["valid"] and b["valid"]):
        return None
    return (a["utility"] > b["utility"]) - (a["utility"] < b["utility"])


def ranked(mode, case, own, profile, choices, refs):
    position = ranks({m: v.get("utility") for m, v in choices.items()})
    for model, v in choices.items():
        shared = (
            [(v, refs["current"])] if v["valid"] and refs["current"]["valid"] else []
        )
        yield dict(
            mode=mode,
            case=case,
            ownership=own,
            profile=profile,
            model=model,
            rank=position[model],
            **v,
            **effect(shared, profile),
            **{f"vs_{k}": compare(v, b) for k, b in refs.items()},
        )


def mean(rows, k):
    values = [x[k] for x in rows if x.get(k) is not None]
    return fmean(values) if values else None


def group_table(rows, controls):
    groups = defaultdict(lambda: defaultdict(dict))
    for x in rows:
        s, o, p = x["case"], x["ownership"], x["profile"]
        for scope in ("all", o):
            for target in ("all", p) if x["mode"] == "fresh" else (p,):
                groups[x["mode"], scope, target][x["model"]][s, o, p] = x
    board, pairwise, loo = [], [], []
    for (mode, o, p), models in groups.items():
        key = dict(mode=mode, ownership=o, profile=p)
        avg = {m: fmean(x["rank"] for x in v.values()) for m, v in models.items()}
        order = ranks({m: -r for m, r in avg.items()})
        for m in sorted(MODELS, key=avg.get):
            data = list(models[m].values())
            good = [x for x in data if x["valid"]]
            pairs = [
                (x, controls[x["case"], x["ownership"], x["profile"]]["current"])
                for x in good
                if x["vs_current"] is not None
            ]
            row = dict(
                **key,
                model=m,
                place=order[m],
                mean_rank=avg[m],
                total=len(data),
                valid=len(good),
                first=sum(x["rank"] == 1 for x in good),
                **{f"beat_{b}": sum(x["vs_" + b] == 1 for x in good) for b in CONTROLS},
                paired=len(pairs),
                **effect(pairs, p),
                subscribed=sum(x["subscription"] > 0 for x in good),
            )
            row.update({k: mean(good, k) for k in METRICS})
            board.append(row)
        for a, b in combinations(MODELS, 2):
            common = [
                (x, models[b][i])
                for i, x in models[a].items()
                if x["valid"] and models[b][i]["valid"]
            ]
            pairwise.append(
                dict(
                    **key,
                    a=a,
                    b=b,
                    n=len(common),
                    wins=sum(compare(x, y) == 1 for x, y in common),
                    losses=sum(compare(x, y) == -1 for x, y in common),
                    **effect(common, p),
                )
            )
        if mode == "fresh":
            for omitted in DRAW:
                av = {
                    m: fmean(x["rank"] for x in v.values() if x["case"] != omitted)
                    for m, v in models.items()
                }
                new = ranks({m: -r for m, r in av.items()})
                loo.extend(
                    dict(**key, omitted=omitted, model=m, place=new[m], mean_rank=av[m])
                    for m in MODELS
                )
    return board, pairwise, loo


def sensitivity(rows):
    idx = {
        (x["mode"], x["case"], x["ownership"], x["profile"], x["model"]): x
        for x in rows
    }
    comparisons = []
    for mode in ("revalue", "transplant"):
        for o in ("all", *OWN):
            for p in TARGETS:
                for m in MODELS:
                    keys = [
                        (s, a, p, m)
                        for s in DRAW
                        for a in OWN
                        if o in ("all", a)
                        and (p != "legacy" if mode == "revalue" else a != "private")
                    ]
                    if not keys:
                        continue
                    all_pairs = [(idx["fresh", *k], idx[mode, *k]) for k in keys]
                    shared = [(x, y) for x, y in all_pairs if x["valid"] and y["valid"]]
                    comparisons.append(
                        dict(
                            reference=mode,
                            ownership=o,
                            profile=p,
                            model=m,
                            total=len(keys),
                            paired=len(shared),
                            gained=sum(x["valid"] > y["valid"] for x, y in all_pairs),
                            lost=sum(x["valid"] < y["valid"] for x, y in all_pairs),
                            wins=sum(compare(x, y) == 1 for x, y in shared),
                            losses=sum(compare(x, y) == -1 for x, y in shared),
                            **effect(shared, p),
                        )
                    )
    return comparisons


def build(dest):
    check()
    dest.mkdir(exist_ok=False)
    cases = read("inputs.json")
    controls, paths, policies, rows, refs = {}, [], [], [], []
    with (
        (dest / "ledger.jsonl.gz").open("wb") as f,
        gzip.GzipFile(
            filename="", fileobj=f, mode="wb", mtime=0, compresslevel=4
        ) as ledger,
    ):
        for s in DRAW:
            for o in OWN:
                case = cases[s][o]

                def run(b, m, src, profiles):
                    key = dict(case=s, ownership=o, source_task=b, model=m)
                    values, details = simulate(
                        case, src, profiles, key=key, ledger=ledger
                    )
                    paths.extend(key | x for x in details)
                    return values

                base = {k: run("control", k, v, PROFILES) for k, v in CONTROLS.items()}
                for p in PROFILES:
                    controls[s, o, p] = {k: v[p] for k, v in base.items()}
                    refs.extend(
                        dict(case=s, ownership=o, profile=p, policy=k, **v[p])
                        for k, v in base.items()
                    )
                legacy = {}
                for p in TARGETS:
                    b = INDEX[s, o, p]
                    fresh, transplant = {}, {}
                    for m in MODELS:
                        r = read(f"calls/{b}-{m}.json")
                        src, note = old.decode(r)
                        val = run(b, m, src, PROFILES if p == "legacy" else [p])
                        if p == "legacy":
                            legacy[m] = val
                        fresh[m] = val[p]
                        policies.append(
                            dict(
                                task=b,
                                case=s,
                                ownership=o,
                                profile=p,
                                model=m,
                                law=src,
                                note=note,
                                **probes(src),
                            )
                        )
                        if o == "private":
                            transplant[m] = val[p]
                        else:
                            original = INDEX[s, "private", p]
                            source = old.decode(read(f"calls/{original}-{m}.json"))[0]
                            transplant[m] = run(original, m, source, [p])[p]
                    for mode, vals in [("fresh", fresh), ("transplant", transplant)]:
                        rows.extend(ranked(mode, s, o, p, vals, controls[s, o, p]))
                for p in PROFILES:
                    rows.extend(
                        ranked(
                            "revalue",
                            s,
                            o,
                            p,
                            {m: v[p] for m, v in legacy.items()},
                            controls[s, o, p],
                        )
                    )
    board, pairwise, loo = group_table(rows, controls)
    for name, data in (
        ("tasks", rows),
        ("paths", paths),
        ("policies", policies),
        ("controls", refs),
        ("summary", board),
        ("pairwise", pairwise),
        ("omit", loo),
        ("adaptation", sensitivity(rows)),
    ):
        save(dest, name, data)
    return manifest(dest)


def manifest(dest):
    files = {
        p.name: old.sha(p) for p in sorted(dest.iterdir()) if p.name != "manifest.json"
    }
    files.update(
        {
            f"../{name}": old.sha(HERE / name)
            for name in ("evaluate.py", "sample.json", "answers.json")
        }
    )
    return files


def pipeline(action, folder, generate):
    if action == "build":
        lock = generate(folder)
        (folder / "manifest.json").write_text(
            json.dumps(lock, indent=2, sort_keys=True) + "\n"
        )
    elif action == "verify":
        with tempfile.TemporaryDirectory() as tmp:
            lock = generate(Path(tmp) / "results")
        require(read(folder / "manifest.json") == lock, "replay mismatch")
        require(all(old.sha(folder / k) == v for k, v in lock.items()), "file drift")
    else:
        raise ValueError(action)
    print(action, folder.name, "OK")


if __name__ == "__main__":
    pipeline(sys.argv[1], OUT, build)
