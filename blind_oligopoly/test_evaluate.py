"""Synthetic, offline fixtures kept outside the sealed collection."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from env_v3.law import policy
from env_v5_1.oligopoly.protocol import conduct
from . import evaluate as ev
from . import trial as t


class Evaluation(unittest.TestCase):
    def test_paired(self):
        ok = dict(failure="", utility=1, bottom=2)
        fail = dict(failure="INVALID", utility=None, bottom=None)
        up = dict(ok, utility=1.1, bottom=1.9)
        a = dict(R01=ok, R02=up, R03=fail, R04=fail)
        b = dict(R01=fail, R02=ok, R03=fail, R04=ok)
        r = ev.contrast(a, b)
        self.assertEqual(
            [r[k] for k in ("common", "both_failed", "gained", "lost", "win")], [1] * 5
        )
        self.assertAlmostEqual(r["cev"], 10.5170918, places=6)
        self.assertLess(r["bottom_cev_hi"], 0)
        self.assertIsNone(ev.contrast(dict(R01=fail), dict(R01=ok))["cev"])

    def test_public_replay(self):
        cases, _ = t.verify()
        c = cases["F01"]
        valid = json.dumps(dict(law=json.loads(policy().source), note="fixture"))
        for stop in [False, True]:

            def respond(msg, stop=stop):
                if stop and '"quarter":12' in msg[1]["content"]:
                    return "{}"
                return valid

            run = conduct(
                c, "legacy", t.TASKS["F01"]["shock"], respond, sequential=True
            )
            with (
                tempfile.TemporaryDirectory() as root,
                patch.object(t, "HERE", Path(root)),
            ):
                (Path(root) / "calls").mkdir()
                for i, call in enumerate(run["calls"]):
                    h, j = divmod(i - 1, 2 if stop else 3)
                    suffix = f"-{h}-{(7, 12, 17)[j]}" if i else ""
                    t.new(
                        f"calls/F01-fixture-S{suffix}.json",
                        dict(output=call["reply"], prompt=t.digest(call["messages"])),
                    )
                result = ev.replay("F01", c, "fixture", "S")
                self.assertEqual(result, ev.score(c, run["paths"]))
                self.assertEqual(result["failure"], "INVALID" if stop else "")
                unchanged = ev.replay("F01", c, "fixture", "H")
                self.assertEqual(unchanged, ev.replay("F01", c, "current", "base"))

    def test_score_gate(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(t, "HERE", Path(root)),
            patch("sys.argv", ["evaluate", "build"]),
        ):
            with self.assertRaisesRegex(ArithmeticError, "answer seal"):
                ev.main()


if __name__ == "__main__":
    unittest.main()
