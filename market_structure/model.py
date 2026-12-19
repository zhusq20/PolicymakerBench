"""Common transaction grid and separate supplier rules, without changing old defaults."""

from dataclasses import dataclass
from math import ceil, floor

from env_v4 import capital as legacy
from env_v5 import capital as market
from env_v5 import engine
from env_v5_1 import capital
from env_v5_1.audit import audit, require
from env_v5_1.granularity.model import Suppliers, finalize, settle
from env_v5_1.scenarios import configure


def spot(w, p, m, receipt, t, remaining):
    """v4 investment test. The grid allocated to a single firm is its feasible demand."""
    a = settle(w, p, m, receipt, t, remaining)
    h, eta = t["hardware"], t["algorithm"]
    cost = 100 * w["unit_cost"]
    target = min(m["requested"], t["grid"]) / t["ticks_per_week"] / eta
    gap = max(0.0, target - a["surviving"] - sum(x for _, _, x in p["projects"]))
    profitable = (t["fee"] - t["operating"]) * eta * h * a["utilization"] > cost * (
        w["wear"] + w["hurdle"]
    )
    need = ceil(gap * cost / h) if remaining and w["reinvest"] and profitable else 0
    if not w["expand"]:
        need = min(need, a["depreciation"])
    if remaining < w["build"]:
        need = min(need, a["quick_limit"])
    internal = min(need, floor(a["available"] * w["finance"]))
    a.update(profitable=profitable, need=need, internal=internal, gap=need - internal)
    return a


class Monopoly(Suppliers):
    @staticmethod
    def operate(w, providers, clearing, receipt, t, remaining, n):
        return market.operate(
            w, providers, clearing, receipt, t, remaining, n, settle=spot
        )


class NoDiscount(Suppliers):
    """Price toward normal cost plus markup even when idle, retaining v5.1 inertia."""

    def terms(self, w, shock, providers, q, enabled):
        t = super().terms(dict(w, pricing="v5"), shock, providers, q, enabled)
        return capital.reprice(w, providers, t, compete=False)


def check_v4(w, shocks, r):
    for j, row in enumerate(r["rows"]):
        (a,) = row["ai"]["providers"]
        p = a["opening"]
        ref = legacy.terms(w, shocks[j], p, j + 1)
        require(
            all(a[k] == ref[k] for k in ("operating", "fee", "algorithm", "hardware")),
            j,
            "v4 pricing",
        )
        remaining = len(shocks) - 1 - j
        demand = min(a["requested"], a["grid"]) / a["ticks_per_week"]
        pending = sum(x for _, _, x in p["projects"])
        viable = (a["fee"] - a["operating"]) * a["algorithm"] * a["hardware"] * a[
            "utilization"
        ] > 100 * w["unit_cost"] * (w["wear"] + w["hurdle"])
        missing = demand / a["algorithm"] - a["surviving"] - pending
        amount = (
            max(0, ceil(missing * (100 * w["unit_cost"]) / a["hardware"]))
            if remaining and w["reinvest"] and viable
            else 0
        )
        if not w["expand"]:
            amount = min(amount, a["depreciation"])
        if remaining < w["build"]:
            amount = min(amount, a["quick_limit"])
        require(
            viable == a["profitable"]
            and amount == a["need"]
            and a["internal"] == min(amount, floor(w["finance"] * a["available"])),
            j,
            "v4 plan",
        )


@dataclass(frozen=True)
class Economy:
    rule: str
    ticks: int = 40

    def __post_init__(self):
        if (
            self.rule not in ("v4", "solo", "independent", "v51")
            or self.ticks not in (1, 40)
            or type(self.ticks) is not int
        ):
            raise ValueError("unknown market or service resolution")

    def setup(self, world):
        count = 1 if self.rule in ("v4", "solo") else 3
        w = configure(
            world,
            providers=count,
            pricing="v5" if self.rule == "v4" else "adaptive",
            planning="spot" if self.rule == "v4" else "mean",
        )
        if w["heterogeneity"] or w["partial"] or w["switch_cost"]:
            raise ValueError(
                "matched comparison requires homogeneous full contracts without switching costs"
            )
        model = {
            "v4": Monopoly,
            "solo": NoDiscount,
            "independent": NoDiscount,
            "v51": Suppliers,
        }[self.rule]
        return w, model(self.ticks, 1)

    def options(self, options):
        revise = options.get("revise")
        if revise is not None:

            def weekly_update(update):
                for row in update["history"]:
                    row["capacity"] /= self.ticks
                    for p in row["providers"]:
                        p["capacity"] /= self.ticks
                        p["used"] /= self.ticks
                return revise(update)

            options["revise"] = weekly_update
        return options

    def finish(self, w, shocks, r):
        if r["status"] == "FEASIBLE":
            audit(
                w,
                r,
                r["profile"],
                adaptive_single=self.rule == "solo",
                compete=self.rule == "v51",
            )
            if self.rule == "v4":
                check_v4(w, shocks, r)
        return finalize(r, self.ticks)

    def replay(self, world, shocks, law, **options):
        w, model = self.setup(world)
        result = engine.replay(
            w, shocks, law, provider_model=model, **self.options(options)
        )
        return self.finish(w, shocks, result)

    def submission(self, source, world, paths, **options):
        w, model = self.setup(world)
        results = engine.submission(
            source, w, paths, provider_model=model, **self.options(options)
        )
        return [self.finish(w, path, r) for path, r in zip(paths, results, strict=True)]


v4 = Economy("v4")
v51 = Economy("v51")
