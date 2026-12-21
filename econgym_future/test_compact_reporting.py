"""Check report units and seed clustering against an analytical fixture."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import report_compact_benchmark as report
from run_compact_benchmark import OUT as REAL_OUT


class ReportingTests(unittest.TestCase):
    def test_equal_controllers_and_five_seed_clusters(self):
        design = json.loads((REAL_OUT / 'design.json').read_text())
        cases = {case['id']: case for case in design['cases']}
        decisions = [dict(decision=q, first_period=10*(q-1)+1, valid=True,
                          active_policy=dict(ai_income_tax=0, investment_limit_to_output=None))
                     for q in range(1, 7)]

        def summary(i):
            # All scenarios and controllers share a known value for each seed.
            return dict(average_fte_employment=i/10, average_consumption=1+i/10,
                        average_bottom_half_consumption=1+i/10, average_income_gini=.2,
                        final_fte_employment=i/10, final_consumption=1+i/10,
                        final_bottom_half_consumption=1+i/10)

        with tempfile.TemporaryDirectory(dir=REAL_OUT.parent) as folder:
            out = Path(folder)

            def fake_read(path):
                parts = Path(path).relative_to(out).parts
                if parts == ('design.json',):
                    return design
                if parts == ('status.json',):
                    return dict(status='complete')
                if parts[0] == 'references':
                    return dict(summary40=summary(0), summary60=summary(0))
                if parts[-1] == 'answer.json':
                    return dict(tokens=dict(input=100, output=10, cached=0, total=110))
                case_id = parts[2] if parts[0] == 'runs' else parts[1]
                i = cases[case_id]['seed']-700
                return dict(summary40=summary(i), summary60=summary(i), decisions=decisions,
                            invalid_decisions=0, policy_switches=0)

            with patch.object(report, 'OUT', out), patch.object(report, 'read', side_effect=fake_read), patch.object(report, 'verify'):
                report.main()
            overall = pd.read_csv(out / 'overall_by_metric.csv')
            pair = pd.read_csv(out / 'paired_baselines_overall.csv')
            token = json.loads((out / 'summary.json').read_text())
            self.assertEqual(token['total_usage']['total'], 79200)
            self.assertEqual(token['invalid_decisions'], 0)
            self.assertEqual(len(pd.read_csv(out / 'outcomes.csv')), 880)
            self.assertTrue(np.allclose(pair[['mean', 'bootstrap_low', 'bootstrap_high']], 0.))
            for metric in ['employment_percent', 'consumption_gain_percent', 'bottom_gain_percent']:
                rows = overall[overall.metric == metric]
                self.assertTrue(np.allclose(rows['mean'], 30.))
                self.assertTrue((rows.n_seed_clusters == 5).all())
                self.assertTrue(np.allclose(rows.seed_min, 10.))
                self.assertTrue(np.allclose(rows.seed_max, 50.))
                # Independent draws of 40 scenario rows would give a much narrower interval.
                self.assertTrue((rows.bootstrap_high-rows.bootstrap_low > 20).all())
            self.assertTrue(np.allclose(overall[overall.metric == 'income_gini']['mean'], .2))


if __name__ == '__main__':
    unittest.main(verbosity=2)
