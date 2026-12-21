"""Individual adults, multi-worker firms and fixed exogenous shock paths."""

from dataclasses import replace
import numpy as np

from governor_us_v1.calibration import FUTURES, EVENT_LEVELS
from .accounting import allocate, cents
from .config import Config, DEVELOPMENT_SEEDS


def scenario(seed, future="moderate", config=None):
    c = config or Config()
    if future not in FUTURES:
        raise ValueError("future")
    rng = np.random.default_rng(seed)
    n, f, l = c.adults, c.firms, c.workforce
    # Balanced sectors, heterogeneous firm sizes. Sum of baseline positions = workforce.
    base_positions = 1 + allocate(l - f, np.clip(rng.lognormal(0, .70, f), .25, 4))
    max_positions = np.ceil(base_positions * c.firm_position_headroom).astype(int)
    job_firm = np.repeat(np.arange(f), max_positions)
    local = np.concatenate([np.arange(k) for k in max_positions])
    sector_firm = np.arange(f) % c.sectors
    sector_factors = np.linspace(.85, 1.15, c.sectors)
    wage_firm = c.weekly_wage * sector_factors[sector_firm] * rng.uniform(.9, 1.1, f)
    req = rng.choice((1, 2, 3), len(job_firm), p=(.55, .30, .15))
    wage_job = wage_firm[job_firm] * (1 + .08 * (req - 1))
    unit_job = wage_job * rng.uniform(1.25, 1.45, len(job_firm))
    worker = np.zeros(n, dtype=bool)
    worker[rng.permutation(n)[:l]] = True
    sector = rng.integers(0, c.sectors, n)
    skill = rng.choice((1, 2, 3), n, p=(.55, .30, .15))
    job = np.full(n, -1, dtype=int)
    initial_jobs = np.flatnonzero(local < base_positions[job_firm])
    rng.shuffle(initial_jobs)
    employed = rng.permutation(np.flatnonzero(worker))[:round(l * c.initial_employment)]
    job[employed] = initial_jobs[:len(employed)]
    sector[employed] = sector_firm[job_firm[job[employed]]]
    skill[employed] = np.maximum(skill[employed], req[job[employed]])
    old = np.zeros(n)
    old[worker] = c.weekly_wage * np.clip(rng.lognormal(0, .25, l), .5, 2.5)
    old[worker] *= c.weekly_wage / np.median(old[worker])
    # Wealth owners are ordinary residents, including both workers and nonworkers.
    raw_wealth = rng.lognormal(0, 1, n) * (1 + .2 * old / c.weekly_wage)
    rich = np.zeros(n, dtype=bool)
    rich[np.argsort(raw_wealth)[-max(1, round(.1 * n)):]] = True
    ownership = np.empty(n)
    for mask, share in ((rich, c.ownership_top_decile), (~rich, 1 - c.ownership_top_decile)):
        ownership[mask] = share * raw_wealth[mask] / raw_wealth[mask].sum()
    cash = cents(c.initial_cash_floor + c.mean_equity_linked_cash * n * ownership)
    # Fixed groups use initial opportunities/wealth, never ex post policy outcomes.
    order = np.argsort(old + cash / (100 * 52 * 10), kind="stable")
    decile = np.empty(n, dtype=int)
    decile[order] = np.arange(n) * 10 // n
    productive = local < base_positions[job_firm]
    assist_gain = rng.uniform(.05, .25, len(job_firm))
    tool_weekly = wage_job * rng.uniform(.08, .15, len(job_firm))
    initially_assisted = unit_job * assist_gain * (1 - c.input_share) > tool_weekly
    # The starting demand forecast includes tools that already exist at q1.
    # Otherwise their first use would be an artificial, unannounced productivity shock.
    initial_output = np.bincount(job_firm[productive],
        weights=unit_job[productive] * (1 + initially_assisted[productive] * assist_gain[productive]) * c.weeks, minlength=f)
    world = dict(worker=worker, old=old, initial_sector=sector, initial_skill=skill,
                 initial_job=job, initial_cash=cash, ownership=ownership, rich=rich,
                 decile=decile, firm_sector=sector_firm, base_positions=base_positions,
                 max_positions=max_positions, job_firm=job_firm, local_position=local,
                 job_start=np.r_[0, np.cumsum(max_positions)[:-1]],
                 job_skill=req, job_wage=wage_job, job_output=unit_job,
                 automation_threshold=rng.random(len(job_firm)),
                 assist_gain=assist_gain, tool_weekly=tool_weekly,
                 initial_output=initial_output)
    # Separate RNG: changing the number of residents does not move macro event dates.
    shocks = np.random.default_rng(seed + 10_000_000)
    arrival = int(shocks.integers(8, 21))
    kinds = list(EVENT_LEVELS)
    shocks.shuffle(kinds)
    events = []
    for start, kind in zip((7, 15, 23, 31), kinds, strict=True):
        start += int(shocks.integers(0, 4))
        events.append(dict(kind=kind, start=start, end=start + int(shocks.integers(1, 4)) - 1,
                           value=float(shocks.choice(EVENT_LEVELS[kind]))))
    path = []
    orders = outside = 1.
    for q in range(1, c.quarters + 1):
        if q >= 6 and (q - 6) % 4 == 0:
            orders, outside = float(shocks.choice((.9, 1, 1.1))), float(shocks.choice((.8, 1, 1.2)))
        progress = np.clip((q - arrival + 1) / 8, 0, 1)
        shock = dict(orders=orders, outside=outside, energy=1., power=1., outlay=0., wage=1.,
                     productivity=1 + (FUTURES[future]["productivity"] - 1) * float(progress),
                     coverage=.30 + (FUTURES[future]["coverage"] - .30) * float(progress),
                     software=1.01 ** (max(0, q - 5) / 4),
                     hardware=1.10 ** (max(0, q - 5) / 4), grid=1.25 ** ((q - 1) / 20))
        for event in events:
            if event["start"] <= q <= event["end"]:
                shock[event["kind"]] = event["value"]
        # Temporary firm outages, not permanent closures or free-capital entry.
        shock["outages"] = np.random.default_rng(seed + 20_000_000 + q).random(f) < .01
        path.append(shock)
    return dict(seed=int(seed), future=future, config=c, world=world, path=path, events=events, arrival=arrival)


