import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import task_model_protocol  # initialize the same repository imports as the runner
from task_budget_client import BudgetJournal,MODELS
from governor_us_10k.comparison.run import read

MESSAGES=[dict(role='system',content='Return the requested JSON.'),dict(role='user',content='Choose a policy.')]


class JournalTests(unittest.TestCase):
    def answer(self,config,body,session):
        self.assertEqual(body['model'],config['model'])
        self.assertEqual(body['tools'],[])
        return dict(output='{"ai_income_tax":0,"investment_limit_to_output":null}',served=config['model'],
            tokens=dict(input=10,output=8,cached=0,total=18),finish='completed',elapsed_seconds=.01)

    def test_each_model_saved_and_replayed_without_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            for model in MODELS:
                folder=Path(temporary)/model
                with patch('task_budget_client.native_send',side_effect=self.answer) as sender:
                    response=BudgetJournal(folder,model)(MESSAGES)
                    self.assertEqual(sender.call_count,1)
                with patch('task_budget_client.native_send',side_effect=AssertionError('must not call')):
                    self.assertEqual(BudgetJournal(folder,model,replay=True)(MESSAGES),response)
                self.assertEqual(read(folder/'transport.json')['config'],MODELS[model])

    def test_changed_saved_request_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch('task_budget_client.native_send',side_effect=self.answer):BudgetJournal(temporary,'haiku55')(MESSAGES)
            with self.assertRaisesRegex(ValueError,'Saved request changed'):
                BudgetJournal(temporary,'haiku55',replay=True)(MESSAGES+[dict(role='user',content='different')])

    def test_transport_failure_cannot_be_silently_resampled(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch('task_budget_client.native_send',side_effect=RuntimeError('fixture transport error')) as sender:
                with self.assertRaises(RuntimeError):BudgetJournal(temporary,'gpt6_sol')(MESSAGES)
                with self.assertRaisesRegex(ValueError,'transport review'):BudgetJournal(temporary,'gpt6_sol')(MESSAGES)
                self.assertEqual(sender.call_count,1)

    def test_wrong_served_model_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch('task_budget_client.native_send',return_value=dict(served='other-model')):
                with self.assertRaisesRegex(ValueError,'Returned model differs'):BudgetJournal(temporary,'gpt56_sol')(MESSAGES)


if __name__=='__main__':unittest.main(verbosity=2)
