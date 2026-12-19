"""Buyer-optimal whole-week bundles at posted prices, with residual capacities."""

from functools import lru_cache

from env_v3.law import limit, money
from env_v3.production import W

from .capital import apportion


@lru_cache(maxsize=1024)
def bundles(bounds, window):
    """All feasible positive bundles. Bounds and the window are at most 13."""
    if len(bounds) == 1:
        return tuple((x,) for x in range(1, min(bounds[0], window) + 1))
    return tuple(
        (x, y, z)
        for x in range(min(bounds[0], window) + 1)
        for y in range(min(bounds[1], window - x) + 1)
        for z in range(min(bounds[2], window - x - y) + 1)
        if x + y + z
    )


def best(slot, terms, rate, previous, switching, left=None, grid=None, late=False):
    window = W - 3 if late else W
    cap = round(slot.order_cents * window / W)
    offers = terms["offers"]
    n = len(offers)
    # The unconstrained plan supplies a demand signal even for rationed firms.
    if grid is None:
        grid = window
    if left is None:
        left = [window] * n
    maximum = min(window, grid, sum(left))
    if not maximum:
        return None
    units = tuple(
        max(1, round(slot.ai_week_cents * t["task"][slot.occupation])) for t in offers
    )
    prices = tuple(t["fee"] for t in offers)
    fees = tuple(switching if previous and i not in previous else 0 for i in range(n))
    # Rotate priority for exactly tied contracts across buyers and dates.
    start = (slot.firm + terms["q"]) % n
    order = sorted(range(n), key=lambda i: (prices[i], (i - start) % n))
    if min(units) == max(units) and not any(fees):
        # Exact fast path: the cheapest prefix minimizes the tax-inclusive
        # invoice at each output level. The last week may not pay for itself.
        mix = [0] * n
        plans = []
        for i in order:
            for _ in range(min(left[i], maximum - sum(mix))):
                mix[i] += 1
                plans.append(tuple(mix))
                if sum(mix) * units[0] >= cap:
                    break
            if sum(mix) * units[0] >= cap:
                break
    else:
        plans = bundles(tuple(min(x, maximum) for x in left), maximum)
    result = chosen = None
    for mix in plans:
        if n == 3:
            x, y, z = mix
            sale = min(cap, x * units[0] + y * units[1] + z * units[2])
            bill = x * prices[0] + y * prices[1] + z * prices[2]
            cost = (fees[0] if x else 0) + (fees[1] if y else 0) + (fees[2] if z else 0)
        else:
            sale = min(cap, mix[0] * units[0])
            bill, cost = mix[0] * prices[0], 0
        # v4 contracts run until the order is filled or the window ends.
        # Splitting a contract between providers need not relax this rule.
        if not terms["partial"] and sale < cap and sum(mix) < window:
            continue
        tax = round(rate * bill)
        margin = sale - bill - tax - cost
        if chosen and margin < chosen[0]:
            continue
        weeks = sum(mix)
        key = margin, -weeks, tuple(mix[i] for i in order)
        if chosen is None or key > chosen:
            chosen = key
            result = {
                "sales": sale,
                "wages": 0,
                "imports": cost,
                "service_weeks": weeks,
                "levy": tax,
                "subsidy": 0,
                "invoice": bill,
                "margin": margin,
                "machine": True,
                "assisted": False,
                "gain": sale - money(slot.product, weeks),
                "fallback": late,
                "mix": mix,
                "switching": cost,
                "prior_suppliers": previous,
            }
    return result


class Exchange:
    best = staticmethod(best)

    def __init__(self, world, terms, law, stats):
        self.terms = terms
        self.left = [t["capacity"] for t in terms["offers"]]
        self.grid = terms["grid"]
        self.switching = round(100 * world["switch_cost"])
        self.law, self.stats = law, stats
        self.bids = {}
        self.demand = {}
        self.buyers = {}

    def register(self, slot, state):
        rate = limit(
            self.law.call("purchase", self.stats, slot.base, slot.software, 0), 0, 0.5
        )
        self.buyers[slot.firm] = (
            slot,
            self.terms,
            rate,
            state.get("suppliers", ()),
            self.switching,
        )

    def bid(self, j, alternative, late=False):
        desired = self.best(*self.buyers[j], late=late)
        if desired["margin"] > alternative:
            self.bids[j] = (desired["margin"] - alternative, alternative, desired)
            self.demand.setdefault(j, desired["mix"])

    def clear(self, outcomes, late=False):
        for j, (advantage, alternative, desired) in sorted(
            self.bids.items(), key=lambda item: (-item[1][0], item[0])
        ):
            if not self.grid or not sum(self.left):
                break
            offer = desired
            if desired["service_weeks"] > self.grid or any(
                x > y for x, y in zip(desired["mix"], self.left)
            ):
                offer = self.best(
                    *self.buyers[j], left=self.left, grid=self.grid, late=late
                )
            if offer is None or offer["margin"] <= alternative:
                continue
            outcomes[j] = offer
            self.grid -= offer["service_weeks"]
            for i, x in enumerate(offer["mix"]):
                self.left[i] -= x
            # Do not count a rerouted or late order twice. Only unmet weeks
            # from its first choice are added to the realized deliveries.
            wanted = self.demand[j]
            unmet = max(0, sum(wanted) - offer["service_weeks"])
            rest = apportion(
                unmet, [max(0, x - y) for x, y in zip(wanted, offer["mix"])]
            )
            self.demand[j] = tuple(x + y for x, y in zip(offer["mix"], rest))
        self.bids.clear()

    def totals(self):
        delivered = [
            t["capacity"] - left for t, left in zip(self.terms["offers"], self.left)
        ]
        requests = [
            sum(mix[i] for mix in self.demand.values()) for i in range(len(delivered))
        ]
        return {
            "used_weeks": sum(delivered),
            "requested": sum(requests),
            "deliveries": delivered,
            "requests": requests,
        }
