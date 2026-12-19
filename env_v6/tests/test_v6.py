import json
import unittest

from blind_oligopoly import trial as t
from env_v3.law import InvalidLaw, Law as OldLaw, policy as old_policy
from env_v5_1.oligopoly.market import MAIN as OLD
from env_v6.law import DEBT, Law, policy
from env_v6.market import MAIN, debt_limit
from env_v6.protocol import prompt, submission
from env_v6.scenarios import tasks

META, CASES = tasks(t.SEEDS[:2])


def law(**channels):
    return json.dumps(dict(purchase="0", employer="0", person="0", owner="0.2*div") | channels)


class V6(unittest.TestCase):
    def test_old_laws_score_the_same(self):
        for k in ("R01", "F01", "R03", "F04"):
            c = CASES[k]
            for path in c["paths"]:
                a = MAIN.replay(c["worlds"][0], path, policy())
                b = OLD.replay(c["worlds"][0], path, old_policy())
                self.assertEqual((a["status"], a["utility"]), (b["status"], b["utility"]))

    def test_debt_is_the_feasibility_ratio(self):
        c = CASES["R01"]
        w = c["worlds"][0]
        r = MAIN.replay(w, c["paths"][0], Law(law(person="150")))
        for row in r["rows"]:
            b = row["budget"]
            self.assertEqual(row["published"][DEBT], (b["debt"] + b["due"]) / debt_limit(w))
        self.assertTrue(any(row["published"][DEBT] > 0 for row in r["rows"]))
        for prev, row in zip(r["rows"], r["rows"][1:]):
            self.assertEqual(row["read"], prev["published"])

    def test_a_brake_on_debt_keeps_a_law_feasible(self):
        c = CASES["R01"]
        w = c["worlds"][0]
        loose = submission(law(person="250"), w, c["paths"])
        brake = submission(law(person="250 if debt < 0.5 else 0"), w, c["paths"])
        self.assertTrue(all(p["status"] == "DEBT_LIMIT" for p in loose))
        self.assertTrue(all(p["status"] == "FEASIBLE" for p in brake))

    def test_only_v6_reads_debt(self):
        with self.assertRaises(InvalidLaw):
            OldLaw(law(person="1 if debt < 0.5 else 0"))
        with self.assertRaises(InvalidLaw):
            Law(law(person="deficit"))

    def test_high_wage_region_keeps_jobs(self):
        for k, m in META.items():
            if m["axis"] == "scale" and m["side"] == "high":
                c = CASES[k]
                self.assertEqual(c["worlds"][0]["scale"], 1250)
                for path in c["paths"]:
                    r = MAIN.replay(c["worlds"][0], path, policy())
                    self.assertGreater(r["employment"], 0)

    def test_brief_lists_debt_once(self):
        c = CASES["F01"]
        text = prompt(c["worlds"][0], "legacy", META["F01"]["shock"], sequential=True)[1]["content"]
        self.assertEqual(text.count('"debt":[0,'), 1)


if __name__ == "__main__":
    unittest.main()
