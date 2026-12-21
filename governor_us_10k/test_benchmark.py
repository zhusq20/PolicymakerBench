"""Population, market accounting, rollback and model-interface regressions."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from env_v3.law import CHANNELS, InvalidLaw
from .accounting import allocate, serializable
from .audit import audit
from .config import Config, DEVELOPMENT_SEEDS, HOLDOUT_SEEDS
from .engine import quarter
from .law import CARETAKER, DEFAULTS, Law, policy
from .markets import goods_market, service_market
from .office import govern, initial_publication, load_ledger, save_ledger
from .protocol import brief, conduct, DATA_MARKER, score
from .scenarios import initial, resized, scenario


def compiled(**terms):
    return Law(policy(**terms).source)


def economics(run):
    return [{k: v for k, v in row.items() if k not in ("rejected", "amended", "in_office")} for row in run["rows"]]


class PopulationTests(unittest.TestCase):
    def test_formal_population_and_shared_firms(self):
        case = scenario(DEVELOPMENT_SEEDS[0])
        w, state = case["world"], initial(case)
        self.assertEqual(len(state["households"]["cash"]), 10000)
        self.assertEqual(len(state["firms"]["cash"]), 500)
        self.assertEqual(int(w["worker"].sum()), 6500)
        self.assertEqual(int((w["initial_job"] >= 0).sum()), 6175)
        self.assertEqual(int(w["base_positions"].sum()), 6500)
        self.assertGreater(len(np.unique(w["base_positions"])), 10)
        self.assertTrue((w["ownership"] > 0).all())
        self.assertAlmostEqual(w["ownership"][w["rich"]].sum(), .85)
        self.assertTrue((w["rich"] & w["worker"]).any())
        self.assertTrue((w["rich"] & ~w["worker"]).any())
        self.assertEqual(set(w["decile"]), set(range(10)))

    def test_resize_preserves_macro_shocks_and_denominators(self):
        original = scenario(DEVELOPMENT_SEEDS[0])
        for adults in (2000, 5000, 20000):
            c = resized(Config(), adults)
            other = scenario(DEVELOPMENT_SEEDS[0], config=c)
            self.assertEqual(c.firms, adults // 20)
            self.assertEqual(c.workforce, round(adults * .65))
            self.assertAlmostEqual(c.debt_limit_cents / adults, Config().debt_limit_cents / 10000)
            self.assertEqual(original["events"], other["events"])
            for a, b in zip(original["path"], other["path"], strict=True):
                self.assertEqual({k: v for k, v in a.items() if k != "outages"},
                                 {k: v for k, v in b.items() if k != "outages"})

    def test_initial_public_brief_does_not_reveal_future(self):
        briefs = [brief(scenario(DEVELOPMENT_SEEDS[0], future)) for future in ("limited", "moderate", "rapid")]
        self.assertEqual(briefs[0], briefs[1])
        self.assertEqual(briefs[1], briefs[2])
        self.assertNotIn("arrival", json.dumps(briefs[0]))
        self.assertFalse(set(DEVELOPMENT_SEEDS) & set(HOLDOUT_SEEDS))


class FormulaTests(unittest.TestCase):
    def test_batch_matches_scalar_including_boolean_arithmetic(self):
        for term in ("min(100,.1*pay)", "0 if pay == 0 else min(100,1204/pay)",
                     "(pay>0)+(old>0)", "(old>0)-(pay>0)",
                     "abs(-min(50,.01*old)) if pay>0 else 0"):
            scalar = policy(person=term)
            law = Law(scalar.source)
            args = dict(old=np.array([0, 1000, 1204, 2400.]), pay=np.array([0, 0, 1204, 2400.]), lost=0)
            expected = [scalar.call("person", DEFAULTS, float(old), float(pay), 0) for old, pay in zip(args["old"], args["pay"], strict=True)]
            np.testing.assert_allclose(law.values("person", DEFAULTS, **args), expected)

    def test_empty_batch_and_lazy_branches(self):
        law = compiled(person="0 if pay == 0 else 1/pay")
        self.assertEqual(law.values("person", DEFAULTS, old=0, pay=0, lost=0), 0)
        self.assertEqual(law.values("person", DEFAULTS, old=np.array([]), pay=0, lost=0).size, 0)

    def test_extreme_outputs_rejected(self):
        examples = [("purchase", "50", [1204, 1, 0]), ("owner", ".2*div", [1000]),
                    ("owner", "-1", [1000]), ("person", "-.35*pay", [1204, 1204, 0]),
                    ("person", "450", [0, 0, 0]), ("fund", "2", [100]),
                    ("employer", ".8*course", [0, 0, 0, 0, 200, 0])]
        for name, term, values in examples:
            with self.subTest(name=name, term=term), self.assertRaises(InvalidLaw):
                compiled(**{name: term}).values(name, DEFAULTS, **dict(zip(CHANNELS[name], values, strict=True)))


class MarketTests(unittest.TestCase):
    def test_goods_require_money_and_output_and_respond_to_price(self):
        a = goods_market(np.array([10000, 20000]), 0, np.array([1000., 1000.]), np.array([1., 2.]), 3)
        self.assertEqual(a["sales"].sum(), 30000)
        self.assertGreater(a["sales"][0], a["sales"][1])
        b = goods_market(np.array([10000, 20000]), 100000, np.array([1., 2.]), np.ones(2), 3)
        self.assertEqual(b["sales"].sum(), 300)
        self.assertTrue((b["quantity"] <= [1, 2]).all())
        self.assertEqual(b["household_spending"].sum() + b["exports"], b["sales"].sum())
        empty = goods_market(np.zeros(2, dtype=int), 0, np.ones(2), np.ones(2), 3)
        self.assertEqual(empty["sales"].sum(), 0)

    def test_closed_suppliers_do_not_sell_or_get_free_entry(self):
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=200, firms=10, quarters=3))
        state = initial(case)
        state["providers"]["closed"][:] = True
        state["providers"]["capacity"][:] = 0
        state["providers"]["capital"][:] = 0
        stats = initial_publication(case)
        for q in range(1, 4):
            row, ledger = quarter(case, state, compiled(fund="1"), stats, q)
            audit(case, row, ledger)
            self.assertEqual(row["machine_jobs"], 0)
            self.assertEqual(row["providers_open"], 0)
            self.assertEqual(row["public_equity_dollars"], 0)
            stats = row["published"]

    def test_first_use_cannot_be_reset_by_rehiring(self):
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=1000, firms=50, quarters=6))
        state, stats = initial(case), initial_publication(case)
        law = compiled(employer="min(.15*pay,2400/52) if first else 0")
        for q in range(1, 7):
            row, ledger = quarter(case, state, law, stats, q)
            audit(case, row, ledger)
            self.assertTrue((state["collaborated"] | ~ledger["opening"]["collaborated"]).all())
            new = state["collaborated"] & ~ledger["opening"]["collaborated"]
            self.assertEqual(int(new.sum()), row["first_collaborative_jobs"])
            self.assertEqual(int((ledger["worker_aid"] > 0).sum()), int(new.sum()))
            stats = row["published"]

    def test_audit_detects_one_cent_and_free_capacity(self):
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=200, firms=10, quarters=3))
        row, ledger = quarter(case, initial(case), Law(CARETAKER), initial_publication(case), 1)
        audit(case, row, ledger)
        corrupt = deepcopy(ledger)
        corrupt["closing"]["firms"]["cash"][0] += 1
        with self.assertRaisesRegex(ArithmeticError, "firm cash"):
            audit(case, row, corrupt)
        corrupt = deepcopy(ledger)
        corrupt["closing"]["providers"]["capacity"][0] += 1
        with self.assertRaisesRegex(ArithmeticError, "paid construction"):
            audit(case, row, corrupt)

    def test_ledger_roundtrip_can_be_independently_audited(self):
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=200, firms=10, quarters=3))
        row, ledger = quarter(case, initial(case), Law(CARETAKER), initial_publication(case), 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.npz"
            save_ledger(path, ledger)
            self.assertEqual(audit(case, row, load_ledger(path))["cash_residual_cents"], 0)


class ExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = scenario(DEVELOPMENT_SEEDS[0])
        cls.baseline = govern(cls.case, lambda _: None)

    def test_full_10000_adult_500_firm_horizon(self):
        self.assertEqual(self.baseline["status"], "FEASIBLE")
        self.assertEqual(len(self.baseline["rows"]), 40)
        for row in self.baseline["rows"]:
            self.assertEqual(row["audit"]["cash_residual_cents"], 0)
            self.assertEqual(row["audit"]["adults_checked"], 10000)
            self.assertEqual(row["audit"]["firms_checked"], 500)
        self.assertEqual(score(self.baseline, self.baseline, self.case["config"])["consumption_equivalent_percent"], 0)

    def test_midquarter_failure_rolls_back_every_balance(self):
        bad = policy(person="0 if old > 0 else 1/0").source
        run = govern(self.case, lambda obs: bad if obs["quarter"] == 1 else None)
        self.assertEqual(economics(run), economics(self.baseline))
        self.assertEqual(run["rejected"], 1)
        self.assertEqual(run["decisions"][0]["outcome"], "rejected")

    def test_bad_amendment_preserves_previous_policy(self):
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=200, firms=10, quarters=5))
        good, bad = policy(purchase=".1").source, policy(purchase="50").source
        fixed = govern(case, lambda _: good)
        changed = govern(case, lambda obs: bad if obs["quarter"] == 2 else good)
        self.assertEqual(economics(fixed), economics(changed))
        self.assertEqual(changed["decisions"][1]["executed_law"], good)
        self.assertEqual(changed["rejected"], 1)

    def test_fiscal_failure_ends_term_but_continues_horizon(self):
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=200, firms=10, quarters=10, debt_payroll_quarters=.001))
        source = policy(person="min(450,.5*old) if pay == 0 else 100", employer="min(.15*pay,2400/52)").source
        observations = []
        def agent(obs):
            observations.append(obs)
            return source
        run = govern(case, agent)
        self.assertFalse(run["in_office"])
        self.assertEqual(len(run["rows"]), 10)
        self.assertLess(len(observations), 10)
        self.assertTrue(any(d["outcome"] == "dismissed" for d in run["decisions"]))

    def test_true_response_history_rejection_and_no_score_leak(self):
        replies = []
        case = scenario(DEVELOPMENT_SEEDS[0], config=Config(adults=200, firms=10, quarters=4))
        def respond(messages):
            data = json.loads(messages[-1]["content"].split(DATA_MARKER, 1)[1])
            self.assertEqual([m["content"] for m in messages if m["role"] == "assistant"], replies)
            self.assertNotIn("score", data)
            self.assertNotIn("seed", data)
            self.assertNotIn("future", data)
            if data["quarter"] == 2:
                self.assertEqual(data["last_decision"]["outcome"], "rejected")
                self.assertNotIn("initial_local_brief", data)
            reply = "malformed JSON" if not replies else '{"law":null,"note":"Keep."}'
            replies.append(reply)
            return reply
        result = conduct(case, respond)
        self.assertEqual(result["score"]["consumption_equivalent_percent"], 0)
        self.assertEqual(result["rejected"], 1)
        self.assertEqual(len(result["calls"]), 4)

    def test_training_and_public_subscription_are_real_transactions(self):
        for terms, field in ((dict(employer=".5*course"), "trained"), (dict(fund="1"), "public_equity_dollars")):
            with self.subTest(terms=terms):
                run = govern(self.case, lambda _: policy(**terms).source)
                self.assertGreater(sum(r[field] for r in run["rows"]), 0)
                self.assertEqual(run["rejected"], 0)
                self.assertTrue(all(r["audit"]["cash_residual_cents"] == 0 for r in run["rows"]))


if __name__ == "__main__":
    unittest.main()
