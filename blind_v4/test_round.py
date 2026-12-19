"""Protocol and analysis tests. Never request any model completions."""

import json
import unittest
from math import log
from unittest.mock import patch

from env_v3.law import policy
from env_v4.protocol import conduct
from env_v4.scenarios import NEAR, SUPERINTELLIGENCE

from . import evaluate as ev
from . import trial


class Round(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.messages = trial.verify()

    def test_matched_presets(self):
        self.assertEqual(len(self.cases), 64)
        self.assertEqual(len(set(trial.JOBS)), 512)
        for t in ev.TASKS:
            r, f = (self.cases[v + t[1:]] for v in "RF")
            self.assertEqual(r["paths"], f["paths"])
            self.assertEqual(r["paths"][0][:5], r["paths"][1][:5])
            a, b = r["worlds"][0], f["worlds"][0]
            self.assertEqual(a | SUPERINTELLIGENCE | NEAR, b | SUPERINTELLIGENCE | NEAR)
            for world, settings in ((a, NEAR), (b, SUPERINTELLIGENCE)):
                self.assertEqual(world, world | settings)
            for v in "RF":
                key = v + t[1:]
                self.assertNotEqual(self.messages[key]["S"], self.messages[key]["O"])
                for msg in self.messages[key].values():
                    text = trial.encode(msg)
                    self.assertNotIn(str(ev.TASKS[t]["seed"]), text)
                    self.assertNotIn('"paths"', text)

    def test_branch_specific_revision(self):
        c = self.cases["F01"]
        law = policy().source
        seen = []

        def revise(h, q):
            seen.append((h, q))
            return "{}" if h == 0 and q == 12 else law

        score, detail = ev.replay(c, law, revision=revise)
        self.assertIsNone(score)
        self.assertEqual(detail["path0"], "INVALID")
        self.assertEqual(detail["failed_at"], 12)
        self.assertEqual(detail["path1"], "FEASIBLE")
        self.assertEqual(seen, [(0, 7), (0, 12), (1, 7), (1, 12), (1, 17)])

    def test_protocol_and_offline_agree(self):
        law = policy().source
        reply = json.dumps({"law": json.loads(law), "note": "维持现行法"})
        for t in ("R03", "F06"):
            c = self.cases[t]
            public = conduct(
                c, "legacy", trial.TASKS[t]["shock"], lambda msg: reply, sequential=True
            )
            self.assertEqual(7, len(public["calls"]))
            self.assertEqual(public["score"], ev.replay(c, law)[0])
            self.assertEqual(
                public["score"], ev.replay(c, law, revision=lambda h, q: law)[0]
            )

    def test_statistics(self):
        # Same proportional gain in economies with different levels. One failure.
        a, b = {}, {}
        for t in ev.TASKS:
            a[t] = {"utility": log(110), "bottom": log(90)}
            b[t] = {"utility": log(100), "bottom": log(100)}
        a["N01"] = None
        summary = ev.summarize(ev.paired(a, b), ci=True)
        self.assertEqual((summary["common"], summary["lost"]), (31, 1))
        self.assertAlmostEqual(summary["cev"], 10)
        self.assertAlmostEqual(summary["bottom_cev"], -10)
        self.assertAlmostEqual(summary["net"], 30 / 32)
        self.assertIsNone(ev.relative(a, b)["N01"])
        self.assertAlmostEqual(ev.relative(a, b)["N02"]["utility"], log(1.1))

    def test_offline_arms(self):
        with patch.object(ev, "source", return_value=policy().source):
            results = ev.one_case("R01", self.cases["R01"])
        self.assertEqual(len(results), 21)
        for outcome in results.values():
            self.assertEqual(outcome, results["current", "base"])


if __name__ == "__main__":
    unittest.main()
