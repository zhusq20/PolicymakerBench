import unittest
from copy import deepcopy
from unittest.mock import patch

from env_v6.law import Law
from governor_events_v2 import admission as study
from governor_events_v2.office import ALL, govern, scenario
from governor_events_v2.panel import AXES, SEEDS, pair, partner, tasks
from long_horizon.agents import fixed, law


class Panel(unittest.TestCase):
    def test_each_axis_has_eight_pairs_with_identical_external_conditions(self):
        meta, cases = tasks()
        self.assertEqual(len(cases), 48)
        for axis, (field, low, high) in AXES.items():
            self.assertEqual(sum(m["axis"] == axis and m["side"] == "low" for m in meta.values()), 8)
            for seed in SEEDS:
                a, b = pair(seed, axis)
                self.assertEqual({k for k in a["world"] if a["world"][k] != b["world"][k]}, {field})
                self.assertEqual((a["world"][field], b["world"][field]), (low, high))
                for key in ("path", "events", "regimes", "outlay", "arrival", "speed"):
                    self.assertEqual(a[key], b[key])
                for wa, wb in zip(a["worlds"], b["worlds"], strict=True):
                    self.assertEqual({k for k in wa if wa[k] != wb[k]}, {field})
                self.assertEqual({e["kind"] for e in a["events"]}, set(ALL))
                self.assertEqual(len(a["worlds"]), 40)
        self.assertEqual({m["seed"] for m in meta.values()}, set(SEEDS))
        self.assertTrue(all(s < 6560100 for s in SEEDS))

    def test_existing_concentrated_ownership_case_is_unchanged(self):
        before = scenario(SEEDS[0], ALL)
        a, _ = pair(SEEDS[0], "ownership")
        self.assertEqual(a, before)
        self.assertEqual(partner(partner("wage_01_low")), "wage_01_low")

    def test_current_world_is_not_changed_when_building_the_panel(self):
        before = deepcopy(scenario(SEEDS[1], ALL))
        pair(SEEDS[1], "wage")
        self.assertEqual(scenario(SEEDS[1], ALL), before)


class Scores(unittest.TestCase):
    def test_dismissal_keeps_the_caretaker_quarters_in_the_score(self):
        task = "wage_01_low"
        source = law(person="1e9", owner="0")
        record = govern(study.CASES[task], fixed(source))
        measured = study.evaluate(task, source)
        self.assertEqual(len(record), 40)
        self.assertEqual(measured["in_office"], 0)
        self.assertIsNotNone(measured["dismissed_q"])
        self.assertEqual(measured["utility"], study.mean_utility(record))
        self.assertTrue(all(r["status"] == "FEASIBLE" for r in record))

    def test_reference_preserves_the_50_purchase_cap_and_scales_only_spending(self):
        x = study.ZERO | dict(p_unmanned=50, idle=100, e_pay=-0.1)
        ref = study.reference(x, money=2, level=0.5)
        self.assertEqual(ref["p_unmanned"], 50)
        self.assertEqual(ref["e_pay"], -0.1)
        self.assertEqual(ref["idle"], 90)
        Law(study.build(ref))

    def test_nonpositive_reference_gain_is_unknown(self):
        self.assertIsNone(study.kept(2, 1, 1))
        self.assertIsNone(study.kept(2, 1, 0))
        self.assertEqual(study.kept(1.8, 1, 2), 0.8)

    def test_small_search_counts_evaluations_and_replays_the_final_law_with_audit(self):
        calls = []

        def score(task, source, audit=True):
            calls.append(audit)
            return dict(utility=1.0, jobs=10, in_office=1, bad_quarters=0,
                        dismissed_q=None, rejected=0, utility_before=1.0, utility_after=1.0)

        with patch.object(study, "EVALS", 4), patch.object(study, "evaluate", side_effect=score):
            result = study.search("wage_01_low")
        self.assertEqual(result["evaluations"], 4)
        self.assertEqual(calls, [False, False, False, False, True])


def fixture():
    names = sorted(study.CASES)
    baselines = [dict(task=t, utility=0.0, in_office=1, bad_quarters=0) for t in names]
    found = {t: dict(study.ZERO, utility=1.0, in_office=1) for t in names}
    laws = [dict(src=t, origin=t, kind="local_reference") for t in names]
    transfers = [dict(src=a, dst=b, utility=1.0 if a == b else 0.1, in_office=1)
                 for a in names for b in names]
    adjusted = [dict(src=a, dst=b, kind="spending", level=1.0, utility=1.0 if a == b else 0.1)
                for a in names for b in (a, partner(a))]
    return dict(baselines=baselines, found=found, transfers=transfers, adjusted=adjusted, laws=laws)


class Reporting(unittest.TestCase):
    def test_one_law_covering_more_than_half_fails_gate_two(self):
        data = fixture()
        src = data["laws"][0]["src"]
        for row in data["transfers"]:
            if row["src"] == src:
                row["utility"] = 1.0
        _, _, coverage, summary = study.analysis(**data)
        for key in ("own_reference", "stronger_reference"):
            self.assertEqual(summary["gate2"][key]["covered"], 48)
            self.assertFalse(summary["gate2"][key]["passed"])
        row = next(r for r in coverage if r["src"] == src)
        self.assertEqual(row["own_reference_other_covered"], 47)

    def test_stronger_reference_exposes_a_weak_local_denominator(self):
        data = fixture()
        for row in data["found"].values():
            row["utility"] = 2.0
        src = data["laws"][0]["src"]
        for row in data["transfers"]:
            if row["src"] == src:
                row["utility"] = 1.0
        _, _, _, summary = study.analysis(**data)
        self.assertEqual(summary["gate2"]["own_reference"]["covered"], 48)
        self.assertEqual(summary["gate2"]["stronger_reference"]["covered"], 0)

    def test_unknown_reference_gain_prevents_a_pass_claim(self):
        data = fixture()
        for row in data["baselines"]:
            row["utility"] = 1.0
        _, _, _, summary = study.analysis(**data)
        self.assertEqual(summary["gate2"]["own_reference"]["unassessable"], 48)
        self.assertFalse(summary["gate2"]["own_reference"]["passed"])

    def test_spending_adjustment_can_reject_an_apparent_pair_difference(self):
        data = fixture()
        for row in data["baselines"]:
            row["utility"] = 0.1 if row["task"].endswith("high") else 0.0
        for row in data["adjusted"]:
            row["utility"] = 1.0
        pairs, _, _, summary = study.analysis(**data)
        self.assertTrue(all(r["passed_raw"] for r in pairs))
        self.assertFalse(any(r["passed_strict"] for r in pairs))
        self.assertFalse(summary["gate1_passed"])


if __name__ == "__main__":
    unittest.main()
