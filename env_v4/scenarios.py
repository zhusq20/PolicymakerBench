"""Paired public institutions and private quarterly shocks. See sources.bib."""

from copy import deepcopy
from math import exp, isfinite

from env_v2_2.scenarios import brief as labor_brief
from env_v3 import scenarios as old

# Annual rates unless labelled otherwise. $2600 is a normalization, not a GPU price.
# Epoch's 1 GW US datacenter, in millions of dollars, and the GATE retirement rate.
CAPEX, ENERGY, OTHER, UTILIZATION = 37883, 594, 907 - 594, 0.71
SERVER_SHARE = 21188 / CAPEX
DEFAULT = {
    "unit_cost": 2600,
    "opex_basis": 2600,
    "initial_weeks": 39,
    "energy_weeks": 78,
    "ai_pooled": 0.0,
    "coverage": 0.60,
    "payout_rate": 0.65,
    "hurdle": 0.02,
    "wear": 1 - exp(-0.30 / 4),
    "reinvest": True,
    "expand": True,
    "build": 8,
    "spare": 13,
    "utilization": UTILIZATION,
    "markup": 0.10,
    "energy_price": 1.0,
    "demand_ratio": 1.25,
    "productivity": 1.0,
    "grid_factor": 950 / 485,
    "energy_gain": 0.0,
    "chip_growth": 0.20,
    "software_growth": 0.10,
    "horizon": 20,
    "frontier": False,
}


def configure(world, **changes):
    unknown = changes.keys() - (
        DEFAULT.keys()
        | {
            "pooled",
            "finance",
            "profit_share",
            "wage_share",
            "training",
            "raises",
            "fallback",
            "matching",
            "scale",
            "slots",
        }
    )
    if unknown:
        raise ValueError(unknown)
    w = DEFAULT | world | changes
    for k in (
        "build",
        "opex_basis",
        "initial_weeks",
        "energy_weeks",
        "spare",
        "unit_cost",
        "slots",
        "scale",
    ):
        if type(w[k]) is not int or w[k] < 0:
            raise ValueError(k)
    if not min(w["build"], w["unit_cost"], w["scale"]) or w["horizon"] not in (20, 40):
        raise ValueError("invalid scale, lag or horizon")
    for k in (
        "reinvest",
        "expand",
        "frontier",
        "raises",
        "training",
        "fallback",
        "matching",
    ):
        if type(w[k]) is not bool:
            raise ValueError(k)
    for k in (
        "coverage",
        "ai_pooled",
        "pooled",
        "finance",
        "profit_share",
        "wage_share",
        "payout_rate",
        "hurdle",
        "wear",
        "utilization",
        "markup",
        "chip_growth",
        "software_growth",
        "grid_factor",
        "energy_price",
        "energy_gain",
        "demand_ratio",
        "productivity",
    ):
        x = w[k]
        if type(x) not in (int, float) or not isfinite(x) or x < 0:
            raise ValueError(k)
        if (
            k
            in (
                "coverage",
                "ai_pooled",
                "pooled",
                "finance",
                "profit_share",
                "wage_share",
                "payout_rate",
                "wear",
                "utilization",
            )
            and x > 1
        ):
            raise ValueError(k)
    if (
        min(
            w["utilization"],
            w["grid_factor"],
            w["energy_price"],
            w["productivity"],
            w["demand_ratio"],
        )
        <= 0
    ):
        raise ValueError("positive rates required")
    return w


def generate(kind, seed, *, horizon=20, **changes):
    """Same initial people, firms and order shocks as v3.1. Branch after quarter 5."""
    case = old.generate(kind, seed, horizon=horizon)
    base = case["worlds"][0]
    base["reference_scale"] = base["scale"]
    for k in old.DEFAULT:
        base.pop(k)
    w = configure(base, horizon=horizon, **changes)
    case["worlds"] = [w]
    for side, path in enumerate(case["paths"]):
        for q, shock in enumerate(path, 1):
            # First five quarters are common. Slow branch has half the annual rates.
            shock.pop("eta")
            shock["pace"] = 0 if q <= 5 else (0.5, 1.0)[side]
    return case


def technical(w, shock, q):
    """Chip price/performance affects new purchases only. Other CapEx is unchanged."""
    years = max(q - 5, 0) / 4
    pace = shock["pace"]
    chip = (1 + w["chip_growth"] * pace) ** years
    hardware = 1 / (1 - SERVER_SHARE + SERVER_SHARE / chip)
    algorithm = (1 + w["software_growth"] * pace) ** years
    electricity = w["energy_weeks"] * w["grid_factor"] ** ((q - 1) / 20)
    per_week = 1 / (algorithm * (1 + w["energy_gain"]) ** ((q - 1) / 4))
    return {
        "hardware": hardware,
        "algorithm": algorithm,
        "electricity": electricity,
        "per_week": per_week,
        "coverage": 1.0 if w["frontier"] else w["coverage"],
    }


def brief(w):
    return (
        labor_brief(w)
        | {k: w[k] for k in DEFAULT}
        | {"finance": w["finance"], "reference_scale": w["reference_scale"]}
    )


# Companion presets. The near-term proxy was selected in calibration.py on pilot seeds.
NEAR = {"initial_weeks": 52, "chip_growth": 0.05, "software_growth": 0.01}
SUPERINTELLIGENCE = {
    "frontier": True,
    "productivity": 5.0,
    "chip_growth": 0.49,
    "grid_factor": 3.0,
}

LEVELS = {"scale": (650, 1650), "energy_weeks": (52, 312)}
SHOCKS = ("home", "orders")
DEV = tuple(range(4901000, 4901008))
TEST = tuple(range(4902000, 4902016))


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
            event["pace"] = 1.0
            # A regime change at q6, a reversal at q11, then a return at q16.
            high = side ^ int(11 <= q <= 15)
            if shock == "home":
                event["outside"] = (50, 550)[high] / base["worlds"][0]["outside"]
            else:
                event["orders"] *= (0.55, 1.25)[high]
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
