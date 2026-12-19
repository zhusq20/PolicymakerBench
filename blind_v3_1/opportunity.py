"""Descriptive existence checks in the original finite rule bank. No model selection."""
from itertools import permutations

from env_v3.law import DEFAULTS
from env_v3_1.score import feedback
from replay_v3_1.challenge import at_publication
from replay_v3_1.common import simulate
from replay_v3_1.develop import bank

from .replay import Script, state_test, swap_test
from .trial import SEEDS, TASKS, PROFILE


def policy_sequence(c, source):
    opening = at_publication(source, DEFAULTS)
    def revise(obs):
        return at_publication(source, obs["history"][-1]["published"])
    held = simulate(c, opening)
    live = simulate(c, opening, revise=revise)
    reviews = tuple({x["q"]: x["source"] for x in p["decisions"] if x["q"] > 1} for p in live[1])
    return state_test(c, Script(opening, reviews), live, held)


def opportunity(cases, base, common):
    for seed in SEEDS:
        lo, hi = [t for t in TASKS if TASKS[t]["seed"] == seed]
        shock = TASKS[lo]["shock"]
        meta = dict(seed=seed, shock=shock, axis=TASKS[lo]["axis"])
        sources = {k+str(i): src for k, candidates in bank(shock).items() for i,src in enumerate(candidates)}
        values = {}
        for t in (lo, hi):
            c = cases[t]
            for idx, src in sources.items():
                value = simulate(c, src)[0]
                values[t, idx] = value
                if idx.startswith("auto"):
                    f = feedback(value, simulate(c, src, freeze=5)[0], base[t]["static_local"], PROFILE)
                    d = policy_sequence(c, src)
                    yield dict(**meta, task=t, test="automatic", law=idx, **f)
                    yield dict(**meta, task=t, test="state", law=idx, **d)
        refs = {k: (base[lo][k], base[hi][k]) for k in common}
        valid = [idx for idx in sources if values[lo, idx] and values[hi, idx]]
        matches = []
        for i, j in permutations(valid, 2):
            d = swap_test(values[lo, i], values[lo, j], values[hi, i], values[hi, j], refs)
            matches.append(dict(law=i+"|"+j, **d))
        best = max(matches, key=lambda r: (r["passed"], r["shared_cev"]), default={})
        yield dict(**meta, task=lo+"|"+hi, test="local", candidates=len(matches),
                   passes=sum(r["passed"] for r in matches), **best)
