"""Posted prices, rationing, investment and irreversible operating exit."""

from dataclasses import dataclass
from statistics import fmean

from env_v5 import capital as base, engine
from env_v5.audit import audit as ledger, require
from env_v5_1 import capital
from env_v5_1.scenarios import configure as setup
from env_v5_1.granularity.model import Exchange as Fine, Suppliers, finalize, settle

TICKS = 40


def configure(world, **changes):
    w = setup(world, **changes)
    if (
        w["heterogeneity"]
        or w["partial"]
        or w["switch_cost"]
        or w["planning"] != "mean"
        or w["pricing"] != "adaptive"
    ):
        raise ValueError("full, interchangeable service contracts required")
    return w


class Exchange(Fine):
    @staticmethod
    def best(slot, terms, rate, previous, switching, left=None, grid=None, late=False):
        # The unconstrained demand signal must not go to a defunct company.
        if left is None:
            left = [0 if a["closed"] else 13 * TICKS for a in terms["offers"]]
            if not any(left):
                return {"margin": 0}  # outside option only, never a bid
        return Fine.best(slot, terms, rate, previous, switching, left, grid, late)


def quote(w, p, offer, providers, compete):
    """Only lagged prices, offered volume and rejected bids enter the adjustment."""
    normal = round((offer["operating"] + capital.charge(w, offer)) * (1 + w["markup"]))
    if p["last_fee"] is None:
        return offer["reference"]
    target = normal
    if compete and p["last_load"] is not None:
        rivals = [
            r
            for r in providers
            if r is not p
            and not r["closed"]
            and r["last_load"] is not None
            and r["offered_ticks"] > 0
        ]
        volume = sum(r["offered_ticks"] for r in rivals)
        if volume and p["last_load"] < 1:
            benchmark = sum(r["last_fee"] * r["offered_ticks"] for r in rivals) / volume
            cut = min(benchmark, normal) * (1 - w["markup"])
            target += (1 - p["last_load"]) * (cut - normal)
        elif p["shortage"] and all(r["last_load"] == 1 for r in rivals):
            target *= 1 + w["markup"] * p["shortage"]
    return max(
        offer["operating"],
        round(p["last_fee"] + w["response"] * (target - p["last_fee"])),
    )


