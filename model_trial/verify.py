"""Check archived ballots and replay all 36 retained policies via the original CLI."""

import csv
import json
from collections import Counter
import math
import subprocess
import sys
from trial import HERE, MODELS, WORLDS, REF, sim
from analyze import OUT, read

for m in MODELS:
    for t in WORLDS:
        for i in range(1, 4):
            assert len(read(m, t, i)) == 8
with (OUT / "trials.csv").open() as f:
    xs = [r for r in csv.DictReader(f) if r["method"] in MODELS and r["slot"] != "0"]
assert len(xs) == 288
print("All model slots", Counter(r["status"] for r in xs))
with (OUT / "selected.csv").open() as f:
    records = [r for r in csv.DictReader(f) if r["method"] in MODELS]
assert len(records) == 36
for r in records:
    t = r["task"]
    source = OUT / "policies" / f"{r['method']}_{t}{r['rep']}.json"
    y = json.loads(
        subprocess.check_output(
            [sys.executable, "-B", str(HERE.parent / "simulator.py"), str(source)]
        )
    )["worlds"][WORLDS[t]]
    assert y["status"] == "FEASIBLE"
    for k in ("utility", "bottom_utility", "net_output", "dividend", "nonemployed"):
        assert math.isclose(y[k], float(r[k]), abs_tol=1e-9)
    for field, metric in [("utility", "cev_pct"), ("bottom_utility", "bottom_cev_pct")]:
        assert math.isclose(
            sim.welfare_change(y[field], REF[t][field]), float(r[metric]), abs_tol=1e-9
        )
    v = max(
        [0]
        + [
            float(x["cev_pct"])
            for x in xs
            if all(x[k] == r[k] for k in ("task", "rep", "method"))
            and x["status"] == "FEASIBLE"
        ]
    )
    assert v == float(r["cev_pct"])
print("Verified 36 policies with simulator.py and 72 prompt/response pairs.")
