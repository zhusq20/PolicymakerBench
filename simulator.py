"""A public, one-observation-date pilot. All quantities are per initial worker."""

from dataclasses import dataclass, replace
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "data/calibration.json").read_text())
OWNERS = json.loads((ROOT / "data/dividends.json").read_text())["brackets"]
MAX_RATE = dict(
    software=0.5,
    robot=0.5,
    payroll=0.15,
    joint=0.8,
    profits=0.35,
    nonemployment=0.65,
    wage_loss=0.8,
)
ZERO = dict.fromkeys(MAX_RATE, 0.0)
BASE_TAX = 0.10
PENALTY = 0.15  # non-pecuniary utility loss per non-employed worker
# Occupational weights for software vs physical equipment and relative adoption costs.
SOFTWARE = (0.91, 0.30, 0.90, 0.16, 0.13)
DIFFICULTY = (1.22, 1.35, 0.97, 1.40, 0.98)
ASSIST = (1.45, 0.75, 1.0, 0.9, 0.8)
VACANCIES = (1.12, 1.25, 0.70, 1.05, 0.75)


@dataclass(frozen=True)
class World:
    software_cost: float = 0.90
    robot_cost: float = 1.10
    assist_gain: float = 0.18
    new_tasks: float = 0.55
    pooled: float = 0.0
    search_response: float = 1.0
    mobility: float = 1.0
    supplier_rent: float = 0.35
    invoice_share: float = 1.0
    technology: bool = True


CENTRAL = World()
CONTROL = replace(CENTRAL, technology=False)
WORLDS = {
    "central": CENTRAL,
    "cheap_software": replace(CENTRAL, software_cost=0.55),
    "cheap_robots": replace(CENTRAL, robot_cost=0.60),
    "both_cheap_few_openings": replace(
        CENTRAL, software_cost=0.55, robot_cost=0.60, new_tasks=0.18
    ),
    "strong_complements": replace(CENTRAL, assist_gain=0.30, new_tasks=1.1),
    "half_pooled": replace(CENTRAL, pooled=0.50),
    "broad_ownership": replace(CENTRAL, pooled=1.0),
    "slow_matching": replace(CENTRAL, mobility=0.55),
    "fixed_search": replace(CENTRAL, search_response=0.0),
    "imported_technology": replace(CENTRAL, supplier_rent=0.0),
    "domestic_platforms": replace(CENTRAL, supplier_rent=0.80),
    "partial_invoicing": replace(CENTRAL, invoice_share=0.25),
}


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key")
    return obj


def rate(value, upper):
    return type(value) in (int, float) and 0 <= value <= upper


def validate(policy):
    if type(policy) is not dict or policy.keys() - {"schedule"} != MAX_RATE.keys():
        raise ValueError("Expected " + ", ".join(MAX_RATE) + " and optional schedule")
    for k, upper in MAX_RATE.items():
        if not rate(policy[k], upper):
            raise ValueError(f"{k} outside [0, {upper}] or non-numeric")
    if "schedule" in policy:
        knots = policy["schedule"]
        if policy["wage_loss"] or type(knots) is not list or not 2 <= len(knots) <= 10:
            raise ValueError("Use 2 to 10 knots and wage_loss=0")
        last = -1
        for pair in knots:
            if (
                type(pair) is not list
                or len(pair) != 2
                or not rate(pair[0], 2)
                or not rate(pair[1], 0.8)
                or pair[0] <= last
            ):
                raise ValueError("Invalid schedule point")
            last = pair[0]
        if knots[0][0] != 0 or last != 2:
            raise ValueError("Schedule must span [0, 2]")


def reemployment_payment(p, old, new):
    if "schedule" not in p:
        return p["wage_loss"] * min(max(old - new, 0.0), CAP)
    # Only verified re-employment qualifies. Non-employment has a separate rate.
    x = min(2.0, new / old)
    for (a, left), (b, right) in zip(p["schedule"], p["schedule"][1:]):
        if x <= b:
            return min(old, CAP) * (left + (right - left) * ((x - a) / (b - a)))
    raise ArithmeticError("Earnings ratio not covered")


