"""Replay exported policies without using optimizer state or the registered family names."""

import argparse
import json
from contest import BASE, OUT, economy, fn, prepare, search, sim


def replay(p, w):
    if p == BASE:
        rule = fn.legacy(BASE)
    else:
        assert set(p["params"]) == set(fn.PARAMS)
        x = [p["params"][k] for k in fn.PARAMS]
        rule = search.instrument(fn.Program(p["code"], len(x)).bind(x), p["mode"])
    return economy.compare(economy.run(rule, w, True), economy.reference(w))


def test(worlds, policies):
    import csv

    with (OUT / "winners.csv").open() as fp:
        winners = list(csv.DictReader(fp))
    assert len(policies) == len(winners) * 2 == 4 * len(worlds)
    for row in winners:
        t = row["task"]
        for side in ("model", "cross"):
            p = policies[f"{row['mode']}-{t}-{side}"]
            result = replay(p, worlds[t])
            assert p == BASE or row[side] == p["family"]
            assert result["cev_pct"] == float(row[side + "_score"])
            assert result["bottom_cev_pct"] == float(row[side + "_bottom_cev_pct"])
    print(len(policies), "exported winner replays")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "policy", nargs="?", help="e.g. main-01C-model (omit to check all winners)"
    )
    parser.add_argument("--task", help="optional target for a fixed-policy replay")
    args = parser.parse_args()
    worlds = prepare()
    policies = json.loads(
        (OUT / "policies.json").read_text(), object_pairs_hook=sim.unique_keys
    )
    if args.policy:
        policy = policies[args.policy]
        result = replay(policy, worlds[args.task or args.policy.split("-")[1]])
        print(json.dumps(dict(policy=policy, result=result), indent=2))
    else:
        test(worlds, policies)
