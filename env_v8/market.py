"""The v7 market where companies pay out less of their profit when dividends are taxed more.

Up to v7 the dividend surtax moved no decision, so it was a pure transfer and every searched
law in a region with concentrated ownership set it to the cap. The payout rule is the one
already used by policy_interface.parametric_market, here under the v6 law grammar.
"""

from copy import deepcopy
from dataclasses import dataclass

from env_v3.engine import TAX, limit
from env_v3.law import C
from env_v3.production import W
from env_v5 import engine
from env_v6 import market as v6
from env_v7 import market as base
from policy_interface import parametric_market as payout
from policy_interface.parametric_market import ELASTICITY, FIRM_PAYOUT, REFERENCE

configure, debt_limit, TICKS = base.configure, base.debt_limit, base.TICKS
PURCHASE_CAP = base.PURCHASE_CAP


def burden(law, stats, people):
    """Dividend tax owed under the law as a share of dividends, before rounding to cents."""
    total = owed = 0.0
    for p in people:
        d = p["dividend"] / (100 * W)
        if d > 0:
            surtax = limit(law.call("owner", stats, d), -0.8 * C, 0.35 * d)
            owed += min(d, max(0, TAX * d + surtax))
            total += d
    return round(owed / total, 6) if total else None


def responsive(elasticity):
    def quarter(world, shock, law, stats, people, firms, providers, gov, demand, q, path, **options):
        # Price the law on the dividends an unchanged payout would deliver.
        trial = deepcopy((people, firms, providers, gov))
        engine.quarter(world, shock, law, stats, *trial, demand, q, path, **(options | dict(logging=False)))
        share = burden(law, stats, trial[0])
        factor = 1.0 if share is None else ((1 - share) / (1 - REFERENCE)) ** elasticity
        rates = dict(
            q=q,
            burden=share,
            firms=min(1.0, FIRM_PAYOUT * factor),
            providers=min(1.0, world["payout_rate"] * factor),
        )
        run = payout._bind(engine.quarter, firm_close=payout.firm_close(rates["firms"]))
        row = run(
            dict(world, payout_rate=rates["providers"]), shock, law, stats, people, firms,
            providers, gov, demand, q, path, **options,
        )
        row["payout"] = rates
        return row

    return quarter


@dataclass(frozen=True)
class Market(base.Market):
    elasticity: float = ELASTICITY

    def replay(self, world, shocks, law, **options):
        run = payout._bind(v6.Market.replay, quarter=responsive(self.elasticity))
        with base.purchase_cap(PURCHASE_CAP):
            return run(self, world, shocks, law, **options)

    def audit(self, w, r):
        """The sealed ledger audit, told which payout ratio applied in each quarter."""
        payout.audit(w, r, [row["payout"] for row in r["rows"]])


MAIN = Market()
