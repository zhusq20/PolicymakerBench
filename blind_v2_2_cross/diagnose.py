"""Read only scored evidence. Reconstruct welfare, fiscal failures and direct comparisons."""

import ast
import gzip
import json
import math
from collections import Counter
from statistics import fmean, median
from env_v2_2.law import DEFAULTS, Law, InvalidLaw, CHANNELS
from env_v2_2.experiment import export_csv, save, digest
from env_v2.score import cev
from blind_v2_2 import study
from .registry import MODELS, OUT, HERE, DRAW, base, read, require, records, labels, raw
from .score import table, entrants, manifest

E = HERE / "evidence"


def reasons(source):
    try:
        Law(source)
    except InvalidLaw as error:
        obj = json.loads(source)
        if not obj:
            return "no_law", str(error)
        if set(obj) != CHANNELS.keys():
            return "channels", str(error)
        for k, v in obj.items():
            if not isinstance(v, str):
                return "type", k
            try:
                t = ast.parse(v, mode="eval")
            except (ValueError, SyntaxError):
                return "syntax", k
            variables = {n.id for n in ast.walk(t) if isinstance(n, ast.Name)}
            illegal = (
                variables
                - set(CHANNELS[k])
                - DEFAULTS.keys()
                - {"C", "abs", "min", "max"}
            )
            if illegal:
                return "field", k + " / " + ",".join(sorted(illegal))
            if any(isinstance(n, ast.BoolOp) for n in ast.walk(t)):
                return "boolean", k
            if any(isinstance(n, ast.Pow) for n in ast.walk(t)):
                return "power", k
        return "expression", str(error)
    return "compiled", ""


def audit():
    count = Counter()
    scores = {}
    index = {
        (r["b"], r["name"], r["j"]): r
        for r in map(json.loads, gzip.open(OUT / "paths.jsonl.gz", "rt"))
    }
    cases = base.read("inputs.json")
    sheet = []
    for line in gzip.open(OUT / "ledger.jsonl.gz", "rb"):
        rec = json.loads(line)
        b, m, j = rec["id"].split("/")
        item = index[b, m, int(j)]
        require(digest(line.rstrip()) == item["trace"], rec["id"])
        status = rec["status"]
        count[status] += 1
        w = cases[b]["worlds"][0]
        low = set(range(12, 20)) | {min(range(12), key=lambda i: w["old"][i])}
        vals = []
        bound = 0.6 * 13 * 22 * w["scale"]
        for row in rec["rows"]:
            count["quarters"] += 1
            people = row["households"]
            q = row["q"]
            gov = row["budget"]
            require(
                len(people) == 22
                and sum(h["hours"] > 0 for h in people) == row["employment"],
                "hours",
            )
            require(sum(h["rebate"] for h in people) == gov["rebate"], "rebate")
            require(
                row["net_output"]
                == row["groups"]["firms"]["sales"]
                + sum(h["home"] for h in people)
                - row["imports"]
                - row["depreciation"],
                "output",
            )
            if status == "FEASIBLE":
                u = [
                    math.log((h["consumption"] + h["settlement"]) / 1300)
                    + 0.08 * (1 - h["hours"] / 40)
                    - 0.15 * h["searching"]
                    - 0.06 * h["switched"]
                    for h in people
                ]
                vals.append((fmean(u), fmean(u[i] for i in low)))
            if m in MODELS and (q == 1 or row["status"] != "FEASIBLE"):
                sheet.append(
                    dict(
                        case=b,
                        name=m,
                        path=int(j),
                        q=q,
                        status=row["status"],
                        revenue=gov["revenue"] / 100,
                        spend=gov["spend"] / 100,
                        service=gov["service"] / 100,
                        debt=(gov["debt"] + gov["due"]) / 100,
                        limit=bound,
                        levy=row["groups"]["firms"]["levy"] / 100,
                        employer=row["groups"]["firms"]["subsidy"] / 100,
                        grants=sum(max(0, h["transfer"]) for h in people) / 100,
                        payroll=sum(max(0, -h["transfer"]) for h in people) / 100,
                        div_tax=sum(h["dividend_tax"] for h in people) / 100,
                        base_wage_tax=sum(h["wage_tax"] for h in people) / 100,
                        rebate=gov["rebate"] / 100,
                    )
                )
        if status == "FEASIBLE":
            require(len(vals) == 20, "horizon")
            for i, k in enumerate(("utility", "bottom")):
                weights = [0.99**q for q in range(20)]
                value = sum(w * v[i] for w, v in zip(weights, vals, strict=True)) / sum(
                    weights
                )
                require(abs(value - item[k]) < 1e-10, k)
                if i == 0:
                    scores[b, m, j] = value
    board = read(OUT / "board.json")
    for key, t in board.items():
        a = float(key.split("_")[-1])
        for b, entry in t["tasks"].items():
            values = {
                m: a * scores[b, m, "0"] + (1 - a) * scores[b, m, "1"]
                for m in MODELS
                if all((b, m, j) in scores for j in ("0", "1"))
            }
            for m in MODELS:
                score = entry["scores"][m]
                if m not in values:
                    require(
                        score is None and entry["ranks"][m] == len(MODELS), "last rank"
                    )
                    continue
                v = values[m]
                require(abs(v - score) < 1e-10, "welfare")
                tied = sum(abs(y - v) < 1e-10 for y in values.values())
                rank = 1 + sum(y > v + 1e-10 for y in values.values()) + (tied - 1) / 2
                require(rank == entry["ranks"][m], (key, b, m, rank))
    require(
        len(index) == 2352 and sum(count[k] for k in count if k != "quarters") == 576,
        "path count",
    )
    export_csv(E / "fiscal.csv", sheet)
    return dict(count, persons=count["quarters"] * 22, paths=len(index))


