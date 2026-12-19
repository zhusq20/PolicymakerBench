"""Ablation switches for provider decisions, leaving the rest of v5 unchanged."""

from env_v5 import scenarios as base

NEAR = base.NEAR.copy()
SUPERINTELLIGENCE = base.SUPERINTELLIGENCE.copy()
DEFAULTS = {"pricing": "adaptive", "planning": "mean", "memory": 4}


def configure(world, **changes):
    w = base.configure(world, **{k: v for k, v in changes.items() if k not in DEFAULTS})
    for key, default in DEFAULTS.items():
        value = changes.get(key, w.get(key, default))
        if (
            type(value) is not type(default)
            or (key == "pricing" and value not in ("v5", "adaptive", "follow"))
            or (key == "memory" and not 1 <= value <= 40)
            or (key == "planning" and value not in ("spot", "mean", "tail", "smooth"))
        ):
            raise ValueError(key)
        w[key] = value
    return w


def generate(kind, seed, *, horizon=20, **changes):
    case = base.generate(kind, seed, horizon=horizon)
    case["worlds"] = [configure(case["worlds"][0], **changes)]
    return case
