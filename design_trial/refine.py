"""Post-hoc cross-start check. Share firm instruments across all designs."""

from multiprocessing import Pool
import json
import sys

from analyze import save, value, read
from rules import OUT, FAMILIES, WORLDS, score
from run import SEEDS, candidate, clip

BUDGET = 1200


def refine(job):
    (vary, t, f, own, common) = job
    calls = 0
    best = -1e6
    winner = None

    def test(x):
        nonlocal best, winner, calls
        calls += 1
        p = candidate(f, x, vary)
        v = score(t, p).get("cev_pct", -1e6)
        if v > best:
            best, winner = v, x

    # Include all original solutions. Transfer the four firm-side parameters.
    for r in own:
        for z in common:
            test(z + r["params"][4:])
    start = best
    step = 0.1
    while calls < BUDGET:
        prev = best
        for j in range(len(winner)):
            x = winner.copy()
            for sign in [-1, 1]:
                trial = x.copy()
                trial[j] = clip(x[j] + sign * step)
                test(trial)
                if calls >= BUDGET:
                    break
            if calls >= BUDGET:
                break
        if best <= prev + 1e-11:
            step /= 2
        if step < 1e-8:
            step = 0.05
    p = candidate(f, winner, vary)
    original = max(map(value, own))
    assert best >= start >= original and calls == BUDGET
    return dict(
        task=t,
        family=f,
        original=original,
        after_swap=start,
        **score(t, p),
        params=json.dumps(winner),
        policy=json.dumps(p),
    )


if __name__ == "__main__":
    with Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 8) as pool:
        for vary in [False, True]:
            jobs = []
            for t in WORLDS:
                runs = {f: [read(t, f, s, vary) for s in SEEDS] for f in FAMILIES}
                common = [x["params"][:4] for xs in runs.values() for x in xs]
                jobs.extend((vary, t, f, runs[f], common) for f in FAMILIES)
            save(
                "refined.csv",
                pool.map(refine, jobs, chunksize=1),
                OUT / "vary_tax" if vary else OUT,
            )
