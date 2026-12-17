"""A point-in-time audit of the clauses that were executable in the preceding review."""

from roles import HERE, OLD, KEYS, text, target, ev, code
from measure import readcsv, save, perkey
from collect_verified import chain
from collections import Counter


def transaction(draft):
    r = ev.compile_rule(code(draft))
    s = ev.scalar
    return [
        100 * s.limit(r("purchase", 1000, a, b), 0, 0.5)
        for a, b in [(1, 0), (0, 0), (1, 1), (0, 1)]
    ] + [
        s.employer(r, 1000, 200, 1, 0),
        s.employer(r, 1000, 0, 0, 1),
        s.transfer(r, 1000, 1000, 0),
        s.transfer(r, 1000, 0, 1),
        s.transfer(r, 1000, 700, 1),
        s.limit(r("owner", 500), -0.8 * ev.sim.CAP, 175),
    ]


def main():
    expected = readcsv(HERE / "spot.csv")
    base = perkey(OLD / "results")
    assert {r["key"] for r in expected} == {
        k for k, r in base.items() if r["translation"] == "OK"
    }
    rows = []
    for stage, folder in [
        ("old_auto", OLD / "results/automatic"),
        ("old_review", OLD / "results"),
        ("initial", HERE / "results/initial"),
        ("final", HERE / "results"),
    ]:
        scores = perkey(folder)
        for r in expected:
            k = r["key"]
            y = scores[k]
            if y["translation"] == "OK":
                d = (
                    text(target(k, y["version"]))
                    if stage.startswith("old")
                    else chain(k, True)[int(y["step"])]["draft"]
                )
                vals = transaction(d)
            else:
                vals = [None] * 10
            for (field, value), v in zip(list(r.items())[1:], vals, strict=True):
                if not value:
                    continue
                status = (
                    "unavailable"
                    if v is None
                    else ("match" if abs(v - float(value)) <= 0.01 else "mismatch")
                )
                rows.append(
                    dict(
                        stage=stage,
                        task=KEYS[k][0],
                        model=KEYS[k][1],
                        key=k,
                        field=field,
                        expected=value,
                        actual=v,
                        status=status,
                    )
                )
        print(stage, Counter(a["status"] for a in rows if a["stage"] == stage))
    save("spot_checks.csv", rows)


if __name__ == "__main__":
    main()
