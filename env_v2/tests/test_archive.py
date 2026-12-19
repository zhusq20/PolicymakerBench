"""Audit the stored records without using the simulator's accounting helpers."""
import csv
import gzip
import hashlib
import json
import math
import unittest
from collections import defaultdict

from env_v2.experiment import OUT, manifest, read_lock


class Archive(unittest.TestCase):
    def test_seal_and_denominators(self):
        lock = read_lock()
        self.assertEqual(manifest(OUT), json.loads((OUT / "manifest.json").read_text()))
        cases = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
        self.assertEqual([[c["kind"], c["seed"]] for c in cases], lock["assignments"])
        self.assertEqual(len({tuple(c["worlds"][0]["old"]) for c in cases}), 70)
        diagnostics = json.loads((OUT / "diagnostics.json").read_text())
        for name, rows in diagnostics["samples"].items():
            self.assertEqual([r["seed"] for r in rows], [c["seed"] for c in cases if c["kind"] == name])
            self.assertEqual(len(rows), 10)
            self.assertEqual(sum(r["passed"] for r in rows), diagnostics["summary"][name]["passed"])
        for item in lock["archive"].values():
            source = OUT.parent.parent / item["file"]
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), item["sha256"])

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
                self.assertEqual(hashlib.sha256(line.rstrip()).hexdigest(), index.pop(uid))
                previous = None
                for q, row in enumerate(rows, 1):
                    with self.subTest(path=uid, quarter=q):
                        self.assertEqual(row["q"], q)
                        groups = row["groups"]
                        families = [groups[k] for k in ("employed", "nonemployed", "investors")]
                        firms = groups["firms"]
                        budget = row["budget"]
                        self.assertEqual(sum(g["count"] for g in families), 22)
                        self.assertEqual(row["employment"] + row["failed"] + row["inactive"], 20)
                        self.assertEqual(firms["wages"], sum(g["wages"] for g in families))
                        self.assertEqual(firms["payout"], sum(g["dividend"] for g in families))
                        self.assertEqual(firms["retained"] + firms["payout"], firms["profit"])
                        self.assertEqual(sum(g["consumption"] for g in families) + budget["service"]
                                         + row["invest"] + row["exports"] + row["imports"], row["output"])
                        opening = previous["budget"]["debt"] if previous else 0
                        self.assertEqual(opening + budget["interest"] + budget["service"] +
                                         budget["spend"] + budget["paid_due"] + budget["rebate"],
                                         budget["revenue"] + budget["debt"] + budget["sale"] + budget["due"])
                        if previous:
                            old = previous["groups"]["firms"]
                            self.assertEqual(old["capital"] + old["cash"] + firms["retained"],
                                             firms["capital"] + firms["cash"])
                        d = row["counterfactual"]
                        if d is not None:
                            self.assertEqual(d["net"], row["employment"] - d["employment"])
                            self.assertEqual(d["paid"], row["credits"])
                            self.assertEqual(d["cost_per_net"], d["paid"]/d["net"] if d["net"] > 0 else None)
                            self.assertEqual({tuple(x) for x in d["common"]},
                                             set(map(tuple, row["filled"])) & set(map(tuple, d["filled"])))
                        else:
                            self.assertNotEqual(by_id[uid][0]["no_credit_status"], "FEASIBLE")
                        previous = row
                for score in by_id[uid]:
                    self.assertEqual(score["status"], rows[-1]["status"], uid)
                    if score["status"] == "FEASIBLE":
                        self.assertEqual(len(rows), 20)
                        weights = [.99**i for i in range(20)]
                        u = math.fsum(w*r["utility"] for w, r in zip(weights, rows)) / math.fsum(weights)
                        self.assertAlmostEqual(float(score["utility"]), u, places=12)
        self.assertFalse(index)