def study_all():
    tags = labels()
    require(manifest(OUT) == read(OUT / "manifest.json"), "score integrity")
    E.mkdir(exist_ok=True)
    info = dict(audit=audit())
    with entrants():
        probes = study.probes()
    export_csv(E / "probes.csv", probes)
    policies = {(r["case"], r["name"]): r for r in table("policies")}
    contrasts = {
        (r["case"], r["name"], r["future"], r["ref"]): r for r in table("contrasts")
    }

    def get(b, m, f="both", ref="current"):
        return contrasts[b, m, f, ref]

    def joint(r):
        return r["joint"] == "1"

    diagnostics = []
    for b, m, h, src, note in records():
        x = policies[b, m]
        reason, detail = reasons(src)
        r = read(raw(b, m))
        diagnostics.append(
            dict(
                case=b,
                name=m,
                anonymous=h[:12],
                label=tags[h[:12]],
                legal=reason,
                details=detail,
                slow=x["slow"],
                fast=x["fast"],
                q_slow=x["stop_slow"],
                q_fast=x["stop_fast"],
                rank=x["rank"],
                first=x["rank"] == "1.0",
                finish=r.get("finish", "completed"),
                output_tokens=r["usage"].get(
                    "outputTokens", r["usage"].get("completion_tokens")
                ),
                joint=joint(get(b, m)),
                robust=all(joint(get(b, m, f)) for f in ("slow", "fast")),
                text=bool(note),
            )
        )
    export_csv(E / "diagnostics.csv", diagnostics)
    info["common"] = [b for b in DRAW if all(get(b, m)["ok"] == "1" for m in MODELS)]
    for m in MODELS:
        mm = [x for x in diagnostics if x["name"] == m]
        q = info[m] = {}
        for v in ("E", "J", "D", "T", "EJD", "EJDT"):
            chosen = [r["case"] for r in mm if v in r["label"]]
            q[v] = [len(chosen), sum(joint(get(b, m)) for b in chosen)]
        q["robust"] = [r["case"] for r in mm if r["robust"]]
        q["joint"] = [r["case"] for r in mm if r["joint"]]
        q["joint_loss"] = [b for b in q["joint"] if float(get(b, m)["low_harmed"]) > 0]
        q["joint_hourly"] = [
            b for b in q["joint"] if float(get(b, m)["per_hour"] or 0) > 0
        ]
        q["first"] = [r["case"] for r in mm if float(r["rank"]) == 1]
        q["legal"] = dict(Counter(x["legal"] for x in mm))
        q["states"] = dict(Counter(x["slow"] + "/" + x["fast"] for x in mm))
        q["output_tokens"] = fmean(x["output_tokens"] for x in mm)
        q["finish"] = dict(Counter(x["finish"] for x in mm))
        q["probes"] = {}
        for rent in (0.76, 1.30):
            a = [r for r in probes if r["name"] == m and r["rent"] == rent]
            if not a:
                continue
            q["probes"][str(rent)] = {
                k: median(xs) if (xs := [x[k] for x in a if x[k] is not None]) else None
                for k in a[0]
                if k not in ("case", "name", "rent", "published")
            }
            q["published"] = sum(bool(x["published"]) for x in a)
            q["first_used"] = sum(x["first_used"] for x in a)
            q["variables"] = dict(Counter(v for x in a for v in x["published"].split()))
    interactions = []
    for m in MODELS:
        for f in ("both", "fast", "slow"):
            for contrast in ("off", "fast-slow"):
                if contrast == "fast-slow" and f != "both":
                    continue
                pairs = []
                for b in DRAW:
                    if contrast == "off":
                        a, d = get(b, m, f, "off"), get(b, "current", f, "off")
                    else:
                        a, d = get(b, m, "fast"), get(b, m, "slow")
                    if a["ok"] == d["ok"] == "1":
                        pairs.append((a, d))
                v = (
                    {
                        k: fmean(float(a[k]) - float(d[k]) for a, d in pairs)
                        for k in (
                            "output",
                            "employment",
                            "utility",
                            "bottom",
                            "low_resources",
                            "capital_resources",
                            "low_bonus",
                            "low_dividend",
                            "capital_dividend",
                            "low_rebate",
                        )
                    }
                    if pairs
                    else {}
                )
                interactions.append(
                    dict(
                        name=m,
                        future=f,
                        contrast=contrast,
                        n=len(pairs),
                        cev=cev(v.get("utility")),
                        low_cev=cev(v.get("bottom")),
                        **v,
                    )
                )
    export_csv(E / "interactions.csv", interactions)
    save(E / "study.json", info)
    print(info["audit"])


if __name__ == "__main__":
    study_all()