def initial(case):
    c, w = case["config"], case["world"]
    f, n, p = c.firms, c.adults, c.providers
    provider_weights = np.linspace(1.5, .75, p)
    provider_weights /= provider_weights.sum()
    capacity = c.workforce * c.initial_ai_job_share * c.weeks * provider_weights
    capital = cents(capacity * c.ai_unit_cost)
    household = dict(cash=w["initial_cash"].copy(), job=w["initial_job"].copy(),
                     skill=w["initial_skill"].copy(), sector=w["initial_sector"].copy(),
                     qualified=(1 << w["initial_sector"]).astype(int),
                     lost=(w["worker"] & (w["initial_job"] < 0)).astype(int),
                     pending_skill=np.zeros(n, dtype=int), pending_sector=np.full(n, -1, dtype=int))
    firms = dict(cash=cents(w["base_positions"] * c.weekly_wage * c.weeks * c.firm_cash_payroll_quarters),
                 capital=cents(w["base_positions"] * c.firm_capital_per_position),
                 price=np.ones(f), expected=w["initial_output"].copy(), profit=np.zeros(f, dtype=np.int64),
                 closed=np.zeros(f, dtype=bool), losses=np.zeros(f, dtype=int))
    providers = dict(cash=np.maximum(cents(capacity * c.ai_operating_per_week * 4), 1),
                     capital=capital, capacity=capacity, public_share=np.zeros(p),
                     profit=np.zeros(p, dtype=np.int64), closed=np.zeros(p, dtype=bool),
                     losses=np.zeros(p, dtype=int), load=np.full(p, .7),
                     fee=np.full(p, (c.ai_operating_per_week + c.ai_unit_cost * (c.ai_depreciation + c.ai_hurdle)) * (1 + c.ai_markup)),
                     projects=[], demand_history=[])
    return dict(households=household, firms=firms, providers=providers, debt=0,
                vacancy_age=np.zeros(len(w["job_firm"]), dtype=int),
                collaborated=np.zeros(len(w["job_firm"]), dtype=bool))


def tasks(seeds=DEVELOPMENT_SEEDS, futures=("limited", "moderate", "rapid"), config=None):
    for future in futures:
        for seed in seeds:
            yield f"{future}_{seed}", scenario(seed, future, config)


def resized(config, adults):
    return replace(config, adults=adults, firms=max(config.sectors, round(config.firms * adults / config.adults)))
