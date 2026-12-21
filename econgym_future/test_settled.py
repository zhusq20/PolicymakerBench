import contextlib
import copy
from dataclasses import replace
from pathlib import Path
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parents[1] / "EconGym-upstream"
sys.path.insert(0, str(UPSTREAM))
from verify import config
from settled import household_choice, Policy, Scenario, SettledEconomicSociety


class HouseholdResponseTests(unittest.TestCase):
    def test_wage_tax_and_transfer_responses(self):
        def hours(w, other):
            return household_choice(np.array([100.]), other, np.array([w]),
                                    np.array([10.]), 1.03)[0].item()
        self.assertGreater(hours(100, 10), hours(70, 10))
        self.assertGreater(hours(100, 10), hours(100, 30))
        # Verify the labor first-order condition against an independent grid.
        h = hours(100, 10)
        grid = np.linspace(0, 1, 10001)
        utilities = np.log(10 + 100 * grid) - 6.25 * grid ** 2
        self.assertLess(abs(h - grid[np.argmax(utilities)]), 0.00011)

    def test_savings_respond_to_risk_returns_and_buffer(self):
        def saving(assets=100, ret=1.03, risk=0):
            return household_choice(np.array([float(assets)]), 10, np.array([100.]),
                                    np.array([50.]), ret, risk)[1].item()
        self.assertGreater(saving(ret=1.10), saving())
        self.assertGreater(saving(risk=0.5), saving())
        self.assertGreater(saving(assets=10), saving(assets=1000))


class SettlementTests(unittest.TestCase):
    def setUp(self):
        np.random.seed(7)
        with contextlib.chdir(UPSTREAM):
            self.env = SettledEconomicSociety(config(128, 10000))

    def test_opening_balance_and_debt_ratio(self):
        e = self.env
        self.assertAlmostEqual(e.assets.sum(), e.capital + e.debt, places=6)
        self.assertAlmostEqual(e.debt / e.reference_output, e.main_gov.real_debt_rate, places=10)

    def test_ai_off_matches_zero_investment_across_futures(self):
        e = self.env
        state = np.random.get_state()
        traces = []
        for scenario in [Scenario(), Scenario("strong", 4, 3)]:
            twin = copy.deepcopy(e)
            twin.start_future(scenario, 8)
            np.random.set_state(state)
            for _ in range(8):
                twin.step(Policy(.35, 0, 0))
            traces.append([(r["output_per_household"], r["mean_utility"], r["regular_capital"])
                           for r in twin.history])
        self.assertEqual(traces[0], traces[1])

    def test_construction_cost_delay_and_independent_stock_accounting(self):
        e = self.env
        e.start_future(Scenario("strong_test", 10, 2, onset=0, ramp=1), 12)
        for t in range(12):
            prior_k, prior_a = e.capital, e.ai_capital
            prior_total = prior_k + prior_a + sum(v for _, v in e.pipeline)
            e.step(Policy(.35, .6, .4))
            r = e.history[-1]
            total = e.capital + e.ai_capital + sum(v for _, v in e.pipeline)
            depreciation = .06 * prior_k + .15 * (prior_a + r["ai_commissioned"])
            produced = r["output_per_household"] * len(e.assets)
            consumed = r["consumption_per_household"] * len(e.assets)
            self.assertAlmostEqual(produced, consumed + r["training_cost"]
                                   + total - prior_total + depreciation, delta=1e-6)
            self.assertAlmostEqual(e.assets.sum(), total + e.debt, delta=1e-6)
            self.assertGreaterEqual(e.assets.min(), 0)
        self.assertGreater(e.history[0]["ai_investment"], 0)
        self.assertEqual(e.history[0]["ai_commissioned"], 0)
        self.assertEqual(e.history[1]["ai_commissioned"], 0)
        self.assertAlmostEqual(e.history[2]["ai_commissioned"], e.history[0]["ai_investment"])

    def test_factor_prices_match_output_derivatives(self):
        e = self.env
        e.start_future(Scenario("derivatives", 2, 3, onset=0, ramp=1), 2)
        e.ai_capital = 0.2 * e.capital
        e.capital *= 0.8
        labor = e.reference_labor.copy()
        y, wages, rk, ra = e.production(labor)
        eps = 1e-5
        for j in range(2):
            high, low = labor.copy(), labor.copy()
            high[j] *= 1 + eps
            low[j] *= 1 - eps
            numeric = (e.production(high)[0] - e.production(low)[0]) / (2 * eps * labor[j])
            self.assertAlmostEqual(numeric / wages[j], 1, places=8)
        a = e.ai_capital
        e.ai_capital = a * (1 + eps)
        high = e.production(labor)[0]
        e.ai_capital = a * (1 - eps)
        low = e.production(labor)[0]
        e.ai_capital = a
        self.assertAlmostEqual((high - low) / (2 * eps * a) / ra, 1, places=8)
        self.assertAlmostEqual(y, np.dot(wages, labor) + rk * e.capital + ra * e.ai_capital, places=6)

    def test_training_has_cost_time_delay_and_changes_occupation(self):
        e = self.env
        e.start_future(Scenario(), 8)
        candidates = np.flatnonzero(e.routine)[:20]
        e.last_fill[candidates] = 0.0  # controlled previous unemployment
        e.step(Policy(.6, 0, 1.0))
        started = np.flatnonzero(e.training_due >= 0)
        self.assertGreater(len(started), 0)
        self.assertGreater(e.history[-1]["training_cost"], 0)
        for _ in range(2):
            e.step(Policy(.6, 0, 0))
            np.testing.assert_array_equal(e.households.ht.ravel()[started], 0)
            self.assertTrue(e.routine[started].all())
        e.step(Policy(.6, 0, 0))
        self.assertFalse(e.routine[started].any())

    def test_routine_automation_reduces_routine_hiring(self):
        e = self.env
        e.start_future(Scenario("no_routine_service", .1, 0, onset=0, ramp=1), 2)
        e.ai_capital = .5 * e.capital
        e.capital *= .5
        control = e._labor_market(.35)[6][0]
        e.scenario = Scenario("routine_service", .1, 3, onset=0, ramp=1)
        automated = e._labor_market(.35)[6][0]
        self.assertLess(automated, control)

    def test_observation_has_no_scenario_or_future_path(self):
        self.env.start_future(Scenario("hidden", 4, 3), 2)
        self.env.step(Policy(.35, .6, .4))
        obs = self.env.observe()
        self.assertFalse({"scenario", "capital_services", "routine_services", "onset", "ramp"} & set(obs))

    def test_flexible_wages_clear_labor_market(self):
        e = self.env
        e.parameters = replace(e.parameters, wage_floor_ratio=0)
        e.start_future(Scenario("flexible", .1, 3, onset=0, ramp=1), 2)
        e.ai_capital = .5 * e.capital
        e.capital *= .5
        e.step(Policy(.35, 0, 0))
        self.assertGreater(e.history[-1]["mean_hours_fraction"], 0)
        self.assertLess(e.history[-1]["unfilled_desired_hours_share"], 1e-6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
