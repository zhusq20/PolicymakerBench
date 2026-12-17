"""Independent original CLI replay of all retained and cross-start solutions."""

from concurrent.futures import ThreadPoolExecutor
import csv
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from rules import OUT, ROOT, HERE, FAMILIES, MODELS, WORLDS, REF, expression, sim
from collect_rules import prompt
from run import candidate


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def check(job):
    path, r, transfers = job
    raw = subprocess.check_output(
        [sys.executable, "-B", str(ROOT / "simulator.py"), str(path)]
    )
    worlds = json.loads(raw)["worlds"]
    t = r["task"]
    x = worlds[WORLDS[t]]
    assert x["status"] == r["status"] == "FEASIBLE" and x["dividend"] >= 0
    for k in (
        "utility",
        "bottom_utility",
        "net_output",
        "nonemployed",
        "dividend",
        "credits",
        "transfers",
    ):
        assert x[k] == float(r[k]), (path, k)
    for k, field in [("utility", "cev_pct"), ("bottom_utility", "bottom_cev_pct")]:
        assert math.isclose(
            sim.welfare_change(x[k], REF[t][k]), float(r[field]), abs_tol=1e-10
        )
    for row in transfers:
        y = worlds[row["world"]]
        assert y["status"] == row["status"]
        if row["status"] == "FEASIBLE":
            assert y["utility"] == float(row["utility"])
    return len(transfers)


def main():
    assert prompt() == json.loads((HERE / "prompt.json").read_text())
    for name in MODELS:
        x = json.loads((HERE / "answers" / f"{name}.json").read_text())
        assert x["turns"] == x["final_messages"] == 1
    for bad in ["a.__class__", "a[0]", "abc", "open(1)", "1/2", "2**20", "True"]:
        try:
            expression(bad, "abcdu")
        except ValueError:
            continue
        raise AssertionError(bad)
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for vary, out in [
            (False, OUT),
            (True, OUT / "vary_tax"),
            (False, OUT / "discrete"),
        ]:
            transfers = rows(out / "transfer.csv")
            for group in (
                ["summary"] if out.name == "discrete" else ["summary", "refined"]
            ):
                records = rows(out / (group + ".csv"))
                assert len(records) == len(FAMILIES) * len(WORLDS)
                for r in records:
                    f, t = r["family"], r["task"]
                    name = f"{t}-{f}.json"
                    other = []
                    if group == "summary":
                        path = out / "policies" / name
                        if t == "A":
                            other = [x for x in transfers if x["family"] == f]
                            assert len(other) == len(sim.WORLDS)
                    else:
                        path = Path(tmp) / (str(vary) + name)
                        path.write_text(r["policy"])
                        assert sim.parse(path.read_bytes()) == candidate(
                            f, json.loads(r["params"]), vary
                        )
                    jobs.append((path, r, other))
        with ThreadPoolExecutor(8) as pool:
            count = sum(pool.map(check, jobs))
        print(
            f"{len(jobs)} policies verified via CLI, {count} transfer results checked."
        )


if __name__ == "__main__":
    main()
