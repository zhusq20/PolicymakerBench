"""Technology choice, hiring and training. Private forecasts never enter a policy call."""

from .law import SPEC, limit, money
from env_v2_2.market import Applicant, Slot, clearing, preference, quote

W = SPEC["weeks"]


def course_payment(law, stats, tuition, trace=None):
    x = law.call("employer", stats, 0, 0, 0, 0, tuition, 0, trace=trace)
    return money(limit(x, 0, 0.8 * tuition), W)


def machine(slot, state, setting, fee, law, stats, late=False):
    """The provider's domestic invoice cancels on consolidation."""
    weeks = W - 3 if late else W
    invoice = money(fee, weeks)
    rate = limit(law.call("purchase", stats, slot.base, slot.software, 0), 0, 0.5)
    levy = round(invoice * rate)
    sales = money(
        slot.product * (1 + setting["robot_gain"] + state["experience"]), weeks
    )
    return dict(
        sales=sales,
        wages=0,
        imports=0,
        service_weeks=weeks,
        levy=levy,
        subsidy=0,
        invoice=invoice,
        margin=sales - invoice - levy,
        machine=True,
        assisted=False,
        gain=sales - money(slot.product, weeks),
        fallback=late,
    )


def contract(j, w, setting, state, price, tech, retained, share=0, raises=True):
    # A posted wage can rise after failed searches. An accepted premium lasts for the job.
    premium = state["premium"] if retained else min(0.18, 0.045 * state["age"])
    pay = round(w * (1 + premium), 2) if raises else w
    product = round(
        w * setting["productivity"] + 0.08 * state["capital"] / (100 * W), 2
    )
    assisted = round(product * (1 + setting["assist_gain"] + state["experience"]), 2)
    tool = (
        round(w * setting["tool_cost"] * setting["difficulty"] * price, 2)
        if tech
        else 0
    )
    return Slot(
        j,
        0,
        j % 5,
        setting["skill"],
        pay,
        product,
        round(setting["cost"] * w, 2),
        round(0.04 * w, 2),
        assisted=assisted,
        tool=tool,
        software=setting["software"],
        base=w,
        bonus=round(share * max(0, assisted - product - tool), 2) if tech else 0,
        first=not state.get("ever_assisted", False),
    )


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
    capacity,
):
    """Commit to a machine or try a staffed contract, then clear and settle once."""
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
        slots[j] = s
        retained = quote(s, law, stats, W, 40, False, disable) if incumbent else None
        hours = (
            preference(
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
        if technology and setting["threshold"] < world["coverage"]:
            eligible_jobs.add(j)
            auto = machine(s, state, setting, world["fee"], law, stats)
            expected = paid["margin"]
            if not hours:
                # Belief based only on past unfilled attempts, including a shorter fallback lease.
                prob = 1 / (1 + 0.5 * state["age"])
                expected = (
                    prob * expected
                    + (1 - prob)
                    * max(0, auto["margin"])
                    * (W - 3)
                    / W
                    * world["fallback"]
                )
            if auto["margin"] > max(0, expected):
                bids[j] = (auto["margin"] - max(0, expected), auto)

    # Full contracts have priority. Unsuccessful firms can still try to hire.
    left = capacity
    for j in sorted(bids, key=lambda j: (-bids[j][0], j)):
        if left < W:
            break
        outcomes[j] = bids[j][1]
        left -= W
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
    requested = W * len(bids)
    emergency = {}
    if world["fallback"]:
        for j in unfilled:
            if j not in eligible_jobs:
                continue
            late = machine(slots[j], firms[j], world["firms"][j], world["fee"],
                           law, stats, late=True)
            if late["margin"] > 0:
                emergency[j] = late
                if j not in bids:
                    requested += W - 3
        for j in sorted(emergency, key=lambda j: (-emergency[j]["margin"], j)):
            if left < W - 3:
                break
            outcomes[j] = emergency[j]
            left -= W - 3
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
    for uid, (j, h, hired) in assigned.items():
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
    for uid, (j, tuition, grant) in classes.items():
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
        unfilled=unfilled, courses=classes, grants=sum(x[2] for x in classes.values()),
        capacity=capacity, used_weeks=capacity-left, requested=requested,
        eligible_jobs=len(eligible_jobs), active_jobs=len(slots),
    )
    return market, outcomes, assigned, slots


def idle():
    return dict(
        sales=0,
        imports=0,
        wages=0,
        subsidy=0,
        levy=0,
        machine=False,
        assisted=False,
        invoice=0,
        margin=0,
        gain=0,
        fallback=False,
    )
