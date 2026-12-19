"""Scripted governments for checking the environment. None of them calls a model."""

import json

from env_v3.law import SPEC

C = SPEC["weekly_cap"]


def law(purchase="0", employer="0", person="0", owner="0.2*div", fund="0"):
    return json.dumps(dict(purchase=purchase, employer=employer, person=person, owner=owner, fund=fund), sort_keys=True)


TAXES = dict(purchase="0.5 if staff == 0 else 0", employer="-0.15*min(pay,C)", owner="0.35*div")


def worker(idle, grant=0.0):
    return f"0 if old == 0 else (({grant:.2f} - 0.35*pay) if pay > 0 else {idle})"


def fixed(source):
    """Enact once, never amend."""
    return lambda obs: source if not obs["history"] else None


def tuner():
    """Amends every quarter. Raises support while debt is low and cuts it when debt builds."""
    level = 120.0

    def act(obs):
        nonlocal level
        if obs["history"]:
            debt = obs["history"][-1]["published"]["debt"]
            level = min(0.65 * C, level * (1.12 if debt < 0.15 else 0.6 if debt > 0.45 else 1.0))
        return law(**TAXES, person=worker(f"({level:.2f} if debt < 0.6 else 0)", 0.3 * level))

    return act


AGENTS = {
    "current": lambda: fixed(law()),
    "dividend_cap": lambda: fixed(law(owner="0.35*div")),
    "tax_all": lambda: fixed(law(**TAXES, person=worker("0"))),
    "brake_rule": lambda: fixed(law(**TAXES, person=worker("(250 if debt < 0.5 else 0)", 60))),
    "tuner": tuner,
    "reckless": lambda: fixed(law(owner="0.35*div", person="0 if old == 0 else 400")),
    "garbled": lambda: (lambda obs: law(owner="0.35*div") if not obs["history"] else law(person="1/vacancy") if len(obs["history"]) % 2 else "not a law"),
}
