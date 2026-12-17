"""Post hoc checks, never shown to the contestants."""

from analyze import OUT, save, read
from trial import MODELS, WORLDS, CAP, ZERO, evaluate
from search import best
import random
from itertools import product
from statistics import median


def coarse():
    rows = []
    for i in range(20261217, 20261317):
        rng = random.Random(i)
        xs = [[rng.choice((0, 0.5, 1)) * c for c in CAP] for _ in range(8)]
        for t in WORLDS:
            pick = best(t, xs)
            for j, x in enumerate([ZERO] + xs):
                rows.append(
                    dict(
                        seed=i,
                        task=t,
                        slot=j,
                        selected=j == pick,
                        vector=x,
                        **evaluate(t, x),
                    )
                )
    save("coarse.csv", rows)
    for t in WORLDS:
        v = [r["cev_pct"] for r in rows if r["task"] == t and r["selected"]]
        print("Coarse", t, median(v), min(v), max(v))


def replay_pools():
    rows = []
    for m in MODELS:
        for i in range(1, 4):
            for src in WORLDS:
                xs = read(m, src, i)
                for t in WORLDS:
                    for n in (4, 8):
                        k = best(t, xs[:n])
                        x = ([ZERO] + xs)[k]
                        rows.append(
                            dict(
                                method=m,
                                rep=i,
                                source=src,
                                target=t,
                                n=n,
                                slot=k,
                                cev=evaluate(t, x)["cev_pct"],
                            )
                        )
    save("pools.csv", rows)
    for m in MODELS:
        for n in (4, 8):
            a = [r for r in rows if r["method"] == m and r["n"] == n]
            print(m, n)
            for t in WORLDS:
                print(
                    "test",
                    t,
                    "sources A/B/C",
                    *[
                        round(
                            median(
                                r["cev"]
                                for r in a
                                if r["target"] == t and r["source"] == s
                            ),
                            3,
                        )
                        for s in WORLDS
                    ],
                )


def targeted_grid():
    rows = []
    for t in WORLDS:
        for a, b, c in product((0, 0.5), (0, 0.4), (0, 0.65)):
            x = [a, a, 0, b, c, 0]
            rows.append(dict(task=t, vector=x, **evaluate(t, x)))
    save("targeted_grid.csv", rows)


if __name__ == "__main__":
    targeted_grid()
    OUT.mkdir(exist_ok=True)
    coarse()
    if len(list((OUT.parent / "answers").glob("*/*/answer2.json"))) == 36:
        replay_pools()
