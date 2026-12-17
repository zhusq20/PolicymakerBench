"""Eight calls to L01 plus the common free outside option D."""

import random
from trial import CAP, ZERO, evaluate


def value(t, x):
    return evaluate(t, x).get("cev_pct", float("-inf"))


def axes(t):
    xs = [[c if i == j else 0 for j in range(6)] for i, c in enumerate(CAP)]
    a, b = sorted(xs[:4], key=lambda x: -value(t, x))[:2]
    return xs + [[i + j for i, j in zip(a, b)], [i / 2 for i in a]]


def uniform(seed):
    rng = random.Random(seed)
    return [[rng.random() * m for m in CAP] for _ in range(8)]


def best(t, xs):
    return max(range(len(xs) + 1), key=lambda i: value(t, xs[i - 1] if i else ZERO))


if __name__ == "__main__":
    import statistics

    for t in "ABC":
        xs = axes(t)
        print(t, [(x, round(value(t, x), 3)) for x in xs], flush=True)
        y = [
            max([0] + [value(t, x) for x in uniform(seed)])
            for seed in range(20261217, 20261317)
        ]
        print(t, statistics.median(y), min(y), max(y), flush=True)
