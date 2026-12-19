import json
import unittest

from env_v6.law import Law, policy
from env_v6.market import MAIN as OLD
from env_v7.market import CLAMPS, MAIN, OLD_CAP, PURCHASE_CAP, purchase_cap
from env_v7.protocol import prompt, submission
from mechanism_panel.scenarios import tasks

META, CASES = tasks(range(6550200, 6550206))


def law(rate):
    return Law(json.dumps(dict(purchase=f"{rate} if staff == 0 else 0", employer="0", person="0", owner="0.2*div")))


def run(market, task, rate):
    c = CASES[task]
    return [market.replay(c["worlds"][0], path, law(rate)) for path in c["paths"]]


def score(rs):
    return [(r["status"], r.get("utility")) for r in rs]


def machines(rs):
    return sum(row["machines"] for r in rs for row in r["rows"])


class V7(unittest.TestCase):
    def test_rates_inside_the_old_range_score_as_in_v6(self):
        for k in ("R05", "F06"):
            c = CASES[k]
            for path in c["paths"]:
                a = MAIN.replay(c["worlds"][0], path, policy())
                b = OLD.replay(c["worlds"][0], path, policy())
                self.assertEqual((a["status"], a["utility"]), (b["status"], b["utility"]))
            self.assertEqual(score(run(MAIN, k, OLD_CAP)), score(run(OLD, k, OLD_CAP)))

    def test_v6_still_stops_at_the_old_cap(self):
        before = score(run(OLD, "R05", 6))
        self.assertNotEqual(score(run(MAIN, "R05", 6)), before)
        self.assertEqual(score(run(OLD, "R05", 6)), before)
        self.assertEqual(before, score(run(OLD, "R05", OLD_CAP)))
        self.assertTrue(all(m.limit is f for m, f in CLAMPS.items()))

    def test_a_high_rate_moves_firms_off_machines(self):
        low, high = run(MAIN, "R05", OLD_CAP), run(MAIN, "R05", 8)
        self.assertGreater(machines(low), 0)
        self.assertEqual(machines(high), 0)
        self.assertGreater(sum(r["employment"] for r in high), sum(r["employment"] for r in low))

    def test_welfare_peaks_inside_the_new_range(self):
        for k, inside in (("R05", 5), ("F06", 20)):
            u = {x: sum(r["utility"] for r in run(MAIN, k, x)) for x in (OLD_CAP, inside, PURCHASE_CAP)}
            self.assertGreater(u[inside], u[OLD_CAP])
            self.assertGreater(u[inside], u[PURCHASE_CAP])

    def test_rates_above_the_new_cap_are_cut(self):
        self.assertEqual(score(run(MAIN, "F06", 10 * PURCHASE_CAP)), score(run(MAIN, "F06", PURCHASE_CAP)))

    def test_the_swap_is_undone_after_an_error(self):
        with self.assertRaises(ZeroDivisionError):
            with purchase_cap(PURCHASE_CAP):
                1 / 0
        self.assertTrue(all(m.limit is f for m, f in CLAMPS.items()))

    def test_brief_states_the_new_range_once(self):
        c = CASES["F06"]
        text = prompt(c["worlds"][0], "legacy", META["F06"]["shock"], sequential=True)[1]["content"]
        self.assertEqual(text.count(f"税率0至{PURCHASE_CAP:g}，"), 1)
        self.assertNotIn(f"税率0至{OLD_CAP}，", text)
        self.assertEqual(text.count('"debt":[0,'), 1)

    def test_submission_uses_the_wide_range(self):
        c = CASES["R05"]
        src = law(8).source
        self.assertEqual(score(submission(src, c["worlds"][0], c["paths"])), score(run(MAIN, "R05", 8)))


if __name__ == "__main__":
    unittest.main()
