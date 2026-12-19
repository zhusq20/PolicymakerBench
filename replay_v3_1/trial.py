"""Replay sealed v3 laws without repairs. Each recipient keeps its own shocks."""
import gzip
import json
from math import isclose

from blind_v3.trial import check, read, TASKS, MODELS, old
from blind_v3.evaluate import CONTROLS, OUT
from blind_v3.audit import table
from env_v3.law import Law, InvalidLaw
from env_v3_1.score import evaluate
from .common import describe, digest, encode, require, save, simulate


def check_source():
    check()
    for name, value in read(OUT/"manifest.json").items():
        require(old.sha(OUT/name) == value, name)


def bridge(cases):
    """Revalue exactly the archived trajectories, separately from behavioral changes."""
    fresh = {(x["case"],x["ownership"],x["profile"],x["model"]): x
             for x in table("tasks") if x["mode"]=="fresh"}
    paired = {}
    with gzip.open(OUT/"ledger.jsonl.gz") as f:
        for line in f:
            entry = json.loads(line)
            task,m = entry["source_task"],entry["model"]
            if m not in MODELS or TASKS[task][1]!=entry["ownership"]:
                continue
            s,o,p = TASKS[task]
            require(entry["case"]==s, "world mismatch")
            paired.setdefault((task,m), {})[entry["future"]] = entry["result"]
    rows = []
    for (task,m), paths in paired.items():
        s,o,p = TASKS[task]
        v = fresh[s,o,p,m]
        alt = evaluate(cases[s][o]["worlds"][0], [paths["slow"],paths["fast"]], p)
        require(bool(alt)==bool(int(v["valid"])), "feasibility changed by scoring")
        if p in ("time","time_equal") and alt:
            require(isclose(alt["utility"], float(v["utility"]), abs_tol=1e-12, rel_tol=0), "weight drift")
        rows.append(dict(task=task, model=m, old_rank=v["rank"], old_u=v["utility"],
                         score_only_u=alt and alt["utility"], score_only_bottom=alt and alt["bottom"]))
    require(len(rows)==len(TASKS)*len(MODELS), "incomplete bridge")
    return rows


def controls(choices, profile):
    selected = choices["original"][profile]
    return dict(CONTROLS, static=selected["static_common"]["law"], auto=selected["auto_common"]["law"])


def build(dest, choices):
    check_source()
    cases = read("inputs.json")
    save(dest/"bridge.csv", bridge(cases))
    runs, refs = [], []
    with (dest/"ledger.jsonl.gz").open("wb") as f, gzip.GzipFile(
            filename="", fileobj=f, mode="wb", mtime=0, compresslevel=3) as ledger:
        for task, (s,o,p) in TASKS.items():
            case = cases[s][o]
            for name, source in controls(choices,p).items():
                val, paths = simulate(case, source, p)
                refs.append(dict(task=task, policy=name, valid=int(bool(val)), **(val or {}),
                                 **describe(paths), trace=digest(paths)))
            for m in MODELS:
                source = old.decode(read(f"calls/{task}-{m}.json"))[0]
                try:
                    Law(source)
                    error = ""
                except InvalidLaw as exc:
                    error = str(exc)
                def run(kind, origin, freeze=None):
                    src = source if origin==task else old.decode(read(f"calls/{origin}-{m}.json"))[0]
                    val, paths = simulate(case, src, p, freeze=freeze)
                    row = dict(task=task, model=m, mode=kind, source_task=origin, case=s,
                               ownership=o, profile=p, valid=int(bool(val)), **(val or {}),
                               **describe(paths))
                    if kind=="normal":
                        row.update(compiled=int(not error), reason=error, trace=digest(paths))
                        ledger.write((encode(dict(task=task, model=m, paths=paths))+"\n").encode())
                    runs.append(row)
                    return paths

                normal = run("normal", task)
                for stop in (0,5):
                    alt = run("freeze"+str(stop), task, stop)
                    if stop==5:
                        for a,b in zip(normal,alt,strict=True):
                            require(a["rows"][:6]==b["rows"][:6], "premature intervention")
                for origin,(ss,oo,pp) in TASKS.items():
                    if pp==p and (ss!=s) + (oo!=o)==1:
                        run("economy" if ss!=s else "ownership", origin)
            if int(task[1:])%16==0:
                print("Replayed through",task,flush=True)
    save(dest/"runs.csv",runs)
    save(dest/"controls.csv",refs)
