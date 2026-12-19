import csv
from math import expm1
from statistics import fmean

from blind_oligopoly import trial as t
from blind_oligopoly.evaluate import contrast
from blind_oligopoly.policies.replay import BASE, HERE, save


def mean(rows, key):
    vals = [float(r[key]) for r in rows if r[key] != ""]
    return fmean(vals) if vals else None


def main():
    rows = list(csv.DictReader((HERE / "replays.csv").open()))
    ref = list(csv.DictReader((t.HERE / "results/tasks.csv").open()))
    ranks = {
        (r["task"], r["model"], r["mode"]): float(r["rank"]) for r in ref if r["rank"]
    }

    def group(s, m, mode="S", v="original"):
        return {
            r["task"]: dict(
                r,
                **(
                    {k: float(r[k]) for k in ("utility", "bottom")}
                    if not r["failure"]
                    else {}
                ),
            )
            for r in rows
            if r["task"][0] == s
            and r["model"] == m
            and r["mode"] == mode
            and r["variant"] == v
        }

    stats, comparisons, ablate = [], [], []
    for s in "RF":
        for mode in ["S", "O", "H", "base"]:
            for m in t.MODELS if mode != "base" else ["current"]:
                g = group(s, m, mode)
                valid = [r for r in g.values() if not r["failure"]]
                stats.append(
                    dict(
                        s=s,
                        mode=mode,
                        m=m,
                        n=len(valid),
                        **{
                            k: mean(valid, k)
                            for k in list(rows[0])[list(rows[0]).index("auto_rate") :]
                            if k not in {"side", "reason", "q"}
                        },
                        invalid=sum(r["failure"] == "INVALID" for r in g.values()),
                        debt=sum(r["failure"] == "DEBT_LIMIT" for r in g.values()),
                        nonpositive=sum(
                            r["failure"] == "NO_CONSUMPTION" for r in g.values()
                        ),
                    )
                )
                if mode == "S":
                    for k in [*BASE, "only_dividend"]:
                        b = group(s, m, mode, k)
                        common = [q for q in b if not b[q]["failure"]]
                        diff = [g[q]["utility"] - b[q]["utility"] for q in common]
                        ablate.append(
                            dict(
                                s=s,
                                m=m,
                                variant=k,
                                original=len(valid),
                                common=len(common),
                                fail=len(b) - len(common),
                                win=sum(d > 1e-10 for d in diff),
                                loss=sum(d < -1e-10 for d in diff),
                                cev=100 * expm1(fmean(diff)) if common else None,
                            )
                        )
        sol = group(s, "Sol")
        for m in ["Terra", "Astra", "Luna", "current"]:
            peer = group(s, m, "S" if m != "current" else "base")
            common = [
                k for k in sol if not sol[k]["failure"] and not peer[k]["failure"]
            ]

            def rankdiff(subset):
                return (
                    sum(ranks[k, m, "S"] - ranks[k, "Sol", "S"] for k in subset) / 32
                    if m != "current"
                    else None
                )

            rec = dict(
                s=s,
                peer=m,
                rank_common=rankdiff(common),
                rank_solo=rankdiff(set(sol) - set(common)),
                **contrast(sol, peer),
            )
            for k in (
                "meanlog",
                "equality",
                "leisure",
                "switching",
                "worker_cons",
                "owner_cons",
                "auto_rate",
                "dividend_rate",
                "jobs",
                "rebate",
                "worker_transfer",
                "net_output",
            ):
                rec[k] = fmean(float(sol[q][k]) - float(peer[q][k]) for q in common)
            comparisons.append(rec)
    save("policies.csv", stats)
    save("comparisons.csv", comparisons)
    save("channels.csv", ablate)


if __name__ == "__main__":
    main()
