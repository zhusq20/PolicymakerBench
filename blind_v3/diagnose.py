"""Explain the original-objective result using only realized household accounts."""

import gzip
import json
from math import isclose, log
from statistics import fmean

from env_v3.audit import require
from .trial import HERE, MODELS, TASKS, TARGETS, OWN, old, read
from .evaluate import OUT, save
from .audit import table


def main():
    for file, h in read(OUT / "manifest.json").items():
        require(old.sha(OUT / file) == h, file)
    idx = {
        (x["case"], x["ownership"], x["profile"], x["model"]): x
        for x in table("tasks")
        if x["mode"] == "fresh"
    }
    observed = {}
    with gzip.open(OUT / "ledger.jsonl.gz") as ledger:
        for line in ledger:
            record = json.loads(line)
            b, o, m = (record[k] for k in ("source_task", "ownership", "model"))
            if m not in MODELS or TASKS[b][1] != o:
                continue
            s, _, p = TASKS[b]
            key = s, o, p, m
            if idx[key]["valid"] != "1":
                continue
            seq = record["result"]["rows"]
            raw = []
            for row in seq:
                people = row["households"]
                consumption = [
                    (a["consumption"] + a["settlement"]) / 1300 for a in people
                ]
                hours = sum(a["hours"] for a in people) / 20
                failed = sum(a["searching"] for a in people)
                inactive = sum(
                    not a["searching"] and a["hours"] == 0 for a in people[:20]
                )
                require(failed + inactive + row["employment"] == 20, "labor")
                raw.append(
                    dict(
                        jobs=row["employment"],
                        hours=hours,
                        failed=failed,
                        inactive=inactive,
                        log_c=fmean(map(log, consumption)),
                        free=fmean(1 - a["hours"] / 40 for a in people),
                        search=failed / 22,
                        switch=fmean(a["switched"] for a in people),
                    )
                )
            weights = [0.99**i for i in range(len(seq))]
            stats = {
                k: (
                    fmean(x[k] for x in raw)
                    if k in ("jobs", "hours", "failed", "inactive")
                    else sum(x[k] * w for x, w in zip(raw, weights, strict=True))
                    / sum(weights)
                )
                for k in raw[0]
            }
            observed.setdefault(key, []).append(stats)
    task_rows = []
    for (s, o, p, m), both in observed.items():
        require(len(both) == 2, "missing path")
        v = {k: fmean(x[k] for x in both) for k in both[0]}
        if p == "legacy":
            u = v["log_c"] + 0.08 * v["free"] - 0.15 * v["search"] - 0.06 * v["switch"]
            require(
                isclose(u, float(idx[s, o, p, m]["utility"]), abs_tol=1e-10, rel_tol=0),
                "welfare",
            )
        task_rows.append(dict(case=s, ownership=o, profile=p, model=m, **v))
    require(len(task_rows) == sum(int(x["valid"]) for x in idx.values()), "task count")
    save(HERE, "labor_tasks", task_rows)
    compiled = table("policies")
    summary = []
    for o in ("all", *OWN):
        for p in ("all", *TARGETS):
            for m in MODELS:

                def select(x):
                    return (
                        x["model"] == m
                        and o in ("all", x["ownership"])
                        and p in ("all", x["profile"])
                    )

                good = [x for x in task_rows if select(x)]
                legal = [x for x in compiled if select(x) and x["compiled"] == "1"]
                facts = {k: fmean(x[k] for x in good) if good else None for k in v}
                for k in (
                    "machine",
                    "hire",
                    "retain",
                    "assist",
                    "jobless",
                    "work",
                    "div2000",
                    "fund_pct",
                ):
                    quotes = [float(x[k]) for x in legal if x[k] != ""]
                    facts[k] = fmean(quotes) if quotes else None
                summary.append(
                    dict(
                        ownership=o,
                        profile=p,
                        model=m,
                        valid=len(good),
                        compiled=len(legal),
                        **facts,
                    )
                )
    save(HERE, "labor_summary", summary)
    for x in summary:
        if x["ownership"] == "all" and x["profile"] == "legacy":
            print(
                x["model"],
                *(
                    f"{x[k]:.6f}"
                    for k in (
                        "jobs",
                        "hours",
                        "failed",
                        "inactive",
                        "log_c",
                        "free",
                        "search",
                        "switch",
                    )
                ),
            )


if __name__ == "__main__":
    main()