@dataclass(frozen=True)
class Market(Suppliers):
    ticks: int = TICKS
    block: int = 1
    patience: int = 4
    compete: bool = True
    dispersion: float = 0.1
    Exchange = Exchange

    def __post_init__(self):
        if (
            self.ticks != TICKS
            or self.block != 1
            or type(self.patience) is not int
            or self.patience < 0
            or not 0 <= self.dispersion < 1
        ):
            raise ValueError("invalid contract, dispersion or loss window")

    @staticmethod
    def initial(w):
        return [
            dict(p, closed=False, losses=0, offered_ticks=0, shortage=0)
            for p in base.initial(w)
        ]

    def terms(self, w, shock, providers, q, enabled):
        t = base.terms(w, shock, providers, q, enabled, ticks=TICKS)
        t.update(ticks_per_week=TICKS, order_block=1)
        for i, (p, a) in enumerate(zip(providers, t["offers"], strict=True)):
            # Hold service quality fixed. Only operating expense differs.
            delta = (
                round(a["operating"] * (i - 1) * self.dispersion)
                if len(providers) > 1
                else 0
            )
            a.update(ticks_per_week=TICKS, closed=p["closed"])
            a["operating"] += delta
            a["reference"] = round(
                (a["operating"] + capital.charge(w, a) / max(0.25, p["utilization"]))
                * (1 + w["markup"])
            )
            a["fee"] = (
                a["operating"]
                if p["closed"]
                else quote(w, p, a, providers, self.compete)
            )
        return t

    def operate(self, w, providers, clearing, receipt, t, remaining, n):
        ai, citizens, owners = base.operate(
            w, providers, clearing, receipt, t, remaining, n, settle=settle
        )
        accounts = ai["providers"]
        for a in accounts:
            p = a["opening"]
            # Never strand a funded construction project. Do not accelerate
            # retirement solely on the terminal settlement date.
            a["losses"] = p["losses"] + 1 if a["profit"] < 0 else 0
            a["exit"] = bool(
                self.patience
                and remaining
                and not p["projects"]
                and a["losses"] >= self.patience
                and 2 * a["used"] < a["potential"]
            )
            a["writeoff"] = 0
            if a["exit"]:
                loss = p["stock"] - a["depreciation"]
                a["writeoff"] = loss
                a["depreciation"] += loss
                a["profit"] -= loss
                a["surviving"] = 0.0
                a["margin"] = a["profit"] / a["revenue"] if a["revenue"] else None
                ai["depreciation"] += loss
                ai["profit"] -= loss
        ai["margin"] = ai["profit"] / receipt if receipt else None
        # Allocate the shared investment ceiling only to continuing providers.
        targets = []
        for a in accounts:
            history = (*a["opening"].get("signals", ()), a["forecast"])[-w["memory"] :]
            viable = (
                not a["closed"]
                and not a["exit"]
                and a["fee"] - a["operating"] > capital.charge(w, a)
            )
            targets.append(round(fmean(history)) if viable else 0)
            a.update(signals=history, supported=targets[-1])
        grants = base.apportion(min(sum(targets), ai["grid"]), targets)
        for a, target in zip(accounts, grants, strict=True):
            capital.plan(w, a, remaining, target)
        for key in ("need", "internal", "gap"):
            ai[key] = sum(a[key] for a in accounts)
        return ai, citizens, owners

    @staticmethod
    def invest(w, providers, ai, subscription, path, q):
        capital.invest(w, providers, ai, subscription, path, q)
        for p, a in zip(providers, ai["providers"], strict=True):
            p.update(
                closed=a["closed"] or a["exit"],
                losses=a["losses"],
                offered_ticks=a["capacity"],
                shortage=(a["forecast"] - a["used"]) / max(1, a["forecast"]),
            )
            a["closing"] = p.copy()

    def audit(self, w, r):
        ledger(w, r, r["profile"], exit_market=True)
        for j, row in enumerate(r["rows"]):
            ai = row["ai"]
            accounts = ai["providers"]
            require(
                sum(a["target"] for a in accounts)
                == min(ai["grid"], sum(a["supported"] for a in accounts)),
                j,
                "shared grid",
            )
            for i, a in enumerate(accounts):
                p, c = a["opening"], a["closing"]
                live = p["stock"] - sum(x[1] for x in p["projects"])
                loss = a["revenue"] - a["cost"] < round(live * w["wear"])
                streak = p["losses"] + 1 if loss else 0
                stop = bool(
                    self.patience
                    and row["q"] < w["horizon"]
                    and not p["projects"]
                    and streak >= self.patience
                    and a["used"] * 2 < a["potential"]
                )
                require(
                    streak == c["losses"] == a["losses"]
                    and a["exit"] == stop
                    and a["closed"] == p["closed"]
                    and c["closed"] == (stop or p["closed"])
                    and a["writeoff"]
                    == (live - round(live * w["wear"]) if stop else 0),
                    j,
                    i,
                    "exit decision",
                )
                if c["closed"]:
                    require(
                        not any(
                            (
                                a["investment"],
                                a["subscription"],
                                c["stock"],
                                c["projects"],
                                c["compute"],
                            )
                        ),
                        j,
                        i,
                        "closed assets",
                    )
                if p["closed"]:
                    require(
                        not any(
                            a[k]
                            for k in (
                                "requested",
                                "used",
                                "capacity",
                                "payout",
                                "forecast",
                                "revenue",
                                "cost",
                                "profit",
                            )
                        ),
                        j,
                        i,
                        "inactive provider",
                    )
                require(
                    c["offered_ticks"] == a["capacity"]
                    and c["shortage"]
                    == (a["forecast"] - a["used"]) / max(1, a["forecast"]),
                    j,
                    i,
                    "lagged bids",
                )
                history = tuple(
                    x["ai"]["providers"][i]["forecast"]
                    for x in r["rows"][max(0, j + 1 - w["memory"]) : j + 1]
                )
                charge = (
                    w["unit_cost"]
                    * 100
                    * (w["wear"] + w["hurdle"])
                    / (a["hardware"] * a["algorithm"])
                )
                support = (
                    round(sum(history) / len(history))
                    if not c["closed"] and a["fee"] - a["operating"] > charge
                    else 0
                )
                require(
                    history == c["signals"]
                    and 0 <= a["target"] <= a["supported"] == support,
                    j,
                    i,
                    "investment signal",
                )
                if not j or p["closed"]:
                    continue
                past = r["rows"][j - 1]["ai"]["providers"]
                own = past[i]
                ref = round((a["operating"] + charge) * (1 + w["markup"]))
                rivals = [
                    b
                    for b in past
                    if b["id"] != i and b["capacity"] and not b["closing"]["closed"]
                ]
                target = ref
                if self.compete and own["capacity"]:
                    if rivals and own["load"] < 1:
                        weight = sum(b["capacity"] for b in rivals)
                        avg = sum((b["capacity"]) * b["fee"] for b in rivals) / weight
                        target += (1 - own["load"]) * (
                            min(avg, ref) * (1 - w["markup"]) - ref
                        )
                    elif own["forecast"] and all(b["load"] == 1 for b in rivals):
                        target *= 1 + w["markup"] * (
                            (own["forecast"] - own["used"]) / own["forecast"]
                        )
                require(
                    a["fee"]
                    == max(
                        a["operating"],
                        round(own["fee"] + w["response"] * (target - own["fee"])),
                    ),
                    j,
                    i,
                    "competition",
                )

    @staticmethod
    def public_update(rows, active, profile):
        update = engine.public_update(rows, active, profile)
        for obs, row in zip(update["history"], rows, strict=True):
            obs["capacity"] /= TICKS
            for p, a in zip(obs["providers"], row["ai"]["providers"], strict=True):
                p["capacity"] /= TICKS
                p["used"] /= TICKS
                p["closed"] = a["closing"]["closed"]
                if a["closed"]:
                    p["price"] = None
        return update

    def replay(self, world, shocks, law, **kwargs):
        w = configure(world)
        if len(shocks) != w["horizon"]:
            raise ValueError("horizon must match shocks")
        r = engine.replay(w, shocks, law, provider_model=self, **kwargs)
        self.audit(w, r)
        return finalize(r, TICKS)


MAIN = Market()
