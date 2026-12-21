"""Offline integration checks for the formal compact interface."""
from dataclasses import asdict
import json
import unittest

from run_compact_benchmark import make_cases, run_compact, SEEDS
from task_capital import TaskFuture
from task_model_protocol import experiment
from run_task_controls import FUTURES


class BenchmarkTests(unittest.TestCase):
    def test_complete_matched_design(self):
        templates = [dict(id=f'case{i+1:02d}', future=asdict(future)) for i, future in enumerate(FUTURES[:8])]
        cases = make_cases(templates)
        self.assertEqual(len({case['id'] for case in cases}), 40)
        for template in templates:
            group = [case for case in cases if case['scenario'] == template['id']]
            self.assertEqual([case['seed'] for case in group], SEEDS)
            self.assertTrue(all(case['future'] == template['future'] for case in group))

    def test_compact_only_and_fixed_policy_replay(self):
        case = dict(id='fixture', seed=991, future=asdict(TaskFuture('hidden_trajectory', 1., 2., 'broad')))
        seen = []

        def journal(messages):
            self.assertEqual(len(messages), 2)
            self.assertNotIn('hidden_trajectory', messages[1]['content'])
            packet = json.loads(messages[1]['content'].split('\n\nCURRENT_STATE_AND_HISTORY_SUMMARY\n')[1])
            self.assertEqual(packet['decision_for_periods'], [10*len(seen)+1, 10*len(seen)+10])
            self.assertEqual(len(packet['history']), len(seen))
            seen.append(packet)
            return '{"ai_income_tax":0,"investment_limit_to_output":null}'

        result = run_compact(case, 'fixture_model', journal)
        self.assertEqual(len(seen), 6)
        self.assertEqual(result['rows'], experiment(case, 'T00_open')['rows'])

    def test_bad_response_keeps_policy_without_retry(self):
        case = dict(id='fixture', seed=991, future=asdict(TaskFuture('fixture', 1., 2., 'concentrated')))
        replies = ['{"ai_income_tax":0.25,"investment_limit_to_output":0.1}', 'invalid'] * 3
        calls = []

        def journal(messages):
            calls.append(messages)
            return replies[len(calls)-1]

        result = run_compact(case, 'fixture_model', journal)
        self.assertEqual(len(calls), 6)
        self.assertEqual(result['invalid_decisions'], 3)
        self.assertEqual(result['rows'], experiment(case, 'T25_limit10')['rows'])
        self.assertIn('"accepted":false', calls[2][1]['content'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
