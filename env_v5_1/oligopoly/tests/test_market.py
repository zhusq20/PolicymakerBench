"""No model completions, no private answer data."""

import unittest
from copy import deepcopy

from blind_oligopoly import trial
from env_v3.law import policy
from env_v5 import engine
from env_v5_1.oligopoly.market import MAIN, Market
from env_v5_1.oligopoly.protocol import submission


class TestMarket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.messages = trial.verify()
        cls.w = cls.cases["F01"]["worlds"][0]
        cls.path = cls.cases["F01"]["paths"][0]

    def test_three_to_zero(self):
        world = dict(self.w, energy_weeks=0)
        r = MAIN.replay(world, self.path, policy(fund="1"))
        self.assertEqual(r["status"], "FEASIBLE")
        for j, row in enumerate(r["rows"], 1):
            a = row["ai"]
            self.assertIsNone(a["hhi"])
            self.assertEqual(a["revenue"], 0)
            for p in a["providers"]:
                self.assertEqual(p["exit"], j == 4)
                self.assertEqual(p["closing"]["closed"], j >= 4)
                if j > 4:
                    self.assertEqual(p["requested"], 0)
                    self.assertEqual(p["investment"], 0)
        control = Market(patience=0).replay(world, self.path, policy())
        self.assertGreater(control["rows"][-1]["ai"]["closing"]["stock"], 0)

    def test_public_loss(self):
        r = MAIN.replay(dict(self.w, finance=0.1), self.path, policy(fund="1"))
        stops = [
            a
            for row in r["rows"]
            for a in row["ai"]["providers"]
            if a["exit"] and a["opening"]["public"]
        ]
        self.assertTrue(stops)
        for a in stops:
            old, new = a["opening"], a["closing"]
            self.assertGreater(a["writeoff"], 0)
            self.assertLess(new["public"], old["public"])
            self.assertEqual(new["public"] + new["private"], new["cash"])
            self.assertEqual(a["subscription"], 0)
            self.assertEqual(new["stock"], 0)

    def test_exit_waits_for_project(self):
        w = dict(self.w, energy_weeks=0)
        ps = MAIN.initial(w)
        ps[0]["projects"] = ((6, 100, 0.03),)
        ps[0]["losses"] = 4
        terms = MAIN.terms(w, self.path[0], ps, 5, True)
        book = dict(
            requests=[0] * 3,
            deliveries=[0] * 3,
            receipts=[0] * 3,
            active_jobs=0,
            eligible_jobs=0,
        )
        a = MAIN.operate(w, ps, book, 0, terms, 15, 22)[0]["providers"][0]
        self.assertFalse(a["exit"])

    def test_competition(self):
        baseline = Market(compete=False)
        ps = MAIN.initial(self.w)
        for p in ps:
            p.update(last_fee=30000, last_load=1, offered_ticks=200)

        def prices(m):
            return [
                a["fee"] for a in m.terms(self.w, self.path[1], ps, 2, True)["offers"]
            ]

        self.assertLess(prices(MAIN)[0], prices(MAIN)[2])
        ps[2]["last_load"] = 0.2
        self.assertLess(prices(MAIN)[2], prices(baseline)[2])
        ps[2].update(last_load=1, shortage=0.5)
        self.assertGreater(prices(MAIN)[2], prices(baseline)[2])

    def test_live_history(self):
        calls = []
        law = policy()

        def revise(obs):
            calls.append(deepcopy(obs))
            return law.source

        r = MAIN.replay(dict(self.w, energy_weeks=0), self.path, law, revise=revise)
        self.assertEqual([x["quarter"] for x in calls], [7, 12, 17])
        for update in calls:
            self.assertEqual(len(update["history"]), update["quarter"] - 1)
            self.assertNotIn("paths", update)
            self.assertNotIn("utility", update["history"][0])
            for j, x in enumerate(update["history"]):
                self.assertEqual(x["capacity"], r["rows"][j]["ai"]["capacity"])
                self.assertTrue(all(a["closed"] == (j >= 3) for a in x["providers"]))
                if j >= 4:
                    self.assertTrue(all(a["price"] is None for a in x["providers"]))

    def test_audit_rejects_tampering(self):
        w = dict(self.w, energy_weeks=0)
        r = engine.replay(w, self.path, policy(), provider_model=MAIN)
        MAIN.audit(w, r)
        r["rows"][3]["ai"]["providers"][0]["writeoff"] += 1
        with self.assertRaises(ArithmeticError):
            MAIN.audit(w, r)

    def test_protocol(self):
        self.assertEqual(len(self.cases), 64)
        self.assertEqual(len(set(trial.JOBS)), 512)
        for t, c in self.cases.items():
            self.assertEqual(c["paths"][0][:5], c["paths"][1][:5])
            for msg in self.messages[t].values():
                text = msg[1]["content"]
                self.assertIn("0.025周", text)
                self.assertIn("4季折旧后亏损", text)
                self.assertNotIn("所需整周", text)
                self.assertNotIn(str(trial.TASKS[t]["seed"]), text)
        self.assertEqual(
            [r["status"] for r in submission("{}", self.w, self.cases["F01"]["paths"])],
            ["INVALID", "INVALID"],
        )


if __name__ == "__main__":
    unittest.main()
