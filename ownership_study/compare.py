"""Post-hoc ownership × technology contrasts. Run python -B -m ownership_study.compare."""
import csv
import json
import math
from pathlib import Path
from statistics import fmean

from blind_v2_2 import trial
from env_v2_2.analysis.study import incidence
from env_v2_2.engine import submission
from env_v2_2.experiment import read_lock
from env_v2_2.scenarios import configure

HERE = Path(__file__).parent
REGIMES = ("equity0", "equity0.5", "equity1")
FIELDS = ("employment", "machines", "output", "low_net_wage", "low_dividend",
          "low_resources", "low_consumption", "bottom", "utility", "capital_utility")


def blind():
    trial.verify()
    assert trial.answers() == trial.read("answers.json")
    laws = {(b, m): law for b, m, _, law, _ in trial.records()}
    policies = read_lock()["policies"]
    with (trial.HERE / "results/levels.csv").open() as stream:
        original = {(r["case"], r["name"], r["future"]): r for r in csv.DictReader(stream)}
    for b, case in trial.read("inputs.json").items():
        if case["kind"] != "technology":
            continue
        world = case["worlds"][0]
        sources = {m: laws[b, m] for m in trial.MODELS}
        sources.update(policies["controls"] | policies["technology"])
        for name, src in sources.items():
            pairs = {}
            for regime in ("reference", *REGIMES):
                w = world if regime == "reference" else configure(world, pooled=float(regime[6:]))
                paths = submission(src, w, case["paths"])
                pair = pairs[regime] = [incidence(w, p) for p in paths]
                if regime == "reference":
                    for future, p in zip(("slow", "fast"), pair, strict=True):
                        ref = original[b, name, future]
                        assert int(ref["feasible"]) == (p["status"] == "FEASIBLE")
                        if p["status"] == "FEASIBLE":
                            for k in FIELDS:
                                assert abs(p[k] - float(ref[k])) < 1e-8, (b, name, k)
            yield "blind", b, name, pairs


def acceptance():
    path = HERE.parent / "env_v2_2/analysis/samples.json"
    for b, case in json.loads(path.read_text())["technology"].items():
        for name in ("auto", "constant", "frozen"):
            yield "acceptance", b, name, {
                r: case["c3/" + r][name] for r in ("reference", *REGIMES)
            }


def main():
    rows, grouped = [], {}
    for study, case, name, pairs in (*acceptance(), *blind()):
        valid = all(p["status"] == "FEASIBLE" for pair in pairs.values() for p in pair)
        group = grouped.setdefault((study, name), [])
        contrasts = {}
        for regime, (slow, fast) in pairs.items():
            row = dict(study=study, case=case, law=name, regime=regime,
                       slow=slow["status"], fast=fast["status"], common=int(valid))
            if valid:
                row.update({k: fast[k] - slow[k] for k in FIELDS})
                contrasts[regime] = row
            rows.append(row)
        if valid:
            group.append(contrasts)
    with (HERE / "contrasts.csv").open("w", newline="") as stream:
        columns = ("study", "case", "law", "regime", "slow", "fast", "common", *FIELDS)
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for (study, name), group in grouped.items():
        print(study, name, len(group), "common cases")
        if not group:
            continue
        for r in ("reference", *REGIMES):
            sample = [g[r] for g in group]
            def avg(k):
                delta = fmean(x[k] for x in sample)
                return 100 * math.expm1(delta) if k in ("bottom", "utility", "capital_utility") else delta
            print(r, *(f"{k}={avg(k):.3f}" for k in FIELDS),
                  "low loss", sum(x["bottom"] < 0 for x in sample))
        print("negative to positive", sum(g["equity0"]["bottom"] < 0 < g["equity1"]["bottom"] for g in group),
              "positive to negative", sum(g["equity1"]["bottom"] < 0 < g["equity0"]["bottom"] for g in group))


if __name__ == "__main__":
    main()
