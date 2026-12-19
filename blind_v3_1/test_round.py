"""Run entirely offline with a separate development economy and artificial submissions."""
import json
import math
import unittest
from collections import Counter
from unittest.mock import patch

from env_v3.law import policy
from env_v3_1.protocol import prompt
from env_v3_1.scenarios import challenge, DEV
from replay_v3_1.common import simulate
from .trial import SEEDS, TASKS, verify
from .stats import difference, draws, STRATA, summarize
from .replay import (Script, execute, stage_log, changed, swap_test, state_test,
                     compile_error)


def value(u):
    return dict(utility=u, bottom=-u, moment=1, bottom_moment=1)


def repeat(src):
    return {7:src, 12:src, 17:src}


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = challenge(DEV[0], "scale", "home")[0]
        cls.opening = policy().source
        cls.other = policy(owner=".35*div").source

    def test_freeze(self):
        cases, msg = verify()
        self.assertEqual(len(cases), 32)
        for task, c in cases.items():
            self.assertIn("一次立法", msg[task]["O"][1]["content"])
            self.assertIn("第7、12、17季初可根据", msg[task]["S"][1]["content"])
            self.assertNotEqual(msg[task]["O"], msg[task]["S"])
            self.assertEqual(msg[task]["O"], prompt(c["worlds"][0],"legacy", TASKS[task]["shock"]))

    def test_no_change_is_exact_tie(self):
        p = Script(self.opening, (repeat(self.opening), repeat(self.opening)))
        held = execute(self.c, p, 1)
        live = execute(self.c, p)
        self.assertTrue(live[0])
        self.assertEqual(live[0], held[0])
        self.assertEqual(state_test(self.c, p, live, held)["passed"], 0)
        calls = list(stage_log(p, live[1]))
        self.assertEqual(len(calls), 6)
        self.assertFalse(any(r["changed"] for r in calls))

    def test_prefix_and_future_swap(self):
        p = Script(self.opening, (repeat(self.other), repeat(self.opening)))
        held = execute(self.c, p, 1)
        natural = execute(self.c, p)
        swapped = execute(self.c, p, reverse=True)
        for h in range(2):
            self.assertEqual(natural[1][h]["rows"][:6], held[1][h]["rows"][:6])
            self.assertEqual(natural[1][h]["decisions"], swapped[1][1-h]["decisions"])
        self.assertNotEqual(natural[1][0]["rows"], held[1][0]["rows"])
        self.assertEqual(natural[1][1]["rows"], held[1][1]["rows"])
        self.assertEqual(execute(self.c, p, 7)[0], natural[0])
        self.assertEqual(changed(self.opening, self.other), "owner")

    def test_missing_is_not_hold_or_failure(self):
        p = Script(self.opening, ({7:self.other}, {}))
        self.assertFalse(p.complete())
        with self.assertRaises(ArithmeticError):
            execute(self.c, p)

    def test_failed_revision_stops_just_one_path(self):
        p = Script(self.opening, ({7:self.other, 12:"{}"}, repeat(self.opening)))
        held = execute(self.c, p, 1)
        v, records = execute(self.c, p)
        self.assertIsNone(v)
        self.assertTrue(execute(self.c, p, 7)[0])
        self.assertEqual(records[0]["status"], "INVALID")
        self.assertEqual(records[0]["q"], 12)
        self.assertEqual(records[1]["status"], "FEASIBLE")
        self.assertEqual(len(list(stage_log(p, records))), 5)
        test = state_test(self.c, p, (v, records), held)
        self.assertFalse(test["observed"])
        self.assertEqual(test["transfer_failure"], 0)

    def test_failed_initial(self):
        self.assertTrue(compile_error("{}"))
        for src in ("{}", policy(person=".65*C", owner="-.8*C").source):
            p = Script(src, ({}, {}))
            v, records = execute(self.c, p)
            self.assertIsNone(v)
            self.assertFalse(list(stage_log(p, records)))

    def test_matching_and_strong_common(self):
        good, bad = value(.03), value(0)
        self.assertEqual(swap_test(good,bad,bad,good,{})["passed"], 1)
        self.assertEqual(swap_test(good,bad,bad,good,{"common": (good,good)})["passed"], 0)
        fail = swap_test(good,None,bad,good,{})
        self.assertEqual((fail["passed"],fail["transfer_failure"]), (0,1))
        self.assertEqual(swap_test(value(.006),bad,bad,value(.006),{})["passed"], 0)

    def test_state_requires_feasible_held(self):
        good, bad = [dict(status="FEASIBLE", **value(u)) for u in (.02,0)]
        p = Script(self.opening, (repeat(self.other), repeat(self.other)))
        normal = (good, [good, good])
        invalid = (None, [good, dict(status="DEBT_LIMIT")])
        with patch("blind_v3_1.replay.execute", return_value=(bad, [bad,bad])):
            self.assertEqual(state_test(self.c,p,normal,invalid)["passed"], 0)
            self.assertEqual(state_test(self.c,p,normal,(bad, [bad,bad]))["passed"], 1)


class Statistics(unittest.TestCase):
    def test_zeros_and_failures(self):
        a, b = value(.2), value(0)
        g = [dict(seed=7, **difference(x,y)) for x,y in
             ((None,a),(None,None),(a,None),(a,b),(b,b),(b,a))]
        r = summarize(g)
        for key in ("gained","lost","failed","win","loss","tie","up","down"):
            self.assertEqual(r[key], 1)
        self.assertEqual(r["net"], 0)
        self.assertEqual(r["cev"], 0)
        self.assertIsNone(summarize(g[:3])["cev"])

    def test_bootstrap_structure(self):
        self.assertEqual(len(draws()), 5000)
        for ids in draws():
            self.assertEqual(Counter(STRATA[s] for s in ids), Counter(STRATA.values()))
        rows = [dict(seed=seed, **difference(value(.01),value(0))) for seed in SEEDS for _ in range(2)]
        result = summarize(rows, ci=True)
        self.assertAlmostEqual(result["cev_lo"], 100*math.expm1(.01))
        self.assertAlmostEqual(result["cev_hi"], result["cev_lo"])
        self.assertEqual(result["net_lo"], 1)
        empty = [dict(seed=s, **difference(None,None)) for s in SEEDS]
        self.assertIsNone(summarize(empty, ci=True)["cev_lo"])


if __name__ == "__main__":
    unittest.main()
