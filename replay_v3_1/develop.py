"""Budget-matched rule banks. Freeze choices using development scores only."""
from itertools import product
from statistics import fmean

from env_v3.law import policy
from env_v3_1.scenarios import DEV, generate, panel
from env_v3_1.score import PROFILES, evaluate
from .common import dump, save, simulate

ORIGINAL_DEV = tuple(range(3170000, 3170008))


def bank(shock):
    # Each pair starts from the same settings at default publications.
    trigger = {"ai": "ai_eff>1.4", "home": "outside>350", "orders": "order_index<.65"}[shock]
    candidates = {"static": [], "auto": []}
    for aid, support, fund, rate in product((0, 180, 360), (0, 1), (0, 1), (15, 35)):
        employer = ".15*hire*pay+.5*invoice+.8*course" if support else "0"
        pay = f"{aid}*lost if pay==0 else -.{rate}*pay"
        candidates["static"].append(policy(".5*(1-staff)", employer, pay, ".35*div", str(fund)).source)
        # With weak demand reduce promises. When home income rises change work incentives.
        alt = {"home": "0 if pay==0 else -.1*pay",
               "orders": "0 if pay==0 else -.35*pay",
               "ai": "225*lost if pay==0 else -.35*pay"}[shock]
        conditional = f"({alt}) if {trigger} else ({pay})"
        new_fund = f"{1-fund} if {trigger} else {fund}"
        candidates["auto"].append(policy(".5*(1-staff)", employer, conditional,
                                           ".35*div", new_fund).source)
    return candidates


def panels():
    cases = []
    for i, seed in enumerate(ORIGINAL_DEV):
        cases.append(generate(("technology","ordinary")[i//4], seed, pooled=(i//2)%2, ai_pooled=i%2))
    yield "original", "ai", cases, tuple(PROFILES)
    groups = {}
    for seed, axis, shock, pair in panel(DEV):
        groups.setdefault(f"{axis}-{shock}", []).extend(pair)
    for key, cases in groups.items():
        yield key, key.split("-")[1], cases, ("legacy",)


def metric(seq):
    good = [x["utility"] for x in seq if x]
    return (len(good), fmean(good) if good else -1e9)


def fit(dest):
    choices, rows = {}, []
    for group, shock, cases, profiles in panels():
        choices[group] = {}
        for kind, candidates in bank(shock).items():
            sample = {p: [] for p in profiles}
            for index, source in enumerate(candidates):
                results = [simulate(c, source)[1] for c in cases]
                for p in profiles:
                    vals = [evaluate(c["worlds"][0], r, p) for c,r in zip(cases, results, strict=True)]
                    sample[p].append(vals)
                    n, u = metric(vals)
                    rows.append(dict(group=group, kind=kind, profile=p, index=index,
                                     total=len(vals), valid=n, mean=u if n else None, law=source))
            for p, matrix in sample.items():
                parts = {"common": slice(None)}
                if group!="original":
                    parts.update(low=slice(0,None,2), high=slice(1,None,2))
                for label, sl in parts.items():
                    idx = max(range(len(matrix)), key=lambda i: metric(matrix[i][sl]))
                    choices[group].setdefault(p, {})[kind+"_"+label] = dict(
                        index=idx, law=candidates[idx], valid=metric(matrix[idx][sl])[0], n=len(matrix[idx][sl]))
    dump(dest/"choices.json", choices)
    save(dest/"development.csv", rows)
    return choices
