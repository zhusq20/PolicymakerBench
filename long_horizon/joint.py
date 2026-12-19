"""What can one law written on day one earn, with no knowledge of the path it will meet?

The laws in adapt.py are searched path by path with the whole path in hand. Here one law
is searched on half of the seeds and scored on the other half, so its coefficients cannot
be fitted to the path it governs. The gap to adapt.py's per-path references is what a
government can only earn by learning about its own economy while in office.
"""

import csv
import os
import random
from multiprocessing import Pool
from statistics import fmean

from .adapt import OUT, START, TYPES, climb, constant_law, contingent_law, pct, save, total
from .agents import fixed, law
from .curve import cumulative
from .office import PRESETS, govern, scenario
from .run import SEEDS

EVALS = dict(constant=int(os.environ.get("E_CONST", 300)), contingent=int(os.environ.get("E_CONT", 600)))
ANY = {"outside": 80}  # thresholds at 65 and 315 separate the home regimes in every world


def work(job):
    preset, fold = job
    train = [scenario(s, preset) for i, s in enumerate(SEEDS) if i % 2 != fold]
    rand = random.Random(fold + ord(preset))

    def mean_total(source):
        return fmean(total(govern(w, p, fixed(source), audit=False)) for w, p, _ in train)

    (x, stop), _ = climb(lambda x, s: mean_total(constant_law(x["all"], s)), ({"all": dict(START)}, 0.5), ["all"], EVALS["constant"], rand)
    start = ({t: dict(x["all"]) for t in TYPES}, stop)
    (y, stop_y), _ = climb(lambda y, s: mean_total(contingent_law(y, s, ANY)), start, TYPES, EVALS["contingent"], rand)
    laws = dict(joint_constant=constant_law(x["all"], stop), joint_contingent=contingent_law(y, stop_y, ANY))
    rows = []
    for i, seed in enumerate(SEEDS):
        world, path, _ = scenario(seed, preset)
        base = [r["utility"] for r in govern(world, path, fixed(law()))]
        for name, source in laws.items():
            record = govern(world, path, fixed(source))
            rows.append(dict(scenario=preset, fold=fold, seed=seed, held_out=int(i % 2 == fold), law=name,
                             gain=cumulative([r["utility"] for r in record], base)[-1], in_office=record[-1]["in_office"], source=source))
    return rows


def main():
    with Pool(4) as pool:
        rows = [r for rs in pool.map(work, [(p, f) for p in PRESETS for f in (0, 1)]) for r in rs]
    save("joint.csv", rows)
    for s in PRESETS:
        for name in ("joint_constant", "joint_contingent"):
            for held, label in ((0, "fitted seeds"), (1, "held-out seeds")):
                rs = [r for r in rows if r["scenario"] == s and r["law"] == name and r["held_out"] == held]
                g = fmean(r["gain"] for r in rs)
                print("%s %-17s %-14s %+6.1f weeks (%+5.1f%%)  out of office %d/%d" % (s, name, label, g, pct(g), sum(1 - r["in_office"] for r in rs), len(rs)))


if __name__ == "__main__":
    main()
