"""One-factor checks on development economies. No policy or simulation code is modified."""
from statistics import fmean
import json
from .probes import GRID, HERE, SEEDS, rule, generate, replay
from env_v2.score import cev

def vacancy():
    result = []
    for extra in (0, .10):
        for s in (0, 1):
            for h in (0, .12):
                paths = []
                for seed in SEEDS["vacancies"]:
                    c = generate("vacancies", seed)
                    w = c["worlds"][s]
                    for f in w["firms"]:
                        f["cost"] += extra
                    for path in c["paths"]:
                        paths.append(replay(w, path, rule((.45, h, .35, 0))))
                assert all(p["status"] == "FEASIBLE" for p in paths)
                rows = [r for p in paths for r in p["rows"]]
                result.append(dict(extra_cost=extra, side=s, hire=h,
                                   employment=fmean(r["employment"] for r in rows),
                                   unfilled=fmean(r["openings"]-len(r["filled"]) for r in rows),
                                   credits=sum(r["credits"] for r in rows),
                                   utility=fmean(p["utility"] for p in paths)))
    return result


def technology():
    # Only change the fast branch rental price. Compute best constant among 11 levy rates.
    result = []
    for price in (1.30, .76, .60, .45):
        for i in range(11):
            levy = i/20
            paths = []
            for seed in SEEDS["technology"]:
                case = generate("technology", seed)
                shocks = case["paths"][1]
                for shock in shocks[5:]:
                    shock["price"] = price
                paths.append(replay(case["worlds"][0], shocks, rule((levy, .12, .35, 0))))
            assert all(p["status"]=="FEASIBLE" for p in paths)
            result.append(dict(price=price, levy=levy, machines=sum(r["machines"] for p in paths
                               for r in p["rows"][5:]), utility=fmean(p["utility"] for p in paths),
                               employment=fmean(p["employment"] for p in paths)))
    return result

if __name__ == "__main__":
    v = vacancy()
    t = technology()
    for a,b in zip(v[::2],v[1::2]):
        print(a,b,cev(b["utility"]-a["utility"]))
    for price in (1.30, .76, .60, .45):
        subset = [a for a in t if a["price"] == price]
        best = max(subset, key=lambda a: a["utility"])
        print(price, best, [round(cev(a["utility"]-best["utility"]),3) for a in subset])
    (HERE/"stress.json").write_text(json.dumps(dict(vacancy=v,technology=t),indent=2)+"\n")
