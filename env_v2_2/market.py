"""Firm quotes, deferred acceptance and settlement at realized hours."""

from collections import deque
from dataclasses import dataclass

from env_v2.market import comparison as comparison

from .law import SPEC, employer, limit, money, person


@dataclass(frozen=True)
class Slot:
    firm: int
    position: int
    occupation: int
    skill: int
    pay: float
    product: float
    recruiting: float
    training: float = 0
    demand: int = 1
    capacity: int = 1
    assisted: float = 0
    tool: float = 0
    software: int = 0
    base: float = 0
    bonus: float = 0
    first: bool = True

    @property
    def key(self):
        return self.firm, self.position


@dataclass(frozen=True)
class Applicant:
    uid: int
    occupations: tuple
    skill: int
    old: float
    reservation: float = 0
    previous: tuple | None = None
    duration: int = 0


def choice(law, stats, old, pay, lost, weeks, reservation, half_rate=None):
    def net(w):
        gross = money(w, weeks)
        return (
            gross
            - round(SPEC["base_tax"] * gross)
            + person(law, stats, old, w, lost, weeks)
        )

    cost = money(reservation, weeks)
    idle = net(0)
    full = net(pay) - cost - idle
    half = net((pay if half_rate is None else half_rate) / 2) - 0.6 * cost - idle
    if max(full, half) <= 0:
        return 0, 0
    return (40, full) if full >= half else (20, half)


def preference(*args):
    return choice(*args)[0]


def quote(slot, law, stats, weeks, hours, hire, disable=False):
    """Compare labor modes before posting. A tool is billed for the contracted hours."""
    f = hours / 40
    onboarding = money(slot.recruiting + slot.training, weeks) if hire else 0

    def mode(assist):
        rate_pay = slot.pay + (slot.bonus if assist else 0)
        w = rate_pay * f
        wages = money(w, weeks)
        tool = slot.tool * f if assist else 0
        invoice = money(tool, weeks)
        rate = (
            limit(law.call("purchase", stats, slot.base, slot.software, 1), 0, 0.5)
            if assist
            else 0
        )
        levy = round(invoice * rate)
        aid = (
            0
            if disable and hire
            else employer(
                law,
                stats,
                w,
                int(hire),
                weeks,
                invoice=tool,
                software=slot.software if assist else 0,
                first=int(assist and slot.first),
            )
        )
        sales = money((slot.assisted if assist else slot.product) * f, weeks)
        margin = sales + aid - wages - onboarding - invoice - levy
        return dict(
            rate=rate_pay,
            first=bool(assist and slot.first),
            sales=sales,
            wages=wages,
            imports=onboarding + invoice,
            levy=levy,
            subsidy=aid,
            invoice=invoice,
            margin=margin,
            assisted=assist,
            machine=False,
            gain=sales - money(slot.product * f, weeks),
            fallback=False,
        )

    plain = mode(False)
    if not slot.tool:
        return plain
    aid = mode(True)
    return aid if aid["margin"] > plain["margin"] else plain


def clearing(
    slots, people, law, stats, weeks=1, disable=False, quotes=None, matching=True
):
    jobs = {s.key: s for s in slots}
    workers = {p.uid: p for p in people}
    if len(jobs) != len(slots) or len(workers) != len(people):
        raise ValueError("duplicate job or applicant")
    offers = {} if quotes is None else quotes

    def offer(s, hours):
        if (s.key, hours) not in offers:
            offers[s.key, hours] = quote(s, law, stats, weeks, hours, True, disable)
        return offers[s.key, hours]

    posted = [
        key
        for key, s in sorted(jobs.items())
        if min(s.demand, s.capacity) > 0 and offer(s, 40)["margin"] > 0
    ]
    qualified, willing, bids, menus = set(), set(), {}, {}
    for uid, p in sorted(workers.items()):
        options = []
        for key in posted:
            s = jobs[key]
            if (
                p.previous == key
                or s.occupation not in p.occupations
                or p.skill < s.skill
            ):
                continue
            qualified.add(key)
            full = offer(s, 40)["rate"]
            half = offer(s, 20)["rate"] if s.bonus else full
            hours, surplus = choice(
                law, stats, p.old, full, 1, weeks, p.reservation, half
            )
            if hours:
                willing.add(uid)
                margin = offer(s, hours)["margin"]
                if margin > 0:
                    options.append((-surplus, key))
                    bids[key, uid] = (
                        margin,
                        p.occupations[0] == s.occupation,
                        p.skill,
                        p.duration,
                        -uid,
                        hours,
                    )
        menus[uid] = [key for _, key in sorted(options, reverse=True)]
    # Worker-proposing deferred acceptance. Each admissible pair is considered at most once.
    queue = deque(menus) if matching else deque()
    held = {}
    while queue:
        uid = queue.popleft()
        if not menus[uid]:
            continue
        key = menus[uid].pop()
        other = held.get(key)
        if other is None or bids[key, uid] > bids[key, other]:
            held[key] = uid
            if other is not None:
                queue.append(other)
        else:
            queue.append(uid)
    if not matching:
        # Stable job/worker order, same admissible bids, no preference ranking.
        held = {}
        taken = set()
        for key in posted:
            for uid in sorted(workers):
                if uid not in taken and (key, uid) in bids:
                    held[key] = uid
                    taken.add(uid)
                    break
    records = []
    for key, uid in sorted(held.items()):
        hours = bids[key, uid][-1]
        t = offer(jobs[key], hours)
        records.append(
            dict(job=key, uid=uid, hours=hours, wages=t["wages"], credit=t["subsidy"])
        )
    credits = sum(r["credit"] for r in records)
    return dict(
        population=len(people),
        posted=posted,
        records=records,
        hires=len(records),
        wages=sum(r["wages"] for r in records),
        credits=credits,
        balance=-credits,
        willing=sorted(willing),
        mismatch=sorted(set(posted) - qualified),
    )
