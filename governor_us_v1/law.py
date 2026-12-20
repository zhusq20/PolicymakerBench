"""Same safe expression language; explicit, enforced US-scale policy bounds."""

import json
import math

from env_v3 import law as base
from env_v6.law import DEFAULTS as OLD_DEFAULTS, Law as FormulaLaw
from . import calibration as c

DEFAULTS = OLD_DEFAULTS | dict(u=.05, wage=c.WAGE, outside=100, vacancy=.05, order_index=1)


def bounds(name, args):
    env = dict(zip(base.CHANNELS[name], args, strict=True))
    if name == "purchase":
        return 0, c.PURCHASE_MAX
    if name == "employer":
        if env["course"]:
            return 0, c.TRAINING_SHARE_MAX * env["course"]
        return 0, min(.15 * env["pay"], c.EMPLOYER_WEEKLY_MAX)
    if name == "person":
        high = (min(c.SUPPORT_WEEKLY_MAX, c.SUPPORT_REPLACEMENT_MAX * env["old"])
                if env["pay"] == 0 and env["old"] > 0 else c.OTHER_SUPPORT_WEEKLY_MAX)
        return -(c.WAGE_TAX_MAX - c.BASE_TAX) * env["pay"], high
    if name == "owner":
        return 0, (c.DIVIDEND_TAX_MAX - c.BASE_TAX) * env["div"]
    if name == "fund":
        return 0, 1
    raise ValueError(name)


class Law(FormulaLaw):
    """Out-of-range output rejects the attempted quarter; never silently clips 5000%."""

    def call(self, name, stats, *args, trace=None):
        if stats.keys() != DEFAULTS.keys():
            raise ValueError("publication schema")
        env = dict(zip(base.CHANNELS[name], args, strict=True), C=c.WAGE, **stats)
        try:
            value = self.functions[name](env, trace)
            if not math.isfinite(value):
                raise base.InvalidLaw("non-finite payment")
        except ArithmeticError as exc:
            raise base.InvalidLaw("arithmetic") from exc
        low, high = bounds(name, args)
        tolerance = 1e-9 * max(1, abs(low), abs(high))
        if value < low - tolerance or value > high + tolerance:
            raise base.InvalidLaw(f"{name}: output {value:.6g} outside [{low:.6g}, {high:.6g}]")
        return min(high, max(low, value))  # floating-point tolerance only


def policy(purchase="0", employer="0", person="0", owner="0", fund="0"):
    return Law(json.dumps(dict(purchase=purchase, employer=employer, person=person,
                               owner=owner, fund=fund), sort_keys=True))


CARETAKER = policy().source
