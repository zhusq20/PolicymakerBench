"""Diagnostics computed after the rankings were locked. Never feed them to either agent."""

from collections import Counter
from roles import OLD, KEYS, target, text
from collect_verified import path
from measure import OUT, readcsv, perkey, save, compare


def main():
    rows = readcsv(OUT / "spot_checks.csv")
    result = []
    for stages in [
        ("old_auto", "final"),
        ("initial", "final"),
        ("old_auto", "initial", "final"),
    ]:
        samples = [
            {r["key"] for r in rows if r["stage"] == s and r["status"] != "unavailable"}
            for s in stages
        ]
        common = set.intersection(*samples)
        for s in stages:
            sel = [r for r in rows if r["stage"] == s and r["key"] in common]
            counts = Counter(r["status"] for r in sel)
            errors = {r["key"] for r in sel if r["status"] == "mismatch"}
            result.append(
                dict(
                    comparison="+".join(stages),
                    stage=s,
                    policies=len(common),
                    all_matched=len(common) - len(errors),
                    checks=len(sel),
                    match=counts["match"],
                    mismatch=counts["mismatch"],
                    mismatch_keys=" ".join(sorted(errors)),
                )
            )
    save("matched_checks.csv", result)
    old, initial, final = [perkey(p) for p in (OLD / "results", OUT / "initial", OUT)]
    issues = []
    for k, (t, m) in KEYS.items():
        if final[k]["translation"] != "UNRESOLVED":
            continue
        last = int(final[k]["step"])
        prev = text(target(k, old[k]["version"]))
        draft = text(path(k, "t", last))
        state, witness = compare(prev, draft)
        issues.append(
            dict(
                task=t,
                model=m,
                key=k,
                old_welfare=old[k]["welfare_usd"],
                initial_welfare=initial[k]["welfare_usd"],
                disposition=state,
                fields=" ".join(e["field"] for e in witness),
                last_attempt=draft,
                last_objection=text(path(k, "v", last)),
            )
        )
    save("disputes.csv", issues)
    assert [
        r["task"] for r in readcsv(OUT / "winners.csv") if r["old_review"] != r["final"]
    ] == ["L10"]
    assert all(r["initial"] == r["final"] for r in readcsv(OUT / "winners.csv"))
    assert all(r["key"] != "P43" or r["fields"] == "stay" for r in issues)
    assert (
        len(rows) == 544 * 4
        and result[:2][0]["match"] == 432
        and result[1]["match"] == 439
    )
    print("Checked matched transactions, disputed translations and winners.")


if __name__ == "__main__":
    main()
