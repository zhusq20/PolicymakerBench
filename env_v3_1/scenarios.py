"""Paired initial conditions and future branches. No draws inside the market."""
from copy import deepcopy

from env_v3.scenarios import brief, generate

# Each contrast varies exactly one publicly visible initial parameter.
LEVELS = dict(scale=(650, 1650), energy_weeks=(52, 312))
SHOCKS = ("home", "orders")
DEV = tuple(range(3171000, 3171008))
TEST = tuple(range(3172000, 3172016))


def challenge(seed, axis, shock):
    if axis not in LEVELS or shock not in SHOCKS:
        raise ValueError("unknown stress condition")
    base = generate("technology", seed, pooled=0, ai_pooled=0)
    # Both regions see precisely the same shocks. Future paths share AI efficiency
    # so that it cannot serve as a proxy for which additional shock occurred.
    for side, path in enumerate(base["paths"]):
        for q, event in enumerate(path, 1):
            if q <= 5:
                continue
            event["eta"] = 1.38/1.05
            # A regime change at q6, a reversal at q11, then a return at q16.
            high = side ^ int(11 <= q <= 15)
            if shock == "home":
                event["outside"] = (50, 550)[high] / base["worlds"][0]["outside"]
            else:
                event["orders"] *= (.55, 1.25)[high]
    cases = []
    for value in LEVELS[axis]:
        c = deepcopy(base)
        c["worlds"][0][axis] = value
        cases.append(c)
    return cases


def panel(seeds=TEST):
    for i, seed in enumerate(seeds):
        axis = tuple(LEVELS)[i % 2]
        shock = SHOCKS[(i // 2) % 2]
        yield seed, axis, shock, challenge(seed, axis, shock)
