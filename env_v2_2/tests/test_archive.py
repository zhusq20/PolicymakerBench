"""Audit the stored records without using the simulator's accounting helpers."""

import csv
import gzip
import hashlib
import json
import math
import unittest
from collections import defaultdict

from env_v2_2.experiment import OUT, history, manifest, read_lock


class Archive(unittest.TestCase):
    def test_seal_and_denominators(self):
        lock = read_lock()
        self.assertEqual(manifest(OUT), json.loads((OUT / "manifest.json").read_text()))
        cases = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
        self.assertEqual([[c["kind"], c["seed"]] for c in cases], lock["assignments"])
        self.assertEqual(len({tuple(c["worlds"][0]["old"]) for c in cases}), 70)
        old = json.loads((OUT.parent.parent / "env_v2/protocol/lock.json").read_text())
        protected = {seed for _, seed in old["assignments"] + history()}
        for folder in (OUT.parent, OUT.parent.parent / "env_v2"):
            seeds = json.loads((folder / "protocol/development.json").read_text())[
                "seeds"
            ]
            protected.update(seed for group in seeds.values() for seed in group)
        self.assertFalse(protected.intersection(case["seed"] for case in cases))
        for case in cases:
            self.assertEqual(case["paths"][0][:5], case["paths"][1][:5])
            self.assertNotEqual(case["paths"][0][5:], case["paths"][1][5:])
        diagnostics = json.loads((OUT / "diagnostics.json").read_text())
        for name, rows in diagnostics["samples"].items():
            self.assertEqual(
                [r["seed"] for r in rows],
                [c["seed"] for c in cases if c["kind"] == name],
            )
            self.assertEqual(len(rows), 10)
            self.assertEqual(
                sum(r["passed"] for r in rows), diagnostics["summary"][name]["passed"]
            )
        for item in lock["archive"].values():
            source = OUT.parent.parent / item["file"]
            self.assertEqual(
                hashlib.sha256(source.read_bytes()).hexdigest(), item["sha256"]
            )

    def test_each_record(self):
        index = json.loads((OUT / "ledger_index.json").read_text())
        with (OUT / "paths.csv").open() as f:
            scores = list(csv.DictReader(f))
        by_id = defaultdict(list)
        for score in scores:
            by_id[score["id"]].append(score)
        self.assertEqual(set(by_id), set(index))
        with gzip.open(OUT / "ledger.jsonl.gz") as fp:
            for line in fp:
                item = json.loads(line)
                uid, rows = item["id"], item["rows"]
                self.assertEqual(
                    hashlib.sha256(line.rstrip()).hexdigest(), index.pop(uid)
                )
                previous = None
                seen = set()
                for q, row in enumerate(rows, 1):
                    with self.subTest(path=uid, quarter=q):
                        self.assertEqual(row["q"], q)
                        groups = row["groups"]
                        families = [
                            groups[k] for k in ("employed", "nonemployed", "investors")
                        ]
                        firms = groups["firms"]
                        budget = row["budget"]
                        accounts = row["households"]
                        self.assertEqual([a["uid"] for a in accounts], list(range(22)))
                        for a in accounts:
                            income = (
                                a["wages"]
                                - a["wage_tax"]
                                + a["transfer"]
                                + a["home"]
                                + a["dividend"]
                                - a["dividend_tax"]
                                + a["paid_claim"]
                                - a["claim"]
                                + a["rebate"]
                            )
                            if (
                                a["resources"] != income
                                or a["savings"] + a["consumption"]
                                != a["opening"] + income
                                or a["consumption"]
                                != round(0.90 * income + 0.20 * a["opening"])
                                or a["settlement"]
                                != (
                                    a["equity"]
                                    + a["public_net"]
                                    + a["savings"]
                                    + a["claim"]
                                    if q == 20
                                    else 0
                                )
                                or a["first"]
                                != (a["assisted"] and a["job"] not in seen)
                            ):
                                self.fail((uid, q, a))
                            if a["assisted"]:
                                seen.add(a["job"])
                        self.assertEqual(
                            sum(p["employer_aid"] + p["course_aid"] for p in accounts),
                            firms["subsidy"],
                        )
                        self.assertEqual(
                            sum(p["rebate"] for p in accounts), budget["rebate"]
                        )
                        self.assertEqual(
                            sum(p["resources"] for p in accounts),
                            sum(
                                g["wages"]
                                + g["home"]
                                + g["dividend"]
                                + g["transfer"]
                                - g["tax"]
                                for g in families
                            )
                            + budget["rebate"]
                            + budget["paid_due"]
                            - budget["due"],
                        )
                        if "utility" in row:
                            utility = (
                                sum(
                                    math.log(
                                        (p["consumption"] + p["settlement"]) / 1300
                                    )
                                    + 0.08 * (1 - p["hours"] / 40)
                                    - 0.15 * p["searching"]
                                    - 0.06 * p["switched"]
                                    for p in accounts
                                )
                                / 22
                            )
                            self.assertAlmostEqual(utility, row["utility"], places=12)
                        self.assertEqual(sum(g["count"] for g in families), 22)
                        self.assertEqual(
                            row["employment"] + row["failed"] + row["inactive"], 20
                        )
                        self.assertEqual(
                            len(row["filled"]) + len(row["unfilled"]), row["openings"]
                        )
                        self.assertLessEqual(row["fallback"], row["machines"])
                        self.assertLessEqual(row["assisted"], row["employment"])
                        self.assertLessEqual(
                            row["employment"] + row["machines"], row["orders"]
                        )
                        self.assertLessEqual(row["rentals"], row["imports"])
                        self.assertGreaterEqual(row["tech_output"], 0)
                        self.assertEqual(
                            row["tuition_grants"],
                            sum(x[2] for x in row["courses"].values()),
                        )
                        if q == 20:
                            self.assertFalse(row["courses"])
                        if q <= 6 or by_id[uid][0]["role"] == "frozen":
                            self.assertFalse(row["changes"])
                        if by_id[uid][0]["technology"] == "False":
                            self.assertEqual(
                                row["machines"] + row["assisted"] + row["tech_output"],
                                0,
                            )
                        if previous:
                            self.assertEqual(
                                row["read"],
                                rows[min(q - 2, 4)]["published"]
                                if by_id[uid][0]["role"] == "frozen"
                                else previous["published"],
                            )
                        self.assertEqual(
                            firms["wages"], sum(g["wages"] for g in families)
                        )
                        self.assertEqual(
                            firms["payout"], sum(g["dividend"] for g in families)
                        )
                        self.assertEqual(
                            firms["retained"] + firms["payout"], firms["profit"]
                        )
                        self.assertEqual(
                            sum(g["consumption"] for g in families)
                            + budget["service"]
                            + row["invest"]
                            + row["exports"]
                            + row["imports"],
                            row["output"],
                        )
                        opening = previous["budget"]["debt"] if previous else 0
                        self.assertEqual(
                            opening
                            + budget["interest"]
                            + budget["service"]
                            + budget["spend"]
                            + budget["paid_due"]
                            + budget["rebate"],
                            budget["revenue"]
                            + budget["debt"]
                            + budget["sale"]
                            + budget["due"],
                        )
                        if previous:
                            old = previous["groups"]["firms"]
                            self.assertEqual(
                                old["capital"] + old["cash"] + firms["retained"],
                                firms["capital"] + firms["cash"],
                            )
                        d = row["counterfactual"]
                        if d is not None:
                            self.assertEqual(
                                d["net"], row["employment"] - d["employment"]
                            )
                            self.assertEqual(d["paid"], row["credits"])
                            self.assertEqual(
                                d["cost_per_net"],
                                d["paid"] / d["net"] if d["net"] > 0 else None,
                            )
                            self.assertEqual(
                                {tuple(x) for x in d["common"]},
                                set(map(tuple, row["filled"]))
                                & set(map(tuple, d["filled"])),
                            )
                        else:
                            self.assertNotEqual(
                                by_id[uid][0]["no_credit_status"], "FEASIBLE"
                            )
                        previous = row
                for score in by_id[uid]:
                    self.assertEqual(score["status"], rows[-1]["status"], uid)
                    if score["status"] == "FEASIBLE":
                        self.assertEqual(len(rows), 20)
                        weights = [0.99**i for i in range(20)]
                        u = math.fsum(
                            w * r["utility"] for w, r in zip(weights, rows)
                        ) / math.fsum(weights)
                        self.assertAlmostEqual(float(score["utility"]), u, places=12)
        self.assertFalse(index)
