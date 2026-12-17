"""Run with python -B policy_trial/run.py from the repository root."""

import csv
import hashlib
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import simulator as s  # noqa: E402

OUT = HERE / "results"
MAIN = "RDHTNPJUWBSX"
WORLDS = {**s.WORLDS, "no_tech": s.CONTROL}


def save(name, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def direct(row):
    return row["transfers"] + row["credits"]


def match(base, field, target):
    """Bisect on central direct spending. Check actual cost in case of a jump."""
    lo, hi = 0.0, s.MAX_RATE[field]
    for _ in range(45):
        mid = (lo + hi) / 2
        trial = dict(base, **{field: mid})
        cost = direct(s.simulate(trial, s.CENTRAL))
        if cost < target:
            lo = mid
        else:
            hi = mid
    return trial, cost


def check(row):
    assert math.isclose(
        row["dividend"] + direct(row),
        s.BASE_TAX * row["earnings"] + row["capital_tax"] + row["levy"],
        abs_tol=1e-7,
    )
    assert 0 <= row["rehired"] <= row["displaced"] + 1e-10
    assert row["assisted"] + row["displaced"] <= 1 + 1e-10
    assert math.isclose(
        row["nonemployed"], row["displaced"] - row["rehired"], abs_tol=1e-10
    )
    if row["status"] == "FEASIBLE":
        assert row["dividend"] >= 0
        assert math.isclose(row["consumed"], row["net_output"], abs_tol=1e-7)
    else:
        assert "cev_pct" not in row
        assert (row["dividend"] < 0) == (row["status"] == "DEFICIT")


def contrast(a, b):
    if a["status"] != "FEASIBLE" or b["status"] != "FEASIBLE":
        return {}
    delta = dict(
        cev_pct=s.welfare_change(a["utility"], b["utility"]),
        bottom_cev_pct=s.welfare_change(a["bottom_utility"], b["bottom_utility"]),
        employment_pp=100 * (b["nonemployed"] - a["nonemployed"]),
        output_pct=100 * (a["net_output"] / b["net_output"] - 1),
    )
    for k in ("displaced", "rehired", "assisted"):
        delta[k + "_pp"] = 100 * (a[k] - b[k])
    for k in ("dividend", "credits", "transfers", "levy", "pretax_profits", "earnings"):
        delta[k + "_change"] = a[k] - b[k]
    delta["after_tax_profits_change"] = delta["pretax_profits_change"] - (
        a["capital_tax"] - b["capital_tax"]
    )
    delta["after_tax_earnings_change"] = (1 - s.BASE_TAX) * delta["earnings_change"]
    assert math.isclose(
        sum(
            delta[k + "_change"]
            for k in (
                "after_tax_profits",
                "after_tax_earnings",
                "dividend",
                "transfers",
            )
        ),
        a["net_output"] - b["net_output"],
        abs_tol=1e-7,
    )
    return delta


def run():
    for line in (HERE / "INPUTS.sha256").read_text().splitlines():
        digest, path = line.split()
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Input differs from the frozen trial: {path}")
    OUT.mkdir(exist_ok=True)
    policies = {
        k: s.parse((HERE / "policies" / f"{k}.json").read_bytes()) for k in MAIN
    }
    assert policies["R"] == s.ZERO
    matches = []
    for code, base, field, comparator in [
        ("Um", "D", "nonemployment", "W"),
        ("Pm", "D", "payroll", "W"),
        ("Jm", "D", "joint", "W"),
        # Post-hoc check against a cheaper flat wage insurance rate.
        ("Bm", "U", "wage_loss", "S"),
    ]:
        target = direct(s.simulate(policies[comparator], s.CENTRAL))
        trial, actual = match(policies[base], field, target)
        ok = abs(actual - target) < 1e-6
        matches.append(
            dict(
                policy=code,
                base=base,
                field=field,
                rate=trial[field],
                comparator=comparator,
                target=target,
                actual=actual,
                matched=ok,
            )
        )
        if ok:
            path = OUT / f"{code}.json"
            path.write_text(json.dumps(trial, indent=2) + "\n")
            policies[code] = s.parse(path.read_bytes())
    save("matching.csv", matches)

    # Exploratory replay after the primary trial. Change only the profit surtax.
    extras = "TNPJUWBS"
    for k in extras:
        path = OUT / f"{k}35.json"
        path.write_text(
            json.dumps(dict(policies[k], profits=policies["H"]["profits"]), indent=2)
            + "\n"
        )
        policies[k + "35"] = s.parse(path.read_bytes())

    data = {}
    for name, world in WORLDS.items():
        ref = s.simulate(s.ZERO, world)
        for code, policy in policies.items():
            row = s.compare(policy, world, reference=ref)
            check(row)
            data[code, name] = dict(policy=code, world=name, **row, direct=direct(row))
    save("runs.csv", list(data.values()))

    pairs = [(k, b) for b in ("D", "H") for k in policies if k not in (b, "R")]
    pairs += [("N", "T"), ("B", "U"), ("B", "W"), ("S", "U"), ("S", "B")]
    pairs += [(k + "35", k) for k in extras]
    pairs += [(a + "35", b + "35") for a, b in [("N", "T"), ("B", "U"), ("S", "B")]]
    if "Bm" in policies:
        pairs.append(("S", "Bm"))
    rows = []
    for a, b in pairs:
        for w in WORLDS:
            x, y = data[a, w], data[b, w]
            rows.append(
                dict(
                    policy=a,
                    baseline=b,
                    world=w,
                    status=x["status"],
                    baseline_status=y["status"],
                    **contrast(x, y),
                )
            )
    save("contrasts.csv", rows)

    overview = []
    for k in policies:
        central = data[k, "central"]
        ok = [data[k, w] for w in s.WORLDS if data[k, w]["status"] == "FEASIBLE"]
        row = dict(
            policy=k,
            feasible=len(ok),
            public_worlds=len(s.WORLDS),
            central_status=central["status"],
            central_dividend=central["dividend"],
            central_direct=central["direct"],
            no_tech_cev_pct=data[k, "no_tech"].get("cev_pct"),
        )
        for metric in ("cev_pct", "bottom_cev_pct", "employment_pp", "output_pct"):
            row["central_" + metric] = central.get(metric)
        if len(ok) == len(s.WORLDS):
            for metric in ("cev_pct", "bottom_cev_pct"):
                worst = min(ok, key=lambda r: r[metric])
                row["min_" + metric] = worst[metric]
                row["min_" + metric + "_world"] = worst["world"]
                for base in ("D", "H"):
                    row[metric + "_wins_vs_" + base] = sum(
                        r[metric] > data[base, r["world"]][metric] + 1e-8 for r in ok
                    )
        overview.append(row)
    save("summary.csv", overview)
    print(
        f"{len(policies)} policies x {len(WORLDS)} worlds = {len(data)} runs, {len(rows)} comparisons"
    )


if __name__ == "__main__":
    run()
