"""Describe where utility differs. No searches or policy changes."""

import csv
from math import log
from statistics import mean
from contest import OUT, MODES, save_csv, sim
from scenarios import N, OWNERSHIP


def read(name):
    with (OUT / name).open() as f:
        return list(csv.DictReader(f))


def decompose(model, cross):
    # log(mean consumption) - mean(log consumption) is the mean log deviation.
    def get(r):
        output = 100 * log(float(r["net_output"]))
        employment = -100 * sim.PENALTY * float(r["nonemployed"])
        welfare = 100 * float(r["utility"])
        dispersion = output + employment - welfare
        assert dispersion > -1e-10
        return output, employment, -dispersion, welfare

    y, e, c, u = [a - b for a, b in zip(get(model), get(cross), strict=True)]
    assert abs(y + e + c - u) < 1e-9
    return dict(output=y, employment=e, distribution=c, utility=u)


def main():
    details = {
        (r["mode"], r["task"], r["side"]): r
        for r in read("details.csv")
        if r["chosen"] == "1"
    }
    items = []
    for row in read("winners.csv"):
        mode, t = row["mode"], row["task"]
        a, b = (details[mode, t, s] for s in ("model", "cross"))
        item = dict(
            mode=mode,
            task=t,
            verdict=row["verdict"],
            gap_pp=float(row["gap_pp"]),
            **decompose(a, b),
        )
        for side, r in [("model", a), ("cross", b)]:
            for k in ("worse_share", "hire_tax"):
                item[side + "_" + k] = float(r[k])
        for k in ("bottom_gap_pp", "employment_gap_pp", "output_gap_pp"):
            item[k] = float(row[k])
        items.append(item)
    save_csv("accounting.csv", items)
    profiles = []
    for mode in MODES:
        for profile in range(1, N + 1):
            subset = [
                r for r in items if r["mode"] == mode and int(r["task"][:-1]) == profile
            ]
            assert [x["task"][-1] for x in subset] == list(OWNERSHIP)
            profiles.append(
                dict(
                    mode=mode,
                    profile=profile,
                    **{x["task"][-1] + "_gap_pp": x["gap_pp"] for x in subset},
                    mean_gap_pp=mean(x["gap_pp"] for x in subset),
                    model_wins=sum(x["verdict"] == "model" for x in subset),
                    cross_wins=sum(x["verdict"] == "cross" for x in subset),
                )
            )
    save_csv("profiles.csv", profiles)


if __name__ == "__main__":
    main()