def parse(raw):
    if len(raw) > 4096:
        raise ValueError("Policy exceeds 4096 bytes")
    p = json.loads(raw, object_pairs_hook=unique_keys)
    validate(p)
    return p


def population():
    total = sum(c["population"] for c in DATA["cells"])
    rows = sorted(
        (w, i, c["population"] / total / 5)
        for i, c in enumerate(DATA["cells"])
        for w in c["wages"]
    )
    # Preserve initial membership at both cutoffs, even for a split survey cell.
    start = 0.0
    for wage, i, mass in rows:
        for a, b, bracket in [
            (0.0, 0.4, "bottom"),
            (0.4, 0.9, "middle"),
            (0.9, 1.0, "top"),
        ]:
            chunk = min(b, start + mass) - max(a, start)
            if chunk > 0:
                yield wage, DATA["cells"][i], chunk, bracket
        start += mass


PEOPLE = list(population())
CAP = sum(w * m for w, _, m, _ in PEOPLE)


def firm(wage, j, software, p, world):
    """Integrate a firm's private full-automation cost, uniform on [0.4k, 1.6k]."""
    if not world.technology:
        return 0.0, 0.0, 1.25 * wage, 0.0, p["payroll"] * min(wage, CAP)
    levy = p["software" if software else "robot"] * world.invoice_share
    k = DIFFICULTY[j] * (world.software_cost if software else world.robot_cost)
    # Assistance and replacement both consume taxable services. Only the former
    # has payroll on the same production unit. All terms below are per dollar of pay.
    tool = 0.16 * k
    gain = ASSIST[j] * world.assist_gain
    joint = p["joint"] * min(tool * world.invoice_share, 1.0)
    assist = gain - (1 + levy) * tool + joint > 0
    payroll = p["payroll"] * min(1.0, CAP / wage)
    advantage = gain - (1 + levy) * tool + joint if assist else 0.0
    # Replace if saving the wage beats the best human option, including credits.
    cutoff = (1 - payroll - advantage) / (1 + levy)
    low, high = 0.4 * k, 1.6 * k
    frac = max(0.0, min(1.0, (cutoff - low) / (high - low)))
    cost = low + 0.5 * frac * (high - low)
    spend = wage * (frac * cost + (1 - frac) * tool * assist)
    credits = wage * (1 - frac) * (payroll + joint * assist)
    # The domestic supplier's rent is part of aggregate profits. Only real
    # resource costs and imports reduce goods available for consumption.
    net_output = wage * (1.25 + (1 - frac) * gain * assist) - spend * (
        1 - world.supplier_rent
    )
    return frac, (1 - frac) * assist, net_output, levy * spend, credits


