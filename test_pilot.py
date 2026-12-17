import json
import math
import unittest

import simulator as s


class Pilot(unittest.TestCase):
    def test_schema(self):
        self.assertEqual(s.parse(json.dumps(s.MAX_RATE).encode()), s.MAX_RATE)
        for p in [
            dict(s.ZERO, profits=True),
            dict(s.ZERO, joint=-1),
            dict(s.ZERO, payroll=0.150001),
            dict(s.ZERO, next_year=1),
            dict(s.ZERO, software=math.nan),
            dict(s.ZERO, profits=math.inf),
            dict(s.ZERO, profits="0"),
            {},
            [],
        ]:
            with self.assertRaises(ValueError):
                s.parse(json.dumps(p).encode())
        raw = json.dumps(s.ZERO).encode()
        for data in [b'{"robot":0,' + raw[1:], raw + b" " * 4097]:
            with self.assertRaises(ValueError):
                s.parse(data)

    def test_custom_schedule(self):
        p = dict(s.ZERO, schedule=[[0, 0.6], [1, 0], [2, 0]])
        s.validate(p)
        self.assertAlmostEqual(s.reemployment_payment(p, 1000, 750), 150.0)
        self.assertEqual(s.reemployment_payment(p, 1000, 2000), 0.0)
        for bad in [
            dict(p, wage_loss=0.6),
            dict(p, schedule=[[0, 0], [0, 0.3], [2, 0]]),
            dict(p, schedule=[[0, 0.1], [2, True]]),
            dict(p, schedule=[[0, 0], [1, 0.2]]),
        ]:
            with self.assertRaises(ValueError):
                s.validate(bad)
        self.assertEqual(
            s.simulate(dict(s.ZERO, schedule=[[0, 0], [2, 0]]), s.CENTRAL),
            s.simulate(s.ZERO, s.CENTRAL),
        )

    def test_population_and_ownership(self):
        self.assertEqual(sum(c["wage_n"] for c in s.DATA["cells"]), 8906)
        for c in s.DATA["cells"]:
            self.assertAlmostEqual(sum(row["share"] for row in c["flows"]), 1.0)
        total = 0.0
        for bracket, weight in [("bottom", 0.4), ("middle", 0.5), ("top", 0.1)]:
            self.assertAlmostEqual(
                sum(m for _, _, m, b in s.PEOPLE if b == bracket), weight
            )
            self.assertAlmostEqual(sum(o["prob"] for o in s.OWNERS[bracket]), 1.0)
            total += weight * sum(
                o["prob"] * o["relative_dividend"] for o in s.OWNERS[bracket]
            )
        self.assertAlmostEqual(total, 1.0)

    def test_external_totals(self):
        history = json.loads((s.ROOT / "reports/history.json").read_text())["waves"]
        for year, num, rate in [("2024", 2578, 65.7), ("2026", 3324, 66.1)]:
            self.assertEqual(round(history[year]["long_weight"] / 1000), num)
            self.assertEqual(round(history[year]["long_employed"] * 100, 1), rate)

    def test_budget_and_people(self):
        for path in (s.ROOT / "examples").glob("*.json"):
            policy = s.parse(path.read_bytes())
            for world in [*s.WORLDS.values(), s.CONTROL]:
                a = s.simulate(policy, world)
                self.assertLessEqual(a["rehired"], a["displaced"] + 1e-12)
                self.assertLessEqual(a["assisted"] + a["displaced"], 1 + 1e-12)
                self.assertAlmostEqual(a["nonemployed"], a["displaced"] - a["rehired"])
                if a["status"] == "DEFICIT":
                    self.assertLess(a["dividend"], 0)
                    self.assertNotIn("utility", a)
                else:
                    self.assertAlmostEqual(a["net_output"], a["consumed"])
                    revenue = a["earnings"] * 0.1 + a["capital_tax"] + a["levy"]
                    self.assertAlmostEqual(
                        a["dividend"] + a["transfers"] + a["credits"], revenue
                    )

    def test_no_new_technology(self):
        a = s.simulate(s.ZERO, s.CONTROL)
        self.assertAlmostEqual(a["net_output"], 1.25 * s.CAP)
        self.assertAlmostEqual(a["earnings"], s.CAP)
        self.assertEqual(a["displaced"], 0.0)
        self.assertEqual(
            s.compare(dict(s.ZERO, robot=0.5, software=0.5), s.CONTROL)["cev_pct"], 0.0
        )

    def test_integrated_firm_choice(self):
        # Numerical comparison against direct profit maximization at private costs.
        p = dict(s.ZERO, software=0.32, joint=0.42, payroll=0.03)
        w = s.CENTRAL
        j = 0
        wage = 1000.0
        k = w.software_cost * s.DIFFICULTY[j]
        n = 10000
        tool = 0.16 * k
        gain = w.assist_gain * s.ASSIST[j]
        keep = 1.25 - 1 + p["payroll"]
        assist = keep + gain - tool * (1 + p["software"]) + p["joint"] * tool
        costs = [k * (0.4 + 1.2 * (i + 0.5) / n) for i in range(n)]
        adopted = [
            c for c in costs if 1.25 - c * (1 + p["software"]) > max(keep, assist)
        ]
        frac, joint, _, levy, _ = s.firm(wage, j, True, p, w)
        self.assertAlmostEqual(frac, len(adopted) / n, delta=0.0001)
        self.assertAlmostEqual(joint, 1 - frac if assist > keep else 0)
        self.assertAlmostEqual(
            levy / wage, p["software"] * (sum(adopted) / n + tool * joint), delta=0.0001
        )

    def test_invariance(self):
        for w in s.WORLDS.values():
            ref = s.compare(s.ZERO, w)
            self.assertEqual(ref["cev_pct"], 0.0)
            reform = s.compare(dict(s.ZERO, profits=0.20), w)
            self.assertEqual(reform["employment_pp"], 0.0)
            self.assertEqual(reform["output_pct"], 0.0)
        pooled = s.compare(dict(s.ZERO, profits=0.2), s.WORLDS["broad_ownership"])
        self.assertEqual(pooled["cev_pct"], 0.0)

    def test_equivalent_format_and_replay(self):
        raw = (s.ROOT / "examples/levy.json").read_bytes()
        other = json.dumps(s.parse(raw), sort_keys=True).encode()
        self.assertEqual(
            s.compare(s.parse(raw), s.CENTRAL), s.compare(s.parse(other), s.CENTRAL)
        )

    def test_policy_can_fail(self):
        p = s.parse((s.ROOT / "examples/deficit.json").read_bytes())
        self.assertEqual(s.compare(p, s.CENTRAL)["status"], "DEFICIT")
        self.assertEqual(
            s.compare(p, s.WORLDS["strong_complements"])["status"], "FEASIBLE"
        )


if __name__ == "__main__":
    unittest.main()
