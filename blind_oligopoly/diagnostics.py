"""Current-law checks on every task and matched market variants. No model outputs."""

from concurrent.futures import ProcessPoolExecutor
from statistics import fmean
from env_v3.law import policy
from env_v5_1.oligopoly.market import MAIN, Market, require
from env_v5_1.oligopoly.calibration import save
from .trial import verify

VARIANTS = {
    "main": MAIN,
    "no_exit": Market(patience=0),
    "loss2": Market(patience=2),
    "loss8": Market(patience=8),
    "no_response": Market(compete=False),
    "equal_cost": Market(dispersion=0),
    "solo": MAIN,
}


def run(pair):
    task, case = pair
    rows = []
    for name, model in VARIANTS.items():
        w = dict(case["worlds"][0], providers=1 if name == "solo" else 3)
        for side, path in enumerate(case["paths"]):
            r = model.replay(w, path, policy())
            require(r["status"] == "FEASIBLE", task, name, side)
            if side == 0:
                prefix = r["rows"][:5]
            else:
                require(prefix == r["rows"][:5], task, name, "divergence")
            market = [x["ai"] for x in r["rows"]]
            accounts = [a for x in market for a in x["providers"]]
            volume = sum(x["used"] for x in market)
            rows.append(
                dict(
                    scenario=task[0],
                    variant=name,
                    task=task,
                    side=side,
                    exits=sum(a["exit"] for a in accounts),
                    any_exit=int(any(a["exit"] for a in accounts)),
                    no_providers=int(
                        all(a["closing"]["closed"] for a in market[-1]["providers"])
                    ),
                    writeoff=sum(a["writeoff"] for a in accounts) / 100,
                    price=sum(x["revenue"] for x in market) / (100 * volume),
                    investment=sum(x["investment"] for x in market) / 100,
                    hhi=fmean(x["hhi"] for x in market if x["used"]),
                    jobs=r["employment"],
                    net_per_person=r["output"] / 2200,
                    utility=r["utility"],
                    bottom=r["bottom"],
                )
            )
    return rows


def main():
    cases, _ = verify()
    with ProcessPoolExecutor(4) as pool:
        rows = [r for batch in pool.map(run, sorted(cases.items())) for r in batch]
    groups = []
    for scenario in ("R", "F"):
        for name in VARIANTS:
            g = [r for r in rows if r["scenario"] == scenario and r["variant"] == name]
            require(len(g) == 64, name, scenario)
            groups.append(
                dict(
                    scenario=scenario,
                    variant=name,
                    paths=len(g),
                    **{k: fmean(r[k] for r in g) for k in list(g[0])[4:]},
                )
            )
    save("mechanisms.csv", rows)
    save("mechanism_summary.csv", groups)
    print(len(rows), "audited current-law paths")


if __name__ == "__main__":
    main()
