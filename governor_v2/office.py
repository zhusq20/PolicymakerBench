"""governor with one more rule: the new stage brings new providers.

In governor a provider that left the market never returned, so a law that taxed all three
out in the first year kept the region without AI for good, whatever arrived later. The best
never-amended law did exactly that on 31 of 32 development paths.

Here every provider that is closed when the new stage arrives is replaced by an entrant in
the arrival quarter. The entrant has no equipment. It brings cash equal to the book value
its slot started with, owned by the region's private investors, and builds only what the
orders it sees support. Exit after arrival is permanent as before.
"""

from dataclasses import dataclass

from env_v5 import audit as accounts
from env_v5_1.oligopoly.market import Market as Oligopoly
from env_v7.market import PURCHASE_CAP, purchase_cap
from env_v8.market import ELASTICITY, Market as Payout, responsive
from governor import office as base
from long_horizon import office as loop
from policy_interface.parametric_market import _bind

HORIZON = base.HORIZON
scenario = base.scenario
ENTRY = dict(closed=False, losses=0)


def endowments(world):
    return [p["stock"] for p in Payout.initial(world)]


def enter(providers, cash):
    for p, k in zip(providers, cash, strict=True):
        if p["closed"]:
            p.update(ENTRY, cash=p["cash"] + k, private=p["private"] + k)


@dataclass(frozen=True)
class Market(Payout):
    arrival: int = 0  # quarter in which entrants replace closed providers. 0 for never

    def audit(self, w, r):
        """The sealed ledger. Its two carry checks are replaced for entrants in the arrival quarter."""
        rows = r["rows"]
        rates = {row["q"]: row["payout"]["providers"] for row in rows}
        entrants = set()
        if 1 < self.arrival <= len(rows):
            before = rows[self.arrival - 2]["ai"]
            now = rows[self.arrival - 1]["ai"]
            cash = endowments(w)
            for i, (old, a) in enumerate(zip(before["providers"], now["providers"], strict=True)):
                if old["closing"]["closed"]:
                    entrants.add(i)
                    k = cash[i]
                    expected = old["closing"] | ENTRY | dict(cash=old["closing"]["cash"] + k, private=old["closing"]["private"] + k)
                    accounts.require(a["opening"] == expected, self.arrival, i, "entry")
            total = sum(cash[i] for i in entrants)
            expected = before["closing"] | dict(cash=before["closing"]["cash"] + total, private=before["closing"]["private"] + total)
            accounts.require(now["opening"] == expected, self.arrival, "entry")

        def require(ok, *message):
            waived = entrants and message[0] == self.arrival and (
                message[1:] == ("stock carry",) or (message[-1] == "carry" and message[1] in entrants)
            )
            if not ok and not waived:
                raise ArithmeticError(message)

        check = _bind(accounts.audit_providers, require=require)

        def providers(world, row, prev, **options):
            check(dict(world, payout_rate=rates[row["q"]]), row, prev, **options)

        ledger = _bind(accounts.audit, audit_providers=providers, require=require)
        _bind(Oligopoly.audit, ledger=ledger)(self, w, r)


def govern(case, agent, *, profile="legacy", every=1, audit=True, elasticity=ELASTICITY, entry=True):
    """agent(observation) returns a law string, or None to keep the law in force."""
    inner = responsive(elasticity)
    worlds = case["worlds"]
    arrival = case["arrival"] if entry and case["arrival"] else 0
    cash = endowments(case["world"])

    def quarter(world, shock, law, stats, people, firms, providers, gov, demand, q, path, **options):
        if q == arrival:
            enter(providers, cash)
        return inner(worlds[q - 1], shock, law, stats, people, firms, providers, gov, demand, q, path, **options)

    run = _bind(loop.govern, quarter=quarter, MAIN=Market(arrival=arrival))
    with purchase_cap(PURCHASE_CAP):
        return run(case["world"], case["path"], agent, profile=profile, every=every, audit=audit)
