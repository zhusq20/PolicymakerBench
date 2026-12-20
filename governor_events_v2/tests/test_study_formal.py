import contextlib
import io
from math import expm1
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from governor_events_v2 import study_formal as formal
from governor_events_v2.experiment import read


class FormalExperimentTests(unittest.TestCase):
    def test_aggregate_converts_mean_utility_not_mean_percent_and_discloses_invalid(self):
        rows = [dict(task="a", complete=True, status="FEASIBLE", score=dict(
            mean_utility_gain=0.1, in_office=True, rejected=2)),
            dict(task="b", complete=True, status="FEASIBLE", score=dict(
            mean_utility_gain=0.3, in_office=False, rejected=1)),
            dict(task="c", complete=True, status="INVALID", score=None)]
        refs = {task: {name: dict(score=dict(mean_utility_gain=value))
                       for name, value in (("current", 0), ("fixed_one", 0.05), ("fixed_two", 0.15))}
                for task in ("a", "b", "c")}
        result = formal.aggregate(rows, refs)
        self.assertAlmostEqual(result["consumption_equivalent_percent"], 100 * expm1(0.2))
        self.assertAlmostEqual(result["model_minus_reference_mean_utility"]["fixed_two"], 0.05)
        self.assertEqual(result["strongest_universal_reference"], "fixed_two")
        self.assertTrue(result["conditional_on_valid_answers"])
        self.assertEqual(result["scored_tasks"], 2)
        self.assertEqual(result["invalid_initial"], 1)
        self.assertEqual(result["dismissed"], 1)
        self.assertEqual(result["rejected_amendments"], 3)

    def test_whole_seed_admission_is_fixed_before_evaluation(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp) / "formal"
            pilot = Path(tmp) / "pilot"
            pilot.mkdir()
            (pilot / "lock.json").write_text("{}")

            def pair(seed, axis):
                self.assertTrue((out / "design.json").exists())
                return [dict(seed=seed, axis=axis, side=side) for side in ("low", "high")]

            def govern(case, agent):
                bad = case == dict(seed=6560100, axis="wage", side="low")
                return [dict(utility=1., in_office=not bad, status="DEBT_LIMIT" if bad else "FEASIBLE",
                             employment=1.) for _ in range(40)]

            with patch.object(formal, "check_pilot", return_value={"test": {}}), \
                 patch.object(formal, "pair", side_effect=pair), \
                 patch.object(formal, "govern", side_effect=govern), \
                 patch.object(formal, "sources", return_value={}), \
                 patch.object(formal, "references", return_value={"current": "{}", "fixed": "{}"}):
                lock = formal.freeze(out, pilot)
            self.assertEqual(lock["selected_seeds"], list(range(6560101, 6560109)))
            self.assertEqual(len(lock["tasks"]), 48)
            self.assertEqual(len(lock["rejected_seed_groups"]), 1)
            self.assertEqual({row["seed"] for row in lock["tasks"]}, set(lock["selected_seeds"]))
            for seed in lock["selected_seeds"]:
                group = [row for row in lock["tasks"] if row["seed"] == seed]
                self.assertEqual({(row["axis"], row["side"]) for row in group},
                                 {(axis, side) for axis in formal.AXES for side in ("low", "high")})
            self.assertEqual(len(read(out / "baselines.json")), 48)
            (out / "baselines.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "baselines"):
                formal.check_lock(out)

    def test_reference_score_has_current_law_zero_and_counts_failed_quarters(self):
        current = [dict(utility=1., in_office=True, status="FEASIBLE") for _ in range(40)]
        self.assertEqual(formal.score_reference(current, current)["gain_weeks"], 0)
        worse = [dict(utility=0.9, in_office=False, status="DEBT_LIMIT") for _ in range(40)]
        result = formal.score_reference(worse, current)
        self.assertAlmostEqual(result["mean_utility_gain"], -0.1)
        self.assertEqual(result["infeasible_quarters"], 40)


if __name__ == "__main__":
    unittest.main()
