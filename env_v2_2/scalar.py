"""Separate reference: explicit half/full contracts, synchronous proposal rounds."""

from .law import SPEC, C


def audit(slots, people, law, stats, weeks=1):
    scale = weeks * 100
    menus = {p.uid: [] for p in people}
    bids = {}

    def contract(s, f):
        options = []
        for assisted in range(1 + int(s.tool > 0)):
            w = (s.pay + assisted * s.bonus) * f
            tool = s.tool * f * assisted
            extra = law.call(
                "employer",
                stats,
                w,
                tool,
                assisted * s.software,
                1,
                0,
                int(assisted and s.first),
            )
            credit = round(
                scale * min(0.15 * min(w, C) + 0.8 * min(w, tool), max(0, extra))
            )
            inputs = round(scale * (s.recruiting + s.training))
            if assisted:
                rent = round(tool * scale)
                fee = law.call("purchase", stats, s.base, s.software, 1)
                inputs += rent + round(rent * min(0.5, max(0, fee)))
            sales = round(scale * ((s.assisted if assisted else s.product) * f))
            options.append((sales - inputs + credit - round(w * scale), credit, w))
        return max(options, key=lambda t: t[0])

    for s in slots:
        if s.capacity <= 0 or s.demand <= 0 or contract(s, 1)[0] <= 0:
            continue
        key = s.firm, s.position
        for p in people:
            if (
                p.previous == key
                or s.occupation not in p.occupations
                or s.skill > p.skill
            ):
                continue
            choices = []
            for f, cost in [(0, 0), (1, 1), (0.5, 0.6)]:
                w = contract(s, f)[2] if f else 0
                transfer = law.call("person", stats, p.old, w, 1)
                transfer = min(max(transfer, -0.35 * w), C * (0.8 if w else 0.65))
                gross = round(scale * w)
                choices.append(
                    (
                        gross
                        - round(gross * SPEC["base_tax"])
                        + round(scale * transfer)
                        - cost * round(scale * p.reservation),
                        f,
                    )
                )
            utility, fraction = max(choices, key=lambda t: t[0])
            margin, grant, wage = contract(s, fraction)
            if fraction and margin > 0:
                menus[p.uid].append((choices[0][0] - utility, key))
                bids[key, p.uid] = (
                    margin,
                    p.occupations[0] == s.occupation,
                    p.skill,
                    p.duration,
                    -p.uid,
                    round(scale * wage),
                    grant,
                )
    held = {}
    while True:
        proposals = {}
        for uid, choices in menus.items():
            if choices and uid not in held.values():
                best = min(choices)
                choices.remove(best)
                proposals.setdefault(best[1], []).append(uid)
        if not proposals:
            break
        for key, ids in proposals.items():
            if key in held:
                ids.append(held[key])
            held[key] = max(ids, key=lambda uid: bids[key, uid])
    grants = sum(bids[item][-1] for item in held.items())
    return dict(
        population=len(people),
        hires=len(held),
        wages=sum(bids[k][-2] for k in held.items()),
        credits=grants,
        balance=-grants,
        filled=[(*k, i) for k, i in sorted(held.items())],
    )
