"""Retrospective policy diagnostics on sealed answers. Never query a model."""

import csv
import json
from concurrent.futures import ProcessPoolExecutor
from math import isclose, log
from pathlib import Path
from statistics import fmean

from blind_oligopoly import trial as t
from env_v3.law import InvalidLaw, Law, policy
from env_v3_1.score import evaluate
from env_v5_1.oligopoly.market import MAIN, require

HERE = Path(__file__).parent
BASE = json.loads(policy().source)


def save(name, data):
    with (HERE / name).open("w", newline="") as f:
        fields = list(dict.fromkeys(k for r in data for k in r))
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def measures(paths):
    rows = [r for p in paths for r in p["rows"]]
    people = [h for r in rows for h in r["households"]]
    workers = [h for h in people if h["uid"] < 20]
    firms = [f for r in rows for f in r["firms"]]

    def rate(numerator, denominator):
        return 100 * numerator / denominator if denominator else None

    def dollars(samples, key):
        return fmean(x[key] for x in samples) / 1300 if samples else None

    def invoice(machine):
        group = [f for f in firms if f["machine" if machine else "assisted"]]
        return rate(sum(x["levy"] for x in group), sum(x["invoice"] for x in group))

    def discount(key):
        return fmean(
            sum(0.99**i * key(r) for i, r in enumerate(p["rows"]))
            / sum(0.99**i for i in range(20))
            for p in paths
        )

    def consumption(row):
        return [(h["consumption"] + h["settlement"]) / 1300 for h in row["households"]]

    meanlog = discount(lambda r: log(fmean(consumption(r))))
    equality = discount(
        lambda r: fmean(map(log, consumption(r))) - log(fmean(consumption(r)))
    )
    leisure = discount(
        lambda r: 0.08 * (1 - fmean(h["hours"] for h in r["households"]) / 40)
    )
    switching = discount(
        lambda r: -0.06 * fmean(h["switched"] for h in r["households"])
    )
    require(
        isclose(
            meanlog + equality + leisure + switching,
            fmean(p["utility"] for p in paths),
            abs_tol=1e-10,
        ),
        "decomp",
    )
    return dict(
        auto_rate=invoice(True),
        assist_rate=invoice(False),
        dividend_rate=rate(
            sum(h["dividend_tax"] for h in people), sum(h["dividend"] for h in people)
        ),
        nonwork=dollars([h for h in workers if not h["hours"]], "transfer"),
        employed=dollars([h for h in workers if h["hours"]], "transfer"),
        worker_transfer=dollars(workers, "transfer"),
        investor_transfer=dollars([h for h in people if h["uid"] >= 20], "transfer"),
        employer=dollars([h for h in workers if h["hours"]], "employer_aid"),
        training=sum(r["tuition_grants"] for r in rows) / 200,
        funded=int(any(r["ai"]["subscription"] for r in rows)),
        public_dollars=sum(r["ai"]["subscription"] for r in rows) / 200,
        rebate=dollars(people, "rebate"),
        worker_cons=dollars(workers, "consumption"),
        owner_cons=dollars([h for h in people if h["uid"] >= 20], "consumption"),
        jobs=fmean(r["employment"] for r in rows),
        net_output=fmean(r["net_output"] for r in rows) / 2200,
        meanlog=meanlog,
        equality=equality,
        leisure=leisure,
        switching=switching,
    )


def run(case, task, model, mode, replace=None):
    def load(suffix):
        if model == "current":
            return policy()
        raw = t.read(
            f"calls/{task}-{model}-{'S' if mode == 'H' else mode}{suffix}.json"
        )["output"]
        law = Law(t.decode(raw))
        if replace:
            terms = json.loads(law.source)
            terms.update(replace)
            return Law(t.encode(terms))
        return law

    try:
        opening = load("")
    except InvalidLaw as exc:
        return dict(failure="INVALID", q=1, reason=str(exc))
    paths = []
    for side, shocks in enumerate(case["paths"]):

        def revise(obs, side=side):
            return load(f"-{side}-{obs['quarter']}").source

        paths.append(
            MAIN.replay(
                case["worlds"][0],
                shocks,
                opening,
                revise=revise if mode == "S" else None,
                detail=not replace,
            )
        )
    errors = [(r["q"], h, r) for h, r in enumerate(paths) if r["status"] != "FEASIBLE"]
    if errors:
        q, h, r = min(errors)
        return dict(failure=r["status"], q=q, reason=r.get("reason", ""), side=h)
    score = evaluate(case["worlds"][0], paths)
    return dict(
        failure="",
        utility=score["utility"],
        bottom=score["bottom"],
        **(measures(paths) if not replace else {}),
    )


def work(pair):
    case, r = pair
    task, model, mode = r["task"], r["model"], r["mode"]
    key = dict(task=task, model=model, mode=mode)
    actual = run(case, task, model, mode)
    require(
        actual["failure"] == r["failure"]
        and (
            r["failure"]
            or all(
                isclose(float(r[k]), actual[k], abs_tol=1e-10)
                for k in ("utility", "bottom", "jobs")
            )
        ),
        key,
    )
    records = [dict(**key, variant="original", **actual)]
    if mode == "S" and not r["failure"]:
        for k, v in BASE.items():
            records.append(
                dict(**key, variant=k, **run(case, task, model, mode, {k: v}))
            )
        records.append(
            dict(
                **key,
                variant="only_dividend",
                **run(
                    case,
                    task,
                    model,
                    mode,
                    {k: v for k, v in BASE.items() if k != "owner"},
                ),
            )
        )
    if mode == "H" and r["failure"] == "DEBT_LIMIT":
        for k in ("person", "employer"):
            records.append(
                dict(**key, variant=k, **run(case, task, model, mode, {k: "0"}))
            )
    return records


def main():
    cases, _ = t.verify()
    require(
        all(t.sha(t.HERE / f) == h for f, h in t.read("answers.json").items()),
        "answer seal",
    )
    require(
        t.sha(t.HERE / "results/tasks.csv")
        == t.read("results/manifest.json")["tables"]["tasks.csv"],
        "table",
    )
    with (t.HERE / "results/tasks.csv").open() as f:
        tasks = list(csv.DictReader(f))
    with ProcessPoolExecutor(5) as pool:
        results = [
            r
            for batch in pool.map(work, [(cases[q["task"]], q) for q in tasks])
            for r in batch
        ]
    save("replays.csv", results)
    print(
        "Verified",
        len(tasks),
        "originals and",
        len(results) - len(tasks),
        "counterfactuals",
    )


if __name__ == "__main__":
    main()
