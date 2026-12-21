import contextlib
import hashlib
import unittest
import json
from dataclasses import asdict

import numpy as np
import torch

from native_common import build, UPSTREAM, NativePolicy
from env.env_core import EconomicSociety
from utils.config import load_config
from native_pilot import parse_policy

SCENE = dict(name="test", capital_services=4., routine_services=.1, onset=4, ramp=12)


class OriginalStartTests(unittest.TestCase):
    def test_shared_policy_parser(self):
        valid = json.dumps(asdict(NativePolicy()))
        self.assertEqual(parse_policy(valid), (NativePolicy(), True))
        self.assertEqual(parse_policy("```json\n"+valid+"\n```"), (NativePolicy(), False))
        invalid = ["{}", "[]", "text "+valid,
                   valid.replace('1.0', 'true', 1),
                   valid.replace('1.0', 'NaN', 1),
                   valid.replace('1.0', '2.0', 1),
                   valid[:-1]+', "income_tax_scale": 1}']
        for answer in invalid:
            with self.subTest(answer=answer), self.assertRaises((ValueError, TypeError)):
                parse_policy(answer)

    def test_original_opening_stocks_and_population_preserved(self):
        np.random.seed(11)
        with contextlib.chdir(UPSTREAM):
            original = EconomicSociety(load_config("technology").Environment)
        actual = build(11, SCENE)
        for attr in ["at", "age", "e"]:
            np.testing.assert_array_equal(getattr(actual.households, attr), getattr(original.households, attr))
        self.assertEqual(actual.debt, original.main_gov.Bt)
        self.assertEqual(actual.capital, original.market.Kt.item())
        self.assertEqual(actual.main_gov.GDP, original.main_gov.GDP)
        self.assertEqual(actual.main_gov.Gt_prob, .189)
        self.assertEqual(actual.households.type, "OLG")
        self.assertEqual(actual.households.households_n, 1000)
        self.assertEqual(actual.current_policy, NativePolicy())
        self.assertEqual(actual.history, [])

    def test_tax_multiplier_one_is_original_tax(self):
        e = build(11, SCENE)
        incomes = np.array([0., 10000., 50000., 200000.])[:, None]
        taxes, _ = e.main_gov.calculate_progressive_taxes(incomes, np.zeros_like(incomes))
        e.main_gov.tax_type = "us_federal"
        original, _ = e.main_gov.compute_tax(incomes, np.zeros_like(incomes))
        np.testing.assert_array_equal(taxes, original)

    def test_accounting_pensions_demographics_and_bc(self):
        e = build(11, SCENE)
        initial = e.households.households_n
        for _ in range(18):
            old_age = e.households.age.copy()
            old_total = e.capital + e.ai_capital + sum(v for _, v in e.pipeline)
            old_k, old_a = e.capital, e.ai_capital
            e.step(NativePolicy())
            row = e.history[-1]
            dep = .06*old_k + .15*(old_a + row["ai_commissioned"])
            new_total = e.capital + e.ai_capital + sum(v for _, v in e.pipeline)
            self.assertAlmostEqual(row["gdp"], row["consumption_per_household"]*row["population"]
                                   + row["public_spending"] + new_total-old_total+dep, delta=1e-5)
            self.assertAlmostEqual(e.assets.sum(), new_total+e.debt, delta=1e-5)
            self.assertLess(row["max_relative_accounting_error"], 1e-10)
            self.assertGreaterEqual(e.assets.min(), 0)
            self.assertEqual(e.household_agent.bc_obs_dim, 3)
            self.assertEqual(len(e.assets), e.households.households_n)
        self.assertTrue(any(r["deaths"] > 0 for r in e.history))
        self.assertTrue(any(r["births"] > 0 for r in e.history))
        self.assertNotEqual(len(e.assets), initial)

    def test_exact_deterministic_replay(self):
        results = []
        for _ in range(2):
            e = build(12, SCENE, horizon=6)
            for _ in range(6):
                e.step(NativePolicy(1.2, .25, .25))
            results.append(e.history)
        self.assertEqual(results[0], results[1])

    def test_retirement_precedes_production(self):
        e = build(11, SCENE, horizon=1)
        old = e.households.age.ravel() >= e.main_gov.retire_age
        e.step(NativePolicy())
        np.testing.assert_array_equal(e.households.ht.ravel()[old], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
