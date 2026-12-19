"""Stable (firm, position) keys. All cash ledgers are integer cents."""
from collections import defaultdict
from dataclasses import dataclass

from .law import SPEC, employer, money, person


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


def preference(law, stats, old, pay, lost, weeks, reservation):
    """Return desired weekly hours given the net gains over non-work."""
    def net(w):
        gross = money(w, weeks)
        return gross - round(SPEC["base_tax"] * gross) + person(law, stats, old, w, lost, weeks)
    full, half, idle = net(pay), net(pay / 2), net(0)
    cost = money(reservation, weeks)
    if max(full - cost, half - cost * 0.6) <= idle:
        return 0
    return 20 if half - cost * 0.6 > full - cost else 40


def clearing(slots, people, law, stats, weeks=1, disable=False):
    """Batch offers by occupation, match in stable order, then settle actual claims."""
    jobs = {s.key: s for s in slots}
    workers = {p.uid: p for p in people}
    if len(jobs) != len(slots) or len(workers) != len(people):
        raise ValueError("duplicate job or applicant")
    queue = defaultdict(list)
    for uid, p in sorted(workers.items()):
        for occupation in p.occupations:
            queue[occupation].append(uid)
    posted, claims, used, willing = [], {}, set(), set()
    for key, s in sorted(jobs.items()):
        if min(s.demand, s.capacity) <= 0:
            continue
        expense = money(s.recruiting + s.training, weeks)

        def offer(hours):
            w = s.pay * hours / 40
            subsidy = 0 if disable else employer(law, stats, w, 1, weeks)
            sales = money(s.product * hours / 40, weeks)
            return sales - money(w, weeks) - expense + subsidy

        if offer(40) <= 0:
            continue
        posted.append(key)
        for uid in queue[s.occupation]:
            p = workers[uid]
            if uid in used or p.skill < s.skill or p.previous == s.key:
                continue
            hours = preference(law, stats, p.old, s.pay, 1, weeks, p.reservation)
            if not hours:
                continue
            willing.add(uid)
            if offer(hours) <= 0:
                continue
            used.add(uid)
            claims[key] = (uid, hours)
            break
    records = []
    for key, (uid, hours) in claims.items():
        s = jobs[key]
        pay = s.pay * hours / 40
        credit = 0 if disable else employer(law, stats, pay, 1, weeks)
        records.append(dict(job=key, uid=uid, hours=hours, wages=money(pay, weeks), credit=credit))
    wages = sum(r["wages"] for r in records)
    credits = sum(r["credit"] for r in records)
    return dict(population=len(people), posted=posted, records=records, hires=len(records),
                wages=wages, credits=credits, balance=-credits, willing=sorted(willing))


def comparison(actual, control):
    common = set(map(tuple, actual["filled"])) & set(map(tuple, control["filled"]))
    net = actual["employment"] - control["employment"]
    return dict(common=sorted(common), net=net, paid=actual["credits"],
                cost_per_net=actual["credits"] / net if net > 0 else None)
