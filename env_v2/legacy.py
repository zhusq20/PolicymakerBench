from pathlib import Path
from statistics import mean
import math
import sys

sys.path.insert(0, str(Path("direct_trial").resolve()))
import evaluate as ev

worlds = ev.draw()
folder = Path("language_trial/results/policies")
for model, source in [("Astra", "L17"), ("Sol", "L08")]:
    rules = {s: ev.compile_rule((folder / f"{s}-{model}.py.txt").read_text())
             for s in worlds}
    runs = {(t, s): ev.economy.run(rule, world)
            for t, world in worlds.items() for s, rule in rules.items()}
    assert all(r["status"] == "FEASIBLE" for r in runs.values())
    u = {k: r["utility"] for k, r in runs.items()}
    gaps = []
    for t in worlds:
        other = [s for s in worlds if s != t]
        pick = max(other, key=lambda s: mean(u[d, s] for d in other))
        gaps.append(u[t, t] - u[t, pick])
    print(model, sum(g > 0 for g in gaps), round(100 * math.expm1(mean(gaps)), 2))

    def no_hiring_credit(channel, *args):
        if channel == "employer" and args[-1] == 1:
            return 0.0
        return rules[source](channel, *args)

    changes = []
    for t, world in worlds.items():
        before = runs[t, source]
        after = ev.economy.run(no_hiring_credit, world)
        assert after["status"] == "FEASIBLE"
        for key in ("rehired", "nonemployed", "net_output"):
            assert abs(after[key] - before[key]) < 1e-9
        changes.append(after["utility"] - before["utility"])
    print(source, sum(x > 1e-9 for x in changes), sum(abs(x) <= 1e-9 for x in changes))
