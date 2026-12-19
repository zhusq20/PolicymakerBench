"""Equal-size search conditional on a fixed levy. Dev only, not a new acceptance set."""
import json
from statistics import fmean
from concurrent.futures import ProcessPoolExecutor
from .probes import HERE, SEEDS, generate, replay, policy
from env_v2.score import aggregate, cev, compare_feedback


def trial(params):
    levy, mode, benefit = params
    amount = f"({benefit} if u <= 0.25 else 0)" if mode == "auto" else str(benefit)
    law = policy(str(levy), "0.12*hire*pay",
                 f"({amount} if pay == 0 else -0.35*pay) if lost else -0.35*pay", "0.35*div")
    scores = []
    for seed in SEEDS["technology"]:
        case = generate("technology", seed)
        pair = [replay(case["worlds"][0], path, law, freeze=5 if mode=="frozen" else None)
                for path in case["paths"]]
        scores.append(aggregate(pair))
    valid = [x for x in scores if x is not None]
    return dict(levy=levy, mode=mode, benefit=benefit, scores=scores, n=len(valid),
                mean=fmean(valid) if valid else None)


def key(r):
    return r["n"], r["mean"] or -1e6


if __name__ == "__main__":
    output = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for levy in (0, .25, .45, .50):
            table = list(pool.map(trial, [(levy, mode, amount) for mode in ("auto","constant")
                                         for amount in range(0,400,50)]))
            a, c = [max((r for r in table if r["mode"] == m), key=key) for m in ("auto","constant")]
            f = trial((levy,"frozen",a["benefit"]))
            results = [compare_feedback(dict(auto=x, constant=y, frozen=z), .5)
                       for x,y,z in zip(a["scores"],c["scores"],f["scores"])]
            print(levy,a["benefit"],c["benefit"],a["n"],c["n"],f["n"],a["mean"],c["mean"],
                  sum(r["passed"] for r in results),
                  [(k,fmean(xs)) for k in ["constant","frozen"]
                   if (xs:=[r[k] for r in results if r[k] is not None])])
            output.append(dict(levy=levy, auto=a, constant=c, frozen=f, comparisons=results, table=table))
    (HERE/"feedback.json").write_text(json.dumps(output, indent=2)+"\n")