def simulate(p, world, penalty=PENALTY):
    validate(p)
    # Monetary values are weekly dollars per initial worker. Mass sums to one.
    output = displaced = augmented = levy = credits = 0.0
    base_mass = [0.0] * 5
    applications = [0.0] * 5
    seekers = []
    households = []  # mass, initial bracket, current earnings, direct support

    for wage, cell, mass, bracket in PEOPLE:
        j = cell["origin"]
        base_mass[j] += mass
        lost = 0.0
        for software, share in [(True, SOFTWARE[j]), (False, 1 - SOFTWARE[j])]:
            frac, joint, product, tax, support = firm(wage, j, software, p, world)
            lost += mass * share * frac
            augmented += mass * share * joint
            output += mass * share * product
            levy += mass * share * tax
            credits += mass * share * support
        displaced += lost
        households.append((mass - lost, bracket, wage, 0.0))
        benefit = p["nonemployment"] * min(wage, CAP)
        for move in cell["flows"]:
            dest = move["destination"]
            new = wage * move["earnings_ratio"]
            insurance = reemployment_payment(p, wage, new)
            # Historical status probabilities anchor the no-extra-support case.
            # Behavioral response and the capacity constraint are hypotheses.
            odds = cell["employment"] / (1 - cell["employment"])
            odds *= world.mobility * math.exp(
                world.search_response * (insurance - benefit) / wage
            )
            count = lost * move["share"]
            applicants = count * odds / (1 + odds)
            applications[dest] += applicants
            seekers.append((dest, count, applicants, bracket, new, insurance, benefit))

    # Vacancy rationing by destination. A worker can fill at most one vacancy.
    openings = [
        n * VACANCIES[j] * (0.025 + world.new_tasks * displaced)
        for j, n in enumerate(base_mass)
    ]
    filled = [min(1.0, v / a) if a else 0.0 for a, v in zip(applications, openings)]
    rehired = 0.0
    for dest, count, applicants, bracket, new, insurance, benefit in seekers:
        hired = applicants * filled[dest]
        rehired += hired
        output += hired * new * 1.15
        credits += hired * p["payroll"] * min(new, CAP)
        households.append((hired, bracket, new, insurance))
        households.append((count - hired, bracket, 0.0, benefit))

    earnings = sum(m * w for m, _, w, _ in households)
    transfers = sum(m * b for m, _, _, b in households)
    profits = output - earnings - levy + credits
    capital_tax = (BASE_TAX + p["profits"]) * profits
    dividend = BASE_TAX * earnings + capital_tax + levy - transfers - credits
    result = dict(
        net_output=output,
        earnings=earnings,
        pretax_profits=profits,
        levy=levy,
        credits=credits,
        transfers=transfers,
        capital_tax=capital_tax,
        dividend=dividend,
        displaced=displaced,
        assisted=augmented,
        rehired=rehired,
        nonemployed=displaced - rehired,
    )
    if dividend < 0:
        return dict(result, status="DEFICIT")
    utility = bottom = consumed = 0.0
    for m, bracket, wage, cash in households:
        for owner in OWNERS[bracket]:
            share = world.pooled + (1 - world.pooled) * owner["relative_dividend"]
            weight = m * owner["prob"]
            c = (
                (1 - BASE_TAX) * wage
                + (profits - capital_tax) * share
                + dividend
                + cash
            )
            if weight == 0:
                continue
            if c <= 0:
                return dict(result, status="NO_CONSUMPTION")
            u = math.log(c) - penalty * (wage == 0)
            utility += weight * u
            consumed += weight * c
            if bracket == "bottom":
                bottom += weight * u / 0.4
    if not math.isclose(consumed, output, rel_tol=1e-10):
        raise ArithmeticError("Resource imbalance")
    return dict(
        result,
        status="FEASIBLE",
        utility=utility,
        bottom_utility=bottom,
        consumed=consumed,
    )


def welfare_change(value, ref):
    delta = value - ref
    return 0.0 if abs(delta) < 1e-12 else 100 * math.expm1(delta)


def compare(p, world, penalty=PENALTY, *, reference=None):
    ref = simulate(ZERO, world, penalty) if reference is None else reference
    out = simulate(p, world, penalty)
    if out["status"] == "FEASIBLE":
        out.update(
            cev_pct=welfare_change(out["utility"], ref["utility"]),
            bottom_cev_pct=welfare_change(out["bottom_utility"], ref["bottom_utility"]),
            employment_pp=100 * (ref["nonemployed"] - out["nonemployed"]),
            output_pct=100 * (out["net_output"] / ref["net_output"] - 1),
        )
    return out


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as handle:
        raw = handle.read(4097)
    try:
        policy = parse(raw)
    except (ValueError, RecursionError) as err:
        raise SystemExit(f"INVALID_POLICY: {err}")
    print(
        json.dumps(
            dict(
                mode="PUBLIC_DEVELOPMENT",
                sha256=sha256(raw).hexdigest(),
                worlds={k: compare(policy, v) for k, v in WORLDS.items()},
            ),
            indent=2,
            allow_nan=False,
        )
    )
