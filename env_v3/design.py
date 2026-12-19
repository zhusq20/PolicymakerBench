"""Synthetic, paired diagnostic design. All rules fixed before these seeds are run."""
from .law import policy

SEEDS = range(933100, 933132)
BASE = dict(pooled=0, ai_pooled=0)
ARMS = {
    "private": {},
    "maintain": dict(expand=False),
    "stop": dict(reinvest=False),
    "ai_shared": dict(ai_pooled=1),
    "firms_shared": dict(pooled=1),
    "both_shared": dict(pooled=1, ai_pooled=1),
    "maintain_shared": dict(pooled=1, ai_pooled=1, expand=False),
    "half_tasks": dict(coverage=.5),
    "half_shared": dict(coverage=.5, pooled=1, ai_pooled=1),
    "power_cap": dict(energy_weeks=78),
    "high_fee": dict(fee=1100),
    "worker_pool": dict(profit_share=.5),
    "fund": {},
    "adaptive": {},
    "tax": {},
    "tax_fund": {},
    "c3_auto": {},
}
LONG = ("private", "maintain", "ai_shared", "both_shared", "fund", "tax", "tax_fund")
# Non-policy arms share the c3 current law. Fund rate applies only to fiscal surplus.
RULES = {
    "fund": policy(fund=".5"),
    "adaptive": policy(fund=".5 if ai_eff > 1.4 else 0"),
    "tax": policy(owner=".35*div"),
    "tax_fund": policy(owner=".35*div", fund=".5"),
    "c3_auto": policy(".5*(1-staff)",
                      "(.15*hire*pay+.55*invoice if rent<1 else .06*hire*pay)+.8*course",
                      "300*lost if pay==0 else -.25*pay", ".35*div"),
}
CURRENT = policy()


def rules(name):
    return RULES.get(name, CURRENT)


def plan():
    return dict(seeds=list(SEEDS), long=list(LONG), arms={
        name: dict(changes=BASE | changes, source=rules(name).source)
        for name, changes in ARMS.items()
    })
