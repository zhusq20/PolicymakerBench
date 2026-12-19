"""The v6 market with a wider range for the purchase tax.

Up to 0.5 of the invoice the tax moved no firm, so it took rent and nothing else and
every searched law set it to 0.5. Firms already compare the taxed machine with a worker.
The range now reaches the rates at which that comparison turns.
"""

from contextlib import contextmanager
from dataclasses import dataclass

import env_v2_2.market
import env_v3.engine
import env_v4.production
import env_v5.orders
from env_v6 import market as base

configure, debt_limit, TICKS = base.configure, base.debt_limit, base.TICKS
OLD_CAP = 0.5
PURCHASE_CAP = 50.0
# Every clamp on the purchase rate. The modules are sealed, so their limit() is swapped during a replay.
CLAMPS = {m: m.limit for m in (env_v2_2.market, env_v3.engine, env_v4.production, env_v5.orders)}


@contextmanager
def purchase_cap(cap):
    def wide(x, low, high):
        return max(low, min(cap if (low, high) == (0, OLD_CAP) else high, x))

    if any(m.limit is not f for m, f in CLAMPS.items()):
        raise RuntimeError("purchase cap already replaced")
    for m in CLAMPS:
        m.limit = wide
    try:
        yield
    finally:
        for m, f in CLAMPS.items():
            m.limit = f


@dataclass(frozen=True)
class Market(base.Market):
    def replay(self, world, shocks, law, **options):
        with purchase_cap(PURCHASE_CAP):
            return super().replay(world, shocks, law, **options)


MAIN = Market()
