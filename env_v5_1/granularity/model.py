"""Exact integer trading units inside v5.1, weekly quantities on the output boundary."""

from dataclasses import dataclass
from math import floor

from env_v3.law import money
from env_v3.production import W
from env_v5 import capital as market
from env_v5 import engine
from env_v5.orders import Exchange as Weekly
from env_v5_1 import capital
from env_v5_1.audit import audit, require
from env_v5_1.scenarios import configure


class Exchange(Weekly):
    """With identical technology, the cheapest prefix meets a fixed quantity at least cost."""

    def __init__(self, world, terms, law, stats):
        super().__init__(world, terms, law, stats)
        self.receipts = [0] * len(terms["offers"])

    @staticmethod
    def best(slot, terms, rate, previous, switching, left=None, grid=None, late=False):
        ticks = terms["ticks_per_week"]
        window = W - 3 if late else W
        cap = round(slot.order_cents * window / W)
        unit = slot.ai_week_cents
        block = terms["order_block"]
        count = min(
            window * ticks, block * ((cap * ticks + unit * block - 1) // (unit * block))
        )
        if grid is not None and count > grid:
            return None
        fees = [a["fee"] for a in terms["offers"]]
        n = len(fees)
        start = (slot.firm + terms["q"]) % n
        mix = [0] * n
        need = count
        for i in sorted(range(n), key=lambda i: (fees[i], (i - start) % n)):
            mix[i] = min(need, left[i]) if left is not None else need
            need -= mix[i]
            if not need:
                break
        if need:
            return None
        # Quoted prices have weekly precision. Round each supplier's line
        # once per order, never each tick. The tax applies to the combined bill.
        bill = sum(round(x * p / ticks) for x, p in zip(mix, fees, strict=True))
        levy = round(rate * bill)
        sale = min(cap, round(count * unit / ticks))
        return {
            "sales": sale,
            "wages": 0,
            "imports": 0,
            "service_weeks": count,
            "levy": levy,
            "subsidy": 0,
            "invoice": bill,
            "margin": sale - bill - levy,
            "machine": True,
            "assisted": False,
            "gain": sale - money(slot.product, count / ticks),
            "fallback": late,
            "mix": tuple(mix),
            "switching": 0,
            "prior_suppliers": previous,
        }

    def clear(self, outcomes, late=False):
        bids = tuple(self.bids)
        super().clear(outcomes, late)
        for j in bids:
            if j in outcomes:
                for i, x in enumerate(outcomes[j]["mix"]):
                    self.receipts[i] += round(
                        x
                        * self.terms["offers"][i]["fee"]
                        / self.terms["ticks_per_week"]
                    )

    def totals(self):
        return super().totals() | {"receipts": self.receipts}


def settle(w, p, m, receipt, t, remaining):
    """Same as the operating part of v4, with invoices already rounded by contract."""
    count = m["used_weeks"]
    weeks = count / t["ticks_per_week"]
    installed = p["stock"] - sum(c for _, c, _ in p["projects"])
    depreciation = round(installed * w["wear"])
    cost = round(count * t["operating"] / t["ticks_per_week"])
    profit = receipt - cost - depreciation
    payout = max(0, round(w["payout_rate"] * profit))
    surviving = p["compute"] * (1 - w["wear"]) if installed > depreciation else 0.0
    load = count / t["capacity"] if t["capacity"] else p["utilization"]
    unit = 100 * w["unit_cost"]
    quick = max(0, floor((p["room"] - surviving) * unit / t["hardware"] + 1e-7))
    # The actual plan follows in apply_plan, after all three grid signals are available.
    return dict(
        t,
        eta=t["algorithm"],
        opening=p.copy(),
        used=count,
        requested=m["requested"],
        revenue=receipt,
        cost=cost,
        depreciation=depreciation,
        profit=profit,
        payout=payout,
        available=p["cash"] + receipt - cost - payout,
        quick_limit=quick,
        surviving=surviving,
        utilization=0.75 * p["utilization"] + 0.25 * load,
        energy_used=weeks * t["per_week"],
        profitable=False,
        need=0,
        internal=0,
        gap=0,
    )


@dataclass(frozen=True)
class Suppliers:
    ticks: int
    block: int
    Exchange = Exchange
    initial = staticmethod(capital.initial)
    consolidate = staticmethod(capital.consolidate)
    invest = staticmethod(capital.invest)

    def terms(self, w, shock, providers, q, enabled):
        t = capital.terms(w, shock, providers, q, enabled, ticks=self.ticks)
        t["order_block"] = self.block
        for item in [t, *t["offers"]]:
            item["ticks_per_week"] = self.ticks
        return t

    @staticmethod
    def operate(w, providers, clearing, receipt, t, remaining, n):
        ai, citizens, owners = market.operate(
            w, providers, clearing, receipt, t, remaining, n, settle=settle
        )
        capital.apply_plan(w, ai, remaining)
        for a in ai["providers"]:
            # The legacy diagnostic counterfactual is not run by this adapter.
            del a["old_need"], a["old_test"]
        return ai, citizens, owners


def weekly(rows, ticks):
    """Normalize only after the raw integer ledger has passed the independent audit."""
    for row in rows:
        ai = row["ai"]
        del ai["order_block"]
        for a in [ai, *ai["providers"]]:
            del a["ticks_per_week"]
            for key in (
                "grid",
                "capacity",
                "potential",
                "used",
                "requested",
                "forecast",
                "target",
                "supported",
            ):
                if key in a:
                    a[key] /= ticks
            if "signals" in a:
                a["signals"] = tuple(x / ticks for x in a["signals"])
                for key in ("opening", "closing"):
                    if "signals" in a[key]:
                        a[key]["signals"] = tuple(x / ticks for x in a[key]["signals"])
        for firm in row.get("firms", ()):
            firm["service_weeks"] /= ticks
            if "mix" in firm:
                firm["mix"] = tuple(x / ticks for x in firm["mix"])
        for j in row["order_book"]:
            j["weeks"] /= ticks
            j["mix"] = tuple(x / ticks for x in j["mix"])


def replay(world, shocks, law, ticks, *, order_ticks=None):
    """One fixed-law replay. One tick is 1/ticks of the same physical service week."""
    w = configure(world)
    if type(ticks) is not int or ticks < 1:
        raise ValueError("positive integer units per week required")
    if order_ticks is None:
        order_ticks = ticks
    if type(order_ticks) is not int or order_ticks < 1 or ticks % order_ticks:
        raise ValueError("buyer units must be whole multiples of supplier units")
    block = ticks // order_ticks
    if (
        w["heterogeneity"]
        or w["switch_cost"]
        or w["partial"]
        or w["providers"] != 3
        or w["planning"] != "mean"
    ):
        raise ValueError(
            "this comparison uses homogeneous suppliers and the v5.1 full order rule"
        )
    r = engine.replay(w, shocks, law, provider_model=Suppliers(ticks, block))
    audit(w, r)
    return finalize(r, ticks, block)


def finalize(r, ticks, block=1):
    """Check the minimum full contract in integer units before publishing weeks."""
    for row in r["rows"]:
        for j in row["order_book"]:
            if j["machine"]:
                window = 10 if j["late"] else W
                cap = round(j["cap"] * window / W)
                qty = j["weeks"]
                require(
                    qty % block == 0
                    and (qty - block) * j["ai_week"] < cap * ticks
                    and (qty == window * ticks or qty * j["ai_week"] >= cap * ticks),
                    row["q"],
                    "minimal contract",
                )
    weekly(r["rows"], ticks)
    return r
