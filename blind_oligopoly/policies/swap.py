"""Swap fixed sequences across models or remove feedback from personal transfers."""

import ast
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from math import expm1
from statistics import fmean

from blind_oligopoly import trial as t
from env_v3.law import DEFAULTS, Law
from env_v3_1.score import evaluate
from env_v5_1.oligopoly.market import MAIN, require

from .replay import save


class FixInputs(ast.NodeTransformer):
    def __init__(self, keys):
        self.keys = keys

    def visit_Name(self, node):
        if node.id in self.keys:
            return ast.Constant(DEFAULTS[node.id])
        return node


def run(job):
    case, task, mode, recipient, donor, variant, ref = job

    def active(suffix):
        def law(m):
            return json.loads(
                t.decode(t.read(f"calls/{task}-{m}-S{suffix}.json")["output"])
            )

        terms = law(recipient)
        if donor == "fixed":
            keys = set(DEFAULTS) if variant == "published" else {variant}
            tree = ast.parse(terms["person"], mode="eval")
            terms["person"] = ast.unparse(FixInputs(keys).visit(tree))
        else:
            for k in variant.split("+"):
                terms[k] = law(donor).get(k, "0")
        return Law(t.encode(terms))

    opening = active("")
    results = []
    for h, shocks in enumerate(case["paths"]):

        def revise(obs, h=h):
            return active(f"-{h}-{obs['quarter']}").source

        results.append(
            MAIN.replay(
                case["worlds"][0],
                shocks,
                opening,
                revise=revise if mode == "S" else None,
            )
        )
    score = evaluate(case["worlds"][0], results)
    err = next((x["status"] for x in results if x["status"] != "FEASIBLE"), "")
    require(err != "INVALID", task, recipient, variant)
    delta = float(ref) - score["utility"] if score else None
    return dict(
        task=task,
        mode=mode,
        recipient=recipient,
        donor=donor,
        variant=variant,
        original=float(ref),
        failure=err,
        original_minus_replacement=delta,
    )


def main():
    cases, _ = t.verify()
    orig = {
        (r["task"], r["model"], r["mode"]): r["utility"]
        for r in csv.DictReader((t.HERE / "results/tasks.csv").open())
        if not r["failure"]
    }
    jobs = []
    for task, c in cases.items():
        for mode in ("S", "H"):
            sol = orig.get((task, "Sol", mode))
            if not sol:
                continue
            for v in ("order_index", "outside", "published"):
                jobs.append((c, task, mode, "Sol", "fixed", v, sol))
            if mode == "S" and (task, "Terra", mode) in orig:
                for i, j in [("Sol", "Terra"), ("Terra", "Sol")]:
                    for v in ("person", "purchase", "person+purchase"):
                        jobs.append((c, task, mode, i, j, v, orig[task, i, mode]))
    with ProcessPoolExecutor(5) as pool:
        data = list(pool.map(run, jobs))
    save("swaps.csv", data)
    groups = []
    for key in sorted(
        set(
            (r["task"][0], r["mode"], r["recipient"], r["donor"], r["variant"])
            for r in data
        )
    ):
        g = [
            r
            for r in data
            if (r["task"][0], r["mode"], r["recipient"], r["donor"], r["variant"])
            == key
        ]
        ds = [r["original_minus_replacement"] for r in g if not r["failure"]]
        groups.append(
            dict(
                zip(("s", "mode", "recipient", "donor", "variant"), key),
                n=len(g),
                fail=len(g) - len(ds),
                wins=sum(d > 1e-10 for d in ds),
                losses=sum(d < -1e-10 for d in ds),
                cev=100 * expm1(fmean(ds)) if ds else None,
            )
        )
    save("swap_summary.csv", groups)
    print(len(data), "swaps")


if __name__ == "__main__":
    main()
