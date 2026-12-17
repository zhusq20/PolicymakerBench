"""Rank one-shot decisions; no scores imputed for failed policies."""

from collections import Counter
import csv
from itertools import combinations
from math import exp
from statistics import mean, median
from evaluate import OUT, MODELS, save

EPS = 1e-10
PAIRS = list(combinations(MODELS, 2))


def good(r):
    return r["status"] == "FEASIBLE"


def outcome(a, b):
    if not (good(a) and good(b)):
        return int(good(a)) - int(good(b))
    d = float(a["utility"]) - float(b["utility"])
    return int(d > EPS) - int(d < -EPS)


def rank(r, batch):
    return 1 + sum(
        {-1: 1, 0: 0.5, 1: 0}[outcome(r, x)] for x in batch if x["model"] != r["model"]
    )


def avg(v):
    return mean(v) if v else None


def read(file):
    with (OUT / file).open() as fp:
        return list(csv.DictReader(fp))


def by_task(rows):
    groups = {}
    for r in rows:
        groups.setdefault(r["task"], {})[r["model"]] = r
    assert all(set(g) == set(MODELS) for g in groups.values())
    assert sum(map(len, groups.values())) == len(rows)
    return groups


def ranked(groups):
    out = []
    for t, group in groups.items():
        batch = list(group.values())
        ranks = {m: rank(r, batch) for m, r in group.items()}
        assert sum(ranks.values()) == len(batch) * (len(batch) + 1) / 2
        winners = [
            m for m, r in group.items() if good(r) and ranks[m] == min(ranks.values())
        ]
        row = dict(
            task=t,
            pooled=batch[0]["pooled"],
            first="+".join(winners),
            all_valid=int(all(map(good, batch))),
        )
        for m, r in group.items():
            row[m + "_rank"] = ranks[m]
            row[m + "_welfare_usd"] = r["welfare_usd"] if good(r) else None
            row[m + "_status"] = r["status"]
        out.append(row)
    return out


def summarize(groups, label):
    table = ranked(groups)
    common = [r["task"] for r in table if r["all_valid"]]
    result = []
    for m in MODELS:
        states = Counter(g[m]["status"] for g in groups.values())
        cases = [groups[t][m] for t in common]
        row = dict(
            group=label,
            model=m,
            n=len(groups),
            feasible=states["FEASIBLE"],
            invalid=states["INVALID"],
            deficit=states["DEFICIT"],
            nonpositive=states["NO_CONSUMPTION"],
            sole_first=sum(r["first"] == m for r in table),
            joint_first=sum(
                "+" in r["first"] and m in r["first"].split("+") for r in table
            ),
            mean_rank=mean(r[m + "_rank"] for r in table),
            common=len(common),
            common_rank=avg([r[m + "_rank"] for r in table if r["all_valid"]]),
        )
        for k in (
            "welfare_usd",
            "bottom_usd",
            "employment_pct",
            "net_output",
            "dividend",
        ):
            row["common_mean_" + k] = avg([float(r[k]) for r in cases])
        result.append(row)
    return sorted(result, key=lambda r: r["mean_rank"])


def pair_table(groups):
    data = []
    for a, b in PAIRS:
        outs = Counter(outcome(g[a], g[b]) for g in groups.values())
        common = [g for g in groups.values() if good(g[a]) and good(g[b])]
        valid = Counter(outcome(g[a], g[b]) for g in common)
        diff = [
            100 * (exp(float(g[a]["utility"]) - float(g[b]["utility"])) - 1)
            for g in common
        ]
        data.append(
            dict(
                left=a,
                right=b,
                left_wins=outs[1],
                tie=outs[0],
                right_wins=outs[-1],
                both_valid=len(common),
                valid_left=valid[1],
                valid_tie=valid[0],
                valid_right=valid[-1],
                median_left_cev_pct=median(diff) if diff else None,
                mean_left_cev_pct=avg(diff),
            )
        )
    return data


def main():
    groups = by_task(read("scores.csv"))
    save("ranked.csv", ranked(groups))
    save("pairwise.csv", pair_table(groups))
    result = summarize(groups, "all")
    for p in ("0.0", "0.5", "1.0"):
        subset = {
            t: g for t, g in groups.items() if next(iter(g.values()))["pooled"] == p
        }
        result.extend(summarize(subset, p))
    save("summary.csv", result)
    # All financially feasible answers, regardless of who won.
    examples = read("examples.csv")
    meds = []
    for m in MODELS:
        for p in ("all", "0.0", "0.5", "1.0"):
            rows = [
                r
                for r in examples
                if r["model"] == m
                and good(groups[r["task"]][m])
                and (p == "all" or r["pooled"] == p)
            ]
            med = dict(model=m, pooled=p, n=len(rows))
            for key in list(examples[0])[3:]:
                vals = [float(r[key]) for r in rows if r[key]]
                med[key] = median(vals) if vals else None
            meds.append(med)
    save("medians.csv", meds)


if __name__ == "__main__":
    main()
