"""Independent single-period reference, including search, statutory bounds and payment."""
from .law import C, SPEC


def audit(slots, people, law, stats, weeks=1):
    n = hires = pay = grants = 0
    filled = []
    used = set()
    scale = 100 * weeks
    for p in people:
        n += 1
    for s in sorted(slots, key=lambda job: (job.firm, job.position)):
        if s.capacity <= 0 or s.demand <= 0:
            continue

        def credit(w):
            grant = law.call("employer", stats, w, 0, 0, 1)
            return round(scale * max(0, min(grant, 0.15 * C, 0.15 * w)))

        def margin(f):
            return (round(scale * (s.product * f)) + credit(s.pay * f)
                    - round(scale * (s.pay * f)) - round(scale * (s.training + s.recruiting)))

        if margin(1) <= 0:
            continue
        for p in sorted(people, key=lambda worker: worker.uid):
            if (p.uid in used or s.occupation not in p.occupations or s.skill > p.skill
                    or p.previous == (s.firm, s.position)):
                continue
            choices = []
            for f, cost in [(0, 0), (1, 1), (0.5, 0.6)]:
                w = s.pay * f
                cash = law.call("person", stats, p.old, w, 1)
                cash = min(max(cash, -0.35 * w), C * (0.8 if w else 0.65))
                gross = round(scale * w)
                choices.append((gross - round(gross * SPEC["base_tax"]) + round(scale * cash)
                                - cost * round(scale * p.reservation), f))
            fraction = max(choices, key=lambda x: x[0])[1]
            if fraction == 0 or margin(fraction) <= 0:
                continue
            hires += 1
            pay += round(scale * (s.pay * fraction))
            grants += credit(s.pay * fraction)
            used.add(p.uid)
            filled.append((s.firm, s.position, p.uid))
            break
    return dict(population=n, hires=hires, wages=pay, credits=grants, balance=-grants, filled=filled)
