"""Symmetric triggered and constant transfer search at fixed procurement rates."""
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import fmean
from .probes import HERE, SEEDS, generate, replay, policy
from env_v2.score import aggregate, compare_feedback


def trial(params):
    levy, low, high, freeze = params
    law = policy(str(levy), "0.12*hire*pay",
                 f"(({high} if u > 0.25 else {low}) if pay == 0 else -0.35*pay) if lost else -0.35*pay",
                 "0.35*div")
    scores = []
    for seed in SEEDS["technology"]:
        case = generate("technology", seed)
        pair = [replay(case["worlds"][0], p, law, freeze=5 if freeze else None)
                for p in case["paths"]]
        scores.append(aggregate(pair))
    valid = [v for v in scores if v is not None]
    return dict(levy=levy, low=low, high=high, scores=scores,
                n=len(valid), mean=fmean(valid) if valid else None)


def key(r):
    return r["n"], r["mean"] or -1e6


if __name__ == "__main__":
    output = []
    with ProcessPoolExecutor(max_workers=5) as pool:
        for levy in (0, .25, .45, .50):
            auto = [(levy,x,y,False) for x,y in product(range(0,400,50),repeat=2)]
            values = [round(350*i/63) for i in range(64)]
            assert len(values)==64 and max(values)==350 and set(range(0,400,50))<=set(values)
            const = [(levy,v,v,False) for v in values]
            table = list(pool.map(trial, auto+const))
            a,c = max(table[:64],key=key),max(table[64:],key=key)
            frozen = trial((levy,a["low"],a["high"],True))
            results = [compare_feedback(dict(auto=x,constant=y,frozen=z),.5)
                       for x,y,z in zip(a["scores"],c["scores"],frozen["scores"])]
            print(levy,a["low"],a["high"],c["low"],a["n"],c["n"],frozen["n"],
                  a["mean"],c["mean"],sum(r["passed"] for r in results),
                  [(k,fmean(xs)) for k in ["constant","frozen"]
                   if (xs:=[r[k] for r in results if r[k] is not None])],flush=True)
            output.append(dict(levy=levy,auto=a,constant=c,frozen=frozen,comparisons=results,table=table))
    (HERE/"benefits.json").write_text(json.dumps(output,indent=2)+"\n")
