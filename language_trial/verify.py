"""Check standings independently from CSV and assert one record per brief."""

from math import isclose
from collections import Counter
from statistics import mean
from itertools import product
from score import BRANCHES, HERE, IDENTITY, ranking
from ranking import read, EPS
from evaluate import MODELS, draw, json


def check(folder):
    ranking.OUT = folder
    worlds = draw()
    rows = read("scores.csv")
    assert len(rows) == 4 * len(worlds) == 72
    assert set((r["task"], r["model"]) for r in rows) == set(product(worlds, MODELS))
    values = {}
    for r in rows:
        t, m = r["task"], r["model"]
        metadata = json.loads((HERE / "policies" / f"{t}-{m}.json").read_text())
        assert metadata["model"] == MODELS[m]
        assert (HERE / "prompts" / f"{t}.json").exists()
        u = float(r["utility"]) if r["status"] == "FEASIBLE" else -1e9
        values[t, m] = u
        if u > -1e9:
            assert float(r["dividend"]) >= 0
            assert isclose(float(r["consumed"]), float(r["net_output"]), abs_tol=1e-7)
            assert float(r["hire_tax"]) == float(r["worse_mass"]) == 0
            assert (
                abs(float(r["employment_pct"]) - 100 * (1 - float(r["nonemployed"])))
                < 1e-9
            )
            assert float(r["replay_max_error"]) < 1e-7
        assert r["key"] == IDENTITY[t, m]
        path = folder / "policies" / f"{t}-{m}.py.txt"
        assert path.exists() == (r["status"] != "INVALID")
        if r["status"] == "DEFICIT":
            assert float(r["dividend"]) < 0
    ranks = read("ranked.csv")
    assert len(ranks) == len(worlds)
    for r in ranks:
        t = r["task"]
        ordered = sorted((values[t, m] for m in MODELS), reverse=True)
        for m in MODELS:
            expected = mean(
                i for i, v in enumerate(ordered, 1) if abs(v - values[t, m]) <= EPS
            )
            assert float(r[f"{m}_rank"]) == expected
        assert set(filter(None, r["first"].split("+"))) == {
            m
            for m in MODELS
            if values[t, m] > -1e9 and ordered[0] - values[t, m] <= EPS
        }
    for row in read("pairwise.csv"):
        diffs = [values[t, row["left"]] - values[t, row["right"]] for t in worlds]
        assert int(row["left_wins"]) == sum(x > EPS for x in diffs)
        assert int(row["right_wins"]) == sum(x < -EPS for x in diffs)
        assert int(row["tie"]) == sum(abs(x) <= EPS for x in diffs)
    common = {t for t in worlds if min(values[t, m] for m in MODELS) > -1e9}
    for row in read("summary.csv"):
        m = row["model"]
        scopes = [r for r in ranks if row["group"] in ("all", r["pooled"])]
        assert int(row["common"]) == sum(r["task"] in common for r in scopes)
        assert isclose(
            float(row["mean_rank"]), mean(float(r[m + "_rank"]) for r in scopes)
        )
        assert int(row["sole_first"]) == sum(r["first"] == m for r in scopes)
    print(
        "72 decisions checked",
        dict(Counter(r["status"] for r in rows)),
        len(common),
        "jointly feasible",
    )


if __name__ == "__main__":
    for folder in BRANCHES.values():
        check(folder)
    for r in read("winners.csv"):
        assert r["format_only"] == r["reviewed"]
