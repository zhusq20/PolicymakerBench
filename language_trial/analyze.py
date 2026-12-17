"""Diagnostics only. No policy selection. All new expressions come from the frozen translations."""

from collections import defaultdict
from itertools import combinations
import csv
from statistics import mean, median
from math import exp
from protocol import DIRECT
from pipeline import target, text
from recheck import question
from lock import LEDGER, load
from score import OUT, BRANCHES, IDENTITY, HERE, MODELS, ev, ranking, code


def read(path):
    with path.open() as fp:
        return list(csv.DictReader(fp))


def save(name, rows):
    ev.OUT = OUT
    ev.save(name, rows)


def usage():
    log = defaultdict(list)
    for d in [
        "policies",
        "clarify",
        "translated",
        "pilot",
        "pilot_slots",
        "pilot_low",
        "pilot_medium",
    ]:
        for p in sorted((HERE / d).glob("*.json")):
            rec = load(p)
            role = d
            if d == "translated":
                s = p.stem.split("-")[1]
                role = "translator_" + ("review" if s.startswith("review") else s)
            log[role, rec["model"], rec.get("effort", "local")].append(rec)
    rows = []
    for (role, m, effort), recs in log.items():
        amt = [r["usage"] for r in recs]
        i = sum(a.get("inputTokens", a.get("prompt_tokens")) for a in amt)
        o = sum(a.get("outputTokens", a.get("completion_tokens")) for a in amt)
        c = sum(
            a.get(
                "cachedInputTokens",
                a.get("prompt_tokens_details", {}).get("cached_tokens", 0),
            )
            for a in amt
        )
        assert i + o == sum(a.get("totalTokens", a.get("total_tokens")) for a in amt)
        rows.append(
            dict(
                role=role,
                model=m,
                effort=effort,
                calls=len(amt),
                input_tokens=i,
                cached_input_tokens=c,
                uncached_input_tokens=i - c,
                output_tokens=o,
                total_tokens=i + o,
                median_seconds=median(r["elapsed"] for r in recs),
            )
        )
    save("usage.csv", rows)
    print(
        "translator",
        {
            k: sum(r[k] for r in rows if r["role"].startswith("translator"))
            for k in list(rows[0])[3:-1]
        },
    )


def compare():
    all_sets = {
        "code": DIRECT / "results",
        "rates": DIRECT / "rates/results",
        **BRANCHES,
    }
    data = {s: ranking.by_task(read(d / "scores.csv")) for s, d in all_sets.items()}
    ranks = {
        s: {r["task"]: r for r in read(d / "ranked.csv")} for s, d in all_sets.items()
    }
    summary = []
    for group, folder in all_sets.items():
        for r in read(folder / "summary.csv"):
            if r["group"] == "all":
                summary.append(
                    dict(
                        round=group,
                        **{
                            k: r[k]
                            for k in (
                                "model",
                                "feasible",
                                "invalid",
                                "deficit",
                                "nonpositive",
                                "sole_first",
                                "joint_first",
                                "mean_rank",
                            )
                        },
                    )
                )
    save("rounds.csv", summary)
    ledger = {r["key"]: r for r in read(LEDGER)}
    checked = data["reviewed"]
    audit = []
    for t, g in checked.items():
        for m, r in g.items():
            k = IDENTITY[t, m]
            before = data["automatic"][t][m]
            after = r["version"]
            q = question(k)
            a = text(target(k, "reply")) if q else None
            notes = " / ".join(
                load(target(k, s))["note"]
                for s in ledger[k]["record"].split()
                if s.startswith("review") or s == "query"
            )
            audit.append(
                dict(
                    task=t,
                    model=m,
                    key=k,
                    question=q,
                    answer=a,
                    notes=notes,
                    auto=before["status"],
                    final=r["status"],
                    previous_welfare=before["welfare_usd"],
                    final_welfare=r["welfare_usd"],
                    reason=r["reason"],
                    version=after,
                )
            )
    save("review.csv", audit)
    fields = [
        "welfare_usd",
        "bottom_usd",
        "employment_pct",
        "net_output",
        "dividend",
        "displaced",
        "rehired",
    ]
    bymetric = []
    for left, right in combinations(MODELS, 2):
        for key in fields:
            pairs = [
                (float(d[left][key]), float(d[right][key]))
                for d in checked.values()
                if ranking.good(d[left]) and ranking.good(d[right])
            ]
            if not pairs:
                continue
            delta = [a - b for a, b in pairs]
            bymetric.append(
                dict(
                    left=left,
                    right=right,
                    metric=key,
                    common=len(pairs),
                    left_higher=sum(d > 1e-10 for d in delta),
                    right_higher=sum(d < -1e-10 for d in delta),
                    mean_left=mean(a for a, b in pairs),
                    mean_right=mean(b for a, b in pairs),
                    mean_difference=mean(delta),
                    median_difference=median(delta),
                )
            )
    save("metrics.csv", bymetric)
    cross = []
    for name in ("code", "rates"):
        for m in MODELS:
            pairs = [
                (g[m], data[name][t][m])
                for t, g in checked.items()
                if ranking.good(g[m]) and ranking.good(data[name][t][m])
            ]
            d = [
                100 * (exp(float(a["utility"]) - float(b["utility"])) - 1)
                for a, b in pairs
            ]
            cross.append(
                dict(
                    model=m,
                    comparison=name,
                    common=len(pairs),
                    language_higher=sum(x > 1e-8 for x in d),
                    prior_higher=sum(x < -1e-8 for x in d),
                    median_language_change_pct=median(d) if d else None,
                )
            )
    save("same_model.csv", cross)
    # Post hoc diagnostic. Only remove zero-width spaces in automatic output.
    fixed = []
    for t, g in data["automatic"].items():
        for m, r in g.items():
            k = r["key"]
            s = text(target(k, r["version"]))
            if "\u200b" in s:
                f = checked[t][m]
                assert code(s.replace("\u200b", "")) == code(
                    text(target(k, f["version"]))
                )
                fixed.append((t, m))
                g[m] = f
    assert fixed == [("L11", "Sol")]
    save("format_only.csv", ranking.summarize(data["automatic"], "strip_U+200B"))
    save(
        "winners.csv",
        [
            dict(
                task=t,
                **{s: v[t]["first"] for s, v in ranks.items()},
                format_only=rr["first"],
            )
            for t, rr in zip(checked, ranking.ranked(data["automatic"]), strict=True)
        ],
    )


if __name__ == "__main__":
    usage()
    compare()
