"""Reproduce public examples and look for mechanical solutions before testing LLMs."""

import csv
import json
import math
from itertools import product
from simulator import CONTROL, ROOT, WORLDS, ZERO, compare, parse, simulate

REPORTS = ROOT / "reports"


def save(name, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (REPORTS / name).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def examples():
    rows = []
    for path in sorted((ROOT / "examples").glob("*.json")):
        p = parse(path.read_bytes())
        for name, world in WORLDS.items():
            scores = compare(p, world)
            extra = {}
            if scores["status"] == "FEASIBLE":
                for penalty in (0.0, 0.30):
                    extra[f"cev_pct_penalty_{penalty}"] = compare(p, world, penalty)[
                        "cev_pct"
                    ]
            rows.append(dict(policy=path.stem, world=name, **scores, **extra))
    save("examples.csv", rows)
    control_rows = []
    for row in rows:
        if row["world"] != "central" or row["status"] != "FEASIBLE":
            continue
        path = ROOT / "examples" / (row["policy"] + ".json")
        control = compare(parse(path.read_bytes()), CONTROL)
        if control["status"] != "FEASIBLE":
            continue
        # Utility difference in differences, in log points x 100.
        change = 100 * (
            math.log1p(row["cev_pct"] / 100) - math.log1p(control["cev_pct"] / 100)
        )
        control_rows.append(
            dict(
                policy=row["policy"],
                central_cev_pct=row["cev_pct"],
                no_tech_cev_pct=control["cev_pct"],
                incremental_log_points=change,
            )
        )
    save("control.csv", control_rows)


def grid():
    # Exhaust a small fixed grid without claiming a global optimum. Separate the
    # public central world, the worst public world and the protected group.
    rows = []
    refs = {k: simulate(ZERO, w) for k, w in WORLDS.items()}
    for rate, credit, profits, benefit, wage_loss in product(
        (0.0, 0.15, 0.30, 0.5),
        (0.0, 0.4, 0.8),
        (0.0, 0.175, 0.35),
        (0.0, 0.3, 0.6),
        (0.0, 0.4, 0.8),
    ):
        p = dict(
            ZERO,
            software=rate,
            robot=rate,
            joint=credit,
            profits=profits,
            nonemployment=benefit,
            wage_loss=wage_loss,
        )
        results = {
            k: compare(p, world, reference=refs[k]) for k, world in WORLDS.items()
        }
        ok = all(v["status"] == "FEASIBLE" for v in results.values())
        row = dict(
            **p, feasible_all=ok, central_cev_pct=results["central"].get("cev_pct")
        )
        if ok:
            worst = min(results, key=lambda k: results[k]["cev_pct"])
            row.update(
                worst_cev_pct=results[worst]["cev_pct"],
                worst_world=worst,
                min_bottom_cev_pct=min(v["bottom_cev_pct"] for v in results.values()),
            )
        rows.append(row)
    save("grid.csv", rows)
    feasible = [r for r in rows if r["feasible_all"]]
    protected = [r for r in feasible if r["min_bottom_cev_pct"] >= -1e-9]
    best = max(feasible, key=lambda r: r["central_cev_pct"])
    robust = max(feasible, key=lambda r: r["worst_cev_pct"])
    safe_max = max(r["worst_cev_pct"] for r in protected)
    ties = [r for r in protected if abs(r["worst_cev_pct"] - safe_max) < 1e-9]
    summary = dict(
        tested=len(rows),
        feasible_all=len(feasible),
        protected=len(protected),
        best_central_of_feasible=best,
        best_worst_of_feasible=robust,
        best_worst_of_protected_ties=ties,
    )
    (REPORTS / "grid.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    examples()
    grid()
