import json
import unittest
from copy import deepcopy

from env_v3.law import Law, policy
from env_v4.scenarios import NEAR, SUPERINTELLIGENCE, generate
from env_v5.protocol import encode
from env_v5_1.granularity.model import replay
from market_structure import v4, v51
from market_structure.experiment import ARMS, verify_v4
from market_structure.protocol import conduct, prompt


class Markets(unittest.TestCase):
    def setUp(self):
        self.c = generate("technology", 5900117, pooled=0, ai_pooled=0, **NEAR)
        self.w = self.c["worlds"][0]
        self.path = self.c["paths"][1]

    def test_bridges(self):
        law = policy(fund=".5", purchase=".2", owner=".3*div")
        r = ARMS["v4_week"].replay(self.w, self.path, law)
        verify_v4(self.w, self.path, r, law)
        self.assertEqual(
            v51.replay(self.w, self.path, law), replay(self.w, self.path, law, 40)
        )

    def test_resolution_and_identity(self):
        before = deepcopy(self.c)
        for model, n in ((v4, 1), (v51, 3)):
            r = model.replay(self.w, self.path, policy(), detail=True)
            self.assertEqual(r["status"], "FEASIBLE")
            self.assertTrue(
                any(j["weeks"] % 1 for x in r["rows"] for j in x["order_book"])
            )
            for x in r["rows"]:
                a = x["ai"]
                self.assertEqual(n, len(a["providers"]))
                self.assertLessEqual(a["used"], a["capacity"] + 1e-9)
                self.assertAlmostEqual(a["energy_used"], a["per_week"] * a["used"])
                self.assertAlmostEqual(
                    sum(f["service_weeks"] for f in x["firms"]), a["used"]
                )
                self.assertAlmostEqual(a["revenue"], a["fee"] * a["used"])
                for j in x["order_book"]:
                    self.assertAlmostEqual(j["weeks"] * 40, round(j["weeks"] * 40))
                    self.assertAlmostEqual(sum(j["mix"]), j["weeks"])
                    if j["machine"]:
                        self.assertEqual(x["firms"][j["firm"]]["mix"], j["mix"])
        self.assertEqual(self.c, before)

    def test_controlled_rules(self):
        runs = {
            k: ARMS[k].replay(self.w, self.path, policy())["rows"]
            for k in ("solo", "independent", "v51")
        }
        for x, y in zip(runs["solo"], runs["independent"], strict=True):
            p = x["ai"]["providers"][0]
            self.assertIn("signals", p)
            self.assertEqual([p["fee"]] * 3, [q["fee"] for q in y["ai"]["providers"]])
        self.assertTrue(any(r["ai"]["price_cv"] > 0 for r in runs["v51"]))

    def test_sequential_history(self):
        law = Law(encode(json.loads(policy().source)))
        for model in (v4, v51):
            calls = []

            def revise(update, calls=calls):
                calls.append(update)
                return law.source

            r = model.replay(self.w, self.path, law, revise=revise)
            self.assertEqual([u["quarter"] for u in calls], [7, 12, 17])
            for u in calls:
                for h, x in zip(u["history"], r["rows"]):
                    self.assertEqual(h["capacity"], x["ai"]["capacity"])
                    self.assertEqual(
                        [p["used"] for p in h["providers"]],
                        [p["used"] for p in x["ai"]["providers"]],
                    )
            messages = prompt(model, self.w, "legacy", update=calls[0], sequential=True)
            self.assertIn("0.025周", messages[1]["content"])
            self.assertNotIn("所需整周", messages[1]["content"])
            self.assertNotIn("signals", messages[1]["content"])

            def respond(messages):
                return json.dumps({"law": json.loads(policy().source), "note": ""})

            result = conduct(model, self.c, "legacy", "ai", respond, sequential=True)
            self.assertIsNotNone(result["score"])
            self.assertEqual(len(result["calls"]), 7)
            self.assertEqual(result["paths"][1], r)

    def test_zero_power_and_invalid_law(self):
        for model in (v4, v51):
            r = model.replay(dict(self.w, energy_weeks=0), self.path, policy())
            self.assertTrue(all(x["ai"]["used"] == 0 for x in r["rows"]))
            for result in model.submission("invalid", self.w, self.c["paths"]):
                self.assertEqual(result["status"], "INVALID")
            with self.assertRaises(ValueError):
                model.replay(dict(self.w, partial=True), self.path, policy())

    def test_expansion_and_public_fund(self):
        c = generate(
            "technology", 5900100, horizon=40, spare=0, build=4, **SUPERINTELLIGENCE
        )
        for model in (v4, v51):
            r = model.replay(c["worlds"][0], c["paths"][0], policy(fund=".5"))
            self.assertGreater(sum(x["ai"]["subscription"] for x in r["rows"]), 0)
            self.assertEqual(r["rows"][-1]["ai"]["closing"]["projects"], ())


if __name__ == "__main__":
    unittest.main()
