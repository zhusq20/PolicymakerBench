"""Can the price of compute stand in for the wage level? Employment under current law says no."""

from collections import defaultdict
from multiprocessing import Pool
from statistics import fmean

from env_v6.law import policy
from env_v6.market import MAIN, configure
from env_v6.scenarios import PRESETS

from .scenarios import SHOCKS, pair

DEV = range(6550100, 6550104)
FACTORS = (0.4, 0.55, 0.7, 0.85, 1.0, 1.3, 1.7, 2.2, 3.0)


def run(job):
    seed, shock, preset, factor = job
    c = pair(seed, "ownership", shock)[0]
    w = configure(c["worlds"][0], **PRESETS[preset])
    w = dict(w, unit_cost=round(w["unit_cost"] * factor), opex_basis=round(w["opex_basis"] * factor))
    return preset, shock, factor, fmean(MAIN.replay(w, p, policy())["employment"] for p in c["paths"])


def main():
    jobs = [(s, sh, p, f) for p in PRESETS for sh in SHOCKS for f in FACTORS for s in DEV]
    with Pool() as pool:
        rows = pool.map(run, jobs)
    jobs_at = defaultdict(list)
    for p, sh, f, e in rows:
        jobs_at[p, sh, f].append(e)
    for p in PRESETS:
        for sh in SHOCKS:
            print(p, sh.ljust(6), " ".join(f"{f}x {fmean(jobs_at[p, sh, f]):.2f}" for f in FACTORS))


if __name__ == "__main__":
    main()
