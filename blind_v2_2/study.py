"""Independent ledger checks, paired summaries and standardized contract probes."""

import ast
import gzip
import json
import math
from collections import Counter
from statistics import fmean
from env_v2_2.law import Law, InvalidLaw, DEFAULTS, CHANNELS
from env_v2_2.engine import settle
from env_v2_2.experiment import export_csv, save, digest
from env_v2.score import cev
from .trial import HERE, read, records, MODELS, DRAW, sha
from .evaluate import OUT
from .explorer import rows


def audit():
    idx = {
        (x["b"], x["name"], x["j"]): x
        for x in map(json.loads, gzip.open(OUT / "paths.jsonl.gz", "rt"))
    }
    count = Counter()
    scores = {}
    with gzip.open(OUT / "ledger.jsonl.gz", "rt") as stream:
        for line in stream:
            r = json.loads(line)
            b, m, j = r["id"].split("/")
            x = idx[b, m, int(j)]
            assert x["trace"] == digest(line.rstrip().encode())
            count[r["status"]] += 1
            us = []
            for row in r["rows"]:
                count["quarters"] += 1
                p = row["households"]
                assert (
                    len(p) == 22 and sum(h["hours"] > 0 for h in p) == row["employment"]
                )
                assert (
                    row["net_output"]
                    == row["groups"]["firms"]["sales"]
                    + sum(h["home"] for h in p)
                    - row["imports"]
                    - row["depreciation"]
                )
                assert sum(h["rebate"] for h in p) == row["budget"]["rebate"]
                if r["status"] == "FEASIBLE":
                    us.append(
                        sum(
                            math.log((h["consumption"] + h["settlement"]) / 1300)
                            + 0.08 * (1 - h["hours"] / 40)
                            - 0.15 * h["searching"]
                            - 0.06 * h["switched"]
                            for h in p
                        )
                        / 22
                    )
            if r["status"] == "FEASIBLE":
                w = [0.99**i for i in range(20)]
                u = sum(v * t for v, t in zip(us, w, strict=True)) / sum(w)
                assert abs(u - x["utility"]) < 1e-10
                scores[b, m, j] = u
    board = read(OUT / "board.json")["all_0.5"]["tasks"]
    for b, t in board.items():
        a = {
            m: sum(scores[b, m, j] for j in ("0", "1")) / 2
            for m in MODELS
            if all((b, m, j) in scores for j in ("0", "1"))
        }
        for m in MODELS:
            if m not in a:
                assert t["scores"][m] is None and t["ranks"][m] == 4
            else:
                assert abs(a[m] - t["scores"][m]) < 1e-10
                assert (
                    t["ranks"][m]
                    == 1
                    + sum(v > a[m] + 1e-10 for v in a.values())
                    + (sum(abs(v - a[m]) < 1e-10 for v in a.values()) - 1) / 2
                )
    return dict(count, persons=count["quarters"] * 22, paths=len(idx))


def probes():
    # Illustrative contracts in fixed weekly dollars; only rent differs.
    out = []
    for b, m, h, src, _ in records():
        try:
            law = Law(src)
        except InvalidLaw:
            continue
        used = {
            n.id
            for t in json.loads(src).values()
            for n in ast.walk(ast.parse(t, mode="eval"))
            if isinstance(n, ast.Name)
        }
        for rent in (1.30, 0.76):
            stats = DEFAULTS | dict(rent=rent)

            def amount(k, *args):
                try:
                    return settle(law, stats, k, args) / 1300
                except InvalidLaw:
                    return None

            row = dict(
                case=b,
                name=m,
                rent=rent,
                published=" ".join(sorted(used & DEFAULTS.keys())),
                first_used=int("first" in used),
            )
            for sw in (0, 1):
                for staff in (0, 1):
                    row[f"tax{sw}{staff}"] = amount("purchase", 1100, sw, staff, 130000)
            row.update(
                hire=amount("employer", 1100, 1, 0, 0, 0),
                keep=amount("employer", 1100, 0, 0, 0, 0),
                first=amount("employer", 1100, 0, 200, 0, 1),
                repeat=amount("employer", 1100, 0, 200, 0, 0),
                course=amount("course", 200),
                jobless=amount("person", 1100, 0, 1),
                back=amount("person", 1100, 800, 1),
                stay=amount("person", 1100, 1100, 0),
                small=amount("owner", 100),
                large=amount("owner", 2000),
            )
            out.append(row)
    return out


def study():
    for name, h in read(OUT / "manifest.json").items():
        if (OUT / name).exists() and sha(OUT / name) != h:
            raise ValueError(name)
    evidence = HERE / "evidence"
    evidence.mkdir(exist_ok=True)
    export_csv(evidence / "probes.csv", probes())
    out = dict(audit=audit())
    p = rows("policies")
    c = {(r["case"], r["name"], r["future"], r["ref"]): r for r in rows("contrasts")}

    def get(b, m, f="both", ref="current"):
        return c[b, m, f, ref]

    def joint(r):
        return r["joint"] == "1"

    for m in MODELS:
        mm = [r for r in p if r["name"] == m]
        q = out[m] = {}
        for v in ("E", "J", "D", "T", "EJD", "EJDT"):
            chosen = [r["case"] for r in mm if v in r["code"]]
            q[v] = [len(chosen), sum(joint(get(b, m)) for b in chosen)]
        q["robust"] = [
            b for b in DRAW if all(joint(get(b, m, f)) for f in ("fast", "slow"))
        ]
        q["joint"] = [b for b in DRAW if joint(get(b, m))]
        q["joint_loss"] = [b for b in q["joint"] if float(get(b, m)["low_harmed"]) > 0]
        q["first"] = sum(float(r["rank"]) == 1 for r in mm)
        q["same"] = len(set(tuple(r[k] for k in CHANNELS) for r in mm))
    out["interaction"] = []
    # Difference-in-differences on identical mandates and feasible paths only.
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
                out["interaction"].append(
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
    save(evidence / "study.json", out)
    print(out["audit"])


if __name__ == "__main__":
    study()
