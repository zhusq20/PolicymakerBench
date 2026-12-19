"""Cross-check exported paired observations against the preserved v5 CSV files."""

import csv
from math import isclose
from pathlib import Path

from .audit import require
from .experiment import OUT

BASE = Path(__file__).resolve().parents[1] / "env_v5" / "results"


def read(folder, name):
    with (folder / name).open() as f:
        return list(csv.DictReader(f))


def main():
    old = {
        (x["regime"], x["arm"], x["seed"], x["side"]): x
        for x in read(BASE, "paths.csv")
    }
    rows = read(OUT, "paths.csv") + read(OUT, "robustness.csv")
    seen = set()
    matches = 0
    for r in rows:
        key = r["group"], r["arm"], r["seed"], r["side"]
        require(key not in seen, key, "duplicate observation")
        seen.add(key)
        group, arm, seed, side = key
        if group.startswith(("near_", "frontier_")):
            group, variant = group.split("_")
            arm = (
                {"partial": "partial_three"}.get(variant, variant)
                if arm == "v5"
                else None
            )
        else:
            arm = {"v4": "v4", "v5": "three", "no_follow": "independent"}.get(arm)
        if arm and group in ("near", "frontier", "slack", "tight"):
            expected = old[group, arm, seed, side]
            for k, v in expected.items():
                if k not in ("arm", "regime"):
                    require(v == r[k], key, k, v, r[k])
            matches += 1
    require(
        len(seen) == 4032 and matches == 1024,
        "panel or baseline count",
        len(seen),
        matches,
    )
    for x in read(OUT, "bridges.csv"):
        for keys in (
            ("price", "volume", "opex", "dividends", "cash", "public"),
            ("depreciation", "stock"),
        ):
            require(
                isclose(
                    sum(float(x[k]) for k in keys), float(x["investment"]), abs_tol=1e-6
                ),
                x,
            )
    validate = read(OUT, "validation.csv")
    ref = {(x["arm"], x["seed"], x["side"]): x for x in read(BASE, "validation.csv")}
    require(len(validate) == 384, "long-run panel")
    for x in validate:
        if x["arm"] in ("v4", "v5"):
            expected = ref["v4" if x["arm"] == "v4" else "three", x["seed"], x["side"]]
            require(
                all(v == x[k] for k, v in expected.items() if k != "arm"),
                x,
                "validation",
            )
    print(
        len(seen),
        "paired panel rows,",
        matches,
        "exact baseline matches, 128 long-run baseline rows matched",
    )


if __name__ == "__main__":
    main()
