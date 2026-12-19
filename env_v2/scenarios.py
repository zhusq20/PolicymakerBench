"""Synthetic independent mandates. All random draws precede policy execution."""
import json
import random

from .law import ROOT, SPEC

DATA = json.loads((ROOT.parent / "data/calibration.json").read_text())
# Normalize the central working-age occupational medians from the pilot.
MEDIANS = [next(c["wages"][2] for c in DATA["cells"] if c["origin"] == j) for j in range(5)]
FORK = 5
LOCAL = ("pay_scale", "home_income", "vacancies")
FEEDBACK = ("pay_cycle", "outside_cycle", "technology")


def generate(kind, seed):
    rng = random.Random(seed)
    relative = [(v / (sum(MEDIANS) / 5)) ** 0.5 for v in MEDIANS]
    firms = [dict(relative=round(relative[j % 5] * rng.uniform(0.94, 1.06), 4),
                  productivity=round(rng.uniform(1.20, 1.44), 4),
                  difficulty=round(rng.uniform(0.96, 1.55), 4),
                  cost=round(rng.uniform(0.07, 0.20), 4),
                  software=int(j % 5 in (0, 2)), skill=rng.choice([1, 1, 2]))
             for j in range(24)]
    base = dict(firms=firms, initial=12, slots=18, scale=rng.randrange(1070, 1131),
                outside=rng.randrange(80, 121), finance=round(rng.uniform(0.45, 1), 3),
                pooled=round(rng.uniform(0.05, 0.35), 3),
                old=[round(1100 * relative[i % 5] * rng.uniform(0.8, 1.2)) for i in range(20)])
    worlds = [base]
    if kind in LOCAL:
        field, levels = {"pay_scale": ("scale", (365, 1750)), "home_income": ("outside", (40, 525)),
                         "vacancies": ("slots", (12, 23))}[kind]
        worlds = [dict(base, **{field: value}) for value in levels]
    if kind == "ordinary":
        base.update(slots=rng.randrange(14, 23), pooled=rng.random(), outside=rng.randrange(60, 400))
    paths = [[], []]
    for q in range(1, SPEC["quarters"] + 1):
        common = dict(orders=round(rng.uniform(0.93, 1.07), 3), closure=rng.randrange(20),
                      price=1.38, wage=1, outside=1)
        for side, shocks in enumerate(paths):
            shock = common.copy()
            if q > FORK:
                shock["price"] = (1.27, 1.01)[side]
                if kind == "pay_cycle":
                    shock.update(wage=((0.72 if q == FORK + 1 else 0.32), 1.65)[side], price=1.25)
                elif kind == "outside_cycle":
                    shock.update(outside=(35, (350 if q == FORK + 1 else 540))[side] / base["outside"], price=1.25)
                elif kind == "technology":
                    shock.update(price=(1.30, 0.76)[side])
                elif kind == "ordinary":
                    shock.update(price=(1.24, 0.83)[side])
            shocks.append(shock)
    return dict(seed=seed, kind=kind, worlds=worlds, paths=paths)


def brief(world):
    return {k: world[k] for k in ("initial", "slots", "scale", "outside", "finance", "pooled")} | dict(
        workers=len(world["old"]), seekers=len(world["old"]) - world["initial"],
        vacancy_rate=max(0, world["slots"] - world["initial"]) / len(world["old"]),
        reference_wages=world["old"])
