"""Fixed-price orders, hours, and AI service contracts at task level."""

from dataclasses import dataclass, replace

from env_v2_2.market import Applicant, Slot, clearing, preference
from env_v2_2.market import quote as staff_quote
from env_v3.law import limit, money
from env_v3.production import W, contract, course_payment, idle
from env_v3_1.production import retention_hours


@dataclass(frozen=True)
class Order(Slot):
    order_cents: int = 0
    ai_week_cents: int = 0


def quote(slot, law, stats, weeks, hours, hire, disable=False):
    # Keep the signed wage schedule. Apply the same order ceiling to both modes
    # before selecting a quote, including the half-time offers used by clearing.
    ceiling = slot.order_cents / (100 * weeks * (hours / 40))
    capped = replace(
        slot, product=min(slot.product, ceiling), assisted=min(slot.assisted, ceiling)
    )
    return staff_quote(capped, law, stats, weeks, hours, hire, disable)


def machine(slot, terms, law, stats, late=False):
    window = W - 3 if late else W
    # With delayed starts only the remaining fraction of the order is available.
    order = round(slot.order_cents * window / W)
    output = slot.ai_week_cents
    weeks = min(window, (order + output - 1) // output)
    sales = min(order, weeks * output)
    invoice = terms["fee"] * weeks
    rate = limit(law.call("purchase", stats, slot.base, slot.software, 0), 0, 0.5)
    levy = round(invoice * rate)
    return {
        "sales": sales,
        "wages": 0,
        "imports": 0,
        "service_weeks": weeks,
        "levy": levy,
        "subsidy": 0,
        "invoice": invoice,
        "margin": sales - invoice - levy,
        "machine": True,
        "assisted": False,
        "gain": sales - money(slot.product, weeks),
        "fallback": late,
    }


def allocate(
    world,
    shock,
    law,
    stats,
    people,
    firms,
    orders,
    outside,
    technology,
    disable,
    final,
    record,
    terms,
):
    """Commit to a machine or try a staffed contract, then clear and settle once."""
    capacity = terms["capacity"]
    workers = people[:-2]
    prior = {p["job"]: p for p in workers if p["job"] is not None}
    wage = world["scale"] * shock["wage"]
    price = shock["price"]
    slots, pending, offers, outcomes, assigned = {}, [], {}, {}, {}
    classes = {}
    bids, alternatives = {}, {}
    eligible_jobs = set()
    for p in workers:
        if p["course"] is not None:
            occupation, level = p["course"]
            p["certified"] = tuple(sorted(set(p["certified"]) | {occupation}))
            p["skill"] = max(level, p["skill"])
            p["course"] = None

    def reserve(p):
        return outside + 0.1 * p["old"]

    for j, (setting, state) in enumerate(zip(world["firms"], firms, strict=True)):
        if j >= orders or j == shock["closure"]:
            continue
        base = round(wage * setting["relative"], 2)
        incumbent = prior.get(j)
        s = contract(
            j,
            base,
            setting,
            state,
            price,
            technology,
            incumbent is not None,
            world["wage_share"],
            world["raises"],
        )
        # Physical productivity is fixed at the reference wage, not the current pay.
        reference = round(world["reference_scale"] * setting["relative"], 2)
        unit = round(reference * setting["productivity"], 2)
        product = round(unit + 0.08 * state["capital"] / (100 * W), 2)
        assisted = round(
            product * (1 + setting["assist_gain"] + state["experience"]), 2
        )
        order = max(1, money(unit * world["demand_ratio"], W))
        gain = (
            min(assisted, order / (100 * W)) - min(product, order / (100 * W)) - s.tool
        )
        s = replace(
            s,
            product=product,
            assisted=assisted,
            bonus=round(world["wage_share"] * max(0, gain), 2) if technology else 0,
        )
        b = (1 + setting["robot_gain"] + state["experience"]) * world["productivity"]
        s = Order(
            **vars(s), order_cents=order, ai_week_cents=max(1, money(product * b, 1))
        )
        slots[j] = s
        retained = quote(s, law, stats, W, 40, False, disable) if incumbent else None
        hours = (
            retention_hours(
                law,
                stats,
                incumbent["old"],
                retained["rate"],
                incumbent["lost"],
                W,
                reserve(incumbent),
                quote(s, law, stats, W, 20, False, disable)["rate"]
                if s.bonus
                else None,
            )
            if incumbent
            else 0
        )
        paid = (
            retained
            if hours == 40
            else quote(s, law, stats, W, hours or 40, not hours, disable)
        )
        if hours and paid["margin"] <= 0:
            hours = 0
            paid = quote(s, law, stats, W, 40, True, disable)
        alternatives[j] = (incumbent, hours, paid)
        if technology and setting["threshold"] < terms["coverage"]:
            eligible_jobs.add(j)
            auto = machine(s, terms, law, stats)
            expected = paid["margin"]
            if not hours:
                # Belief based only on past unfilled attempts, including a shorter fallback lease.
                prob = 1 / (1 + 0.5 * state["age"])
                expected = (
                    prob * expected
                    + (1 - prob)
                    * max(0, machine(s, terms, law, stats, late=True)["margin"])
                    * world["fallback"]
                )
            if auto["margin"] > max(0, expected):
                bids[j] = (auto["margin"] - max(0, expected), auto)

    # Full contracts have priority. Unsuccessful firms can still try to hire.
    left = capacity
    for j in sorted(bids, key=lambda j: (-bids[j][0], j)):
        offer = bids[j][1]
        if left >= offer["service_weeks"]:
            outcomes[j] = offer
            left -= offer["service_weeks"]
    for j, (incumbent, hours, paid) in alternatives.items():
        if j in outcomes:
            continue
        s = slots[j]
        if hours:
            assigned[incumbent["uid"]] = (j, hours, False)
            outcomes[j] = paid
        else:
            pending.append(s)
            offers[s.key, 40] = paid
            offers[s.key, 20] = quote(s, law, stats, W, 20, True, disable)

    pool = []
    for p in workers:
        if p["uid"] in assigned:
            continue
        occ = p["occupation"]
        eligible = tuple(dict.fromkeys((occ, (occ + 1) % 5, *p["certified"])))
        pool.append(
            Applicant(
                p["uid"],
                eligible,
                p["skill"],
                p["old"],
                reserve(p),
                (p["job"], 0),
                p["duration"],
            )
        )
    market = clearing(pending, pool, law, stats, W, disable, offers, world["matching"])
    for r in market["records"]:
        j = r["job"][0]
        assigned[r["uid"]] = (j, r["hours"], True)
        outcomes[j] = offers[r["job"], r["hours"]]

    unfilled = [j for j, _ in market["posted"] if j not in outcomes]
    requested = sum(offer["service_weeks"] for _, offer in bids.values())
    emergency = {}
    if world["fallback"]:
        for j in unfilled:
            if j not in eligible_jobs:
                continue
            late = machine(slots[j], terms, law, stats, late=True)
            if late["margin"] > 0:
                emergency[j] = late
                if j not in bids:
                    requested += late["service_weeks"]
        for j in sorted(emergency, key=lambda j: (-emergency[j]["margin"], j)):
            offer = emergency[j]
            if left >= offer["service_weeks"]:
                outcomes[j] = offer
                left -= offer["service_weeks"]
    for j in unfilled:
        s, state = slots[j], firms[j]
        setting = world["firms"][j]
        # A firm may sponsor one unemployed worker for next quarter. No transfer on forecasts.
        if not world["training"] or final or s.key not in market["mismatch"]:
            continue
        eligible = [
            a
            for a in pool
            if a.uid not in assigned
            and a.uid not in classes
            and a.previous != s.key
            and preference(
                law,
                stats,
                a.old,
                offers[s.key, 40]["rate"],
                1,
                W,
                a.reservation,
                quote(s, law, stats, W, 20, True, disable)["rate"] if s.bonus else None,
            )
        ]
        if not eligible:
            continue
        trainee = max(eligible, key=lambda a: (a.duration, a.skill, -a.uid))
        tuition = round(s.base * setting["tuition"], 2)
        grant = course_payment(law, stats, tuition)
        cost = money(tuition, W) - grant
        expected = offers[s.key, 40]["margin"] - outcomes.get(j, {}).get("margin", 0)
        if cost < 0.8 * expected and state["cash"] * world["finance"] >= cost:
            classes[trainee.uid] = (j, tuition, grant)
            workers[trainee.uid]["course"] = (s.occupation, s.skill)
            record("course", j, grant, (tuition,))

    for j, t in outcomes.items():
        s = slots[j]
        if t["machine"] or t["assisted"]:
            record(
                "purchase",
                j,
                t["levy"],
                (s.base, s.software, int(t["assisted"]), t["invoice"]),
            )
    for j, h, hired in assigned.values():
        s = slots[j]
        t = outcomes[j]
        if not (disable and hired):
            record(
                "employer",
                j,
                t["subsidy"],
                (
                    t["rate"] * (h / 40),
                    int(hired),
                    s.tool * (h / 40) if t["assisted"] else 0,
                    s.software if t["assisted"] else 0,
                    int(t["first"]),
                ),
            )
    for j, tuition, grant in classes.values():
        t = outcomes.setdefault(j, idle())
        t["imports"] += money(tuition, W)
        t["subsidy"] += grant
        t["margin"] -= money(tuition, W) - grant
    for j, state in enumerate(firms):
        t = outcomes.get(j)
        if t and t["assisted"]:
            state["ever_assisted"] = True
        state["age"] = state["age"] + 1 if j in unfilled else 0
        state["premium"] = slots[j].pay / slots[j].base - 1 if t and t["wages"] else 0
        # Operating experience depreciates, with a bounded contribution to both modes.
        state["experience"] = min(
            0.08,
            0.9 * state["experience"]
            + (0.012 if t and (t["machine"] or t["assisted"]) else 0),
        )
    market.update(
        unfilled=unfilled,
        courses=classes,
        grants=sum(x[2] for x in classes.values()),
        capacity=capacity,
        used_weeks=capacity - left,
        requested=requested,
        eligible_jobs=len(eligible_jobs),
        active_jobs=len(slots),
    )
    return market, outcomes, assigned, slots
