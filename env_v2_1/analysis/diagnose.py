"""Read-only post-acceptance decompositions. Uses only the sealed c2 ledger."""

import collections
import csv
import gzip
import json
from statistics import fmean

from env_v2_1.experiment import OUT, manifest, read_lock
from env_v2_1.law import SPEC


def main():
    read_lock()
    if manifest(OUT) != json.loads((OUT / "manifest.json").read_text()):
        raise ValueError("modified outputs")
    with (OUT / "paths.csv").open() as f:
        paths = list(csv.DictReader(f))
    by_key = {
        (r["mandate"], int(r["side"]), r["role"], int(r["future"])): r["id"]
        for r in paths
        if (r["mandate"].startswith("vacancies-") and r["role"] in ("P", "Q"))
        or (r["mandate"].startswith("technology-") and r["role"] in ("auto", "constant", "frozen"))
    }
    wanted = set(by_key.values())
    net = collections.Counter()
    records = {}
    with gzip.open(OUT / "ledger.jsonl.gz") as stream:
        for line in stream:
            item = json.loads(line)
            if item["id"] in wanted:
                records[item["id"]] = item["rows"]
            for row in item["rows"]:
                cf = row["counterfactual"]
                net[
                    "missing"
                    if cf is None
                    else "positive"
                    if cf["net"] > 0
                    else "negative"
                    if cf["net"] < 0
                    else "zero"
                ] += 1

    def matched(prefix, side, role, control, future):
        for (task, i, k, j), uid in by_key.items():
            if task.startswith(prefix) and i == side and k == role and j == future:
                yield (records[uid], records[by_key[task, side, control, future]])

    vacancy = {}
    for side in [0, 1]:
        pairs = [
            (x, y)
            for future in [0, 1]
            for a, b in matched("vacancies-", side, "P", "Q", future)
            for x, y in zip(a, b, strict=True)
        ]
        vacancy[side] = {
            "quarters": len(pairs),
            "changed": {
                k: sum(a[k] != b[k] for a, b in pairs)
                for k in ("employment", "filled", "net_output", "machines", "assisted", "courses")
            },
        }
    tech = {}
    for future in [0, 1]:
        for control in ("constant", "frozen"):
            changes = []
            for a, b in matched("technology-", 0, "auto", control, future):
                weights = [SPEC["discount"] ** q for q in range(20)]

                def diff(name):
                    return sum(
                        w * (x[name] - y[name]) for x, y, w in zip(a, b, weights, strict=True)
                    ) / sum(weights)

                gap = diff("utility")
                noncash = (
                    SPEC["leisure"] * (-diff("employment") + 0.5 * diff("part_time"))
                    - SPEC["unemployment"] * diff("failed")
                ) / 22
                changes.append(
                    dict(
                        utility=gap,
                        bottom=diff("bottom"),
                        leisure_and_unemployment=noncash,
                        log_consumption_and_switch=gap - noncash,
                        employment=fmean(x["employment"] - y["employment"] for x, y in zip(a, b)),
                        output_cents=fmean(x["net_output"] - y["net_output"] for x, y in zip(a, b)),
                        rentals_cents=fmean(x["rentals"] - y["rentals"] for x, y in zip(a, b)),
                    )
                )
            tech[f"{future}/auto_minus_{control}"] = {
                k: fmean(c[k] for c in changes) for k in changes[0]
            }
    print(json.dumps(dict(net=net, vacancy=vacancy, technology=tech), indent=2))


if __name__ == "__main__":
    main()
