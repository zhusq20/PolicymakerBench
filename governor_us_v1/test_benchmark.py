"""Bounds, rollback, causal isolation and functional interoperability checks."""

import json
import unittest

from env_v3.law import InvalidLaw
from env_v7.market import PURCHASE_CAP
from env_v8 import market as original_market
from long_horizon.office import CARETAKER as ORIGINAL_CARETAKER
from .calibration import FUTURES, HORIZON, PURCHASE_MAX
from .law import CARETAKER, DEFAULTS, policy
from .office import govern
from .protocol import DATA_MARKER, conduct, public_input
from .scenarios import pair, scenario
from .validate import check_limits


class BoundsTests(unittest.TestCase):
    def test_extreme_tax_rejected_not_clipped(self):
        with self.assertRaisesRegex(InvalidLaw, "outside"):
            policy(purchase="50").call("purchase", DEFAULTS, 1204, 1, 0)
        self.assertEqual(policy(purchase=".10").call("purchase", DEFAULTS, 1204, 1, 0), PURCHASE_MAX)

    def test_combined_taxes_and_no_capital_subsidy(self):
        for channel, term, args in (("owner", ".2*div", (1000,)), ("owner", "-1", (1000,)),
                                    ("person", "-.35*pay", (1000, 1000, 0))):
            with self.subTest(channel=channel, term=term), self.assertRaises(InvalidLaw):
                policy(**{channel: term}).call(channel, DEFAULTS, *args)
        self.assertAlmostEqual(policy(owner=".138*div").call("owner", DEFAULTS, 1000) + 100, 238)

    def test_subsidies_have_transaction_specific_limits(self):
        for channel, term, args in (("employer", "1000", (1204, 5000, 1, 1, 0, 1)),
                                    ("employer", ".8*course", (0, 0, 0, 0, 200, 0)),
                                    ("person", "450", (500, 0, 1)),
                                    ("person", "450", (0, 0, 0)),
                                    ("fund", "2", (100,))):
            with self.subTest(channel=channel, args=args), self.assertRaises(InvalidLaw):
                policy(**{channel: term}).call(channel, DEFAULTS, *args)
        self.assertEqual(policy(employer=".5*course").call("employer", DEFAULTS, 0, 0, 0, 0, 200, 0), 100)

    def test_named_cap_is_new_reference(self):
        self.assertEqual(policy(employer="C/100").call("employer", DEFAULTS, 1204, 0, 0, 0, 0, 0), 12.04)


class ExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = scenario(6570100)
        cls.baseline = govern(cls.case, lambda _: None)

    def test_baseline_feasible_and_ledgers_checked(self):
        self.assertEqual(self.baseline["status"], "FEASIBLE")
        self.assertTrue(self.baseline["ledger_audited"])
        check_limits(self.baseline)

    def test_midquarter_exception_rolls_back_balances_and_equipment(self):
        # Nonworking owners are visited after production and the workers' settlement.
        source = policy(person="0 if old > 0 else 1/0").source
        run = govern(self.case, lambda obs: source if obs["quarter"] == 1 else None)
        self.assertEqual(run["rows"], self.baseline["rows"])
        self.assertEqual(run["decisions"][0]["outcome"], "rejected")
        self.assertEqual(run["record"][-1]["rejected"], 1)

    def test_initial_syntax_error_is_counted_and_keeps_standing_law(self):
        run = govern(self.case, lambda obs: "{}" if obs["quarter"] == 1 else None)
        self.assertEqual(run["rows"], self.baseline["rows"])
        self.assertEqual(run["record"][-1]["rejected"], 1)

    def test_bad_amendment_preserves_last_accepted_law(self):
        good = policy(purchase=".1").source
        bad = policy(purchase="50").source
        fixed = govern(self.case, lambda _: good)
        amended = govern(self.case, lambda obs: bad if obs["quarter"] == 2 else good)
        self.assertEqual(fixed["rows"], amended["rows"])
        self.assertEqual(amended["decisions"][1]["executed_law"], good)
        self.assertEqual(amended["decisions"][1]["outcome"], "rejected")

    def test_no_mutation_of_frozen_environment(self):
        self.assertEqual(PURCHASE_CAP, 50)
        self.assertEqual(original_market.REFERENCE, .3)
        self.assertEqual(json.loads(ORIGINAL_CARETAKER)["owner"], "0.2*div")
        self.assertEqual(json.loads(CARETAKER)["owner"], "0")


class ScenarioTests(unittest.TestCase):
    def test_ranges_ramps_and_no_event_overlap(self):
        for future in FUTURES:
            case = scenario(6570100, future)
            self.assertEqual(case, scenario(6570100, future))
            self.assertEqual(case["world"]["initial"], 19)
            self.assertEqual(len(case["path"]), HORIZON)
            previous = 1
            for w in case["worlds"]:
                self.assertFalse(w["frontier"])
                self.assertLessEqual(w["coverage"], .8 + 1e-12)
                self.assertLessEqual(w["productivity"] - previous, .125 + 1e-12)
                self.assertLessEqual(w["energy_price"], 1.3)
                previous = w["productivity"]
            windows = [q for e in case["events"] for q in range(e["start"], e["end"] + 1)]
            self.assertEqual(len(windows), len(set(windows)))
            self.assertLessEqual(max(case["outlay"]), 30)

    def test_paired_regions_share_exogenous_draws(self):
        a, b = pair(6570100, "wage")
        self.assertEqual(a["path"], b["path"])
        self.assertEqual(a["events"], b["events"])
        self.assertEqual(a["arrival"], b["arrival"])
        self.assertEqual(a["world"]["firms"], b["world"]["firms"])
        self.assertNotEqual(a["world"]["scale"], b["world"]["scale"])

    def test_initial_input_does_not_reveal_future(self):
        inputs = []
        for future in FUTURES:
            case = scenario(6570100, future)
            obs = original_market.MAIN.public_update([], policy(), "legacy") | dict(last_decision=None)
            inputs.append(public_input(case["world"], obs))
        self.assertTrue(all(x == inputs[0] for x in inputs))
        self.assertNotIn("arrival", json.dumps(inputs[0]))

    def test_real_history_feedback_and_zero_keep_score(self):
        replies = []
        def respond(messages):
            data = json.loads(messages[-1]["content"].split(DATA_MARKER, 1)[1])
            q = data["observation"]["quarter"]
            self.assertEqual([m["content"] for m in messages if m["role"] == "assistant"], replies)
            self.assertEqual(len(data["observation"]["history"]), q - 1)
            if q == 2:
                self.assertEqual(data["observation"]["last_decision"]["outcome"], "rejected")
                self.assertTrue(data["observation"]["last_decision"]["errors"])
            reply = "invalid JSON" if q == 1 else '{"law":null,"note":"Keep."}'
            replies.append(reply)
            return reply
        result = conduct(scenario(6570100), respond)
        self.assertEqual(len(result["calls"]), HORIZON)
        self.assertEqual(result["score"]["consumption_equivalent_percent"], 0)
        self.assertEqual(result["score"]["rejected"], 1)


if __name__ == "__main__":
    unittest.main()
