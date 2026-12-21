"""Offline checks for equal public inputs and non-resampling journals."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from governor_us_10k.comparison.run import Journal, MODELS, payload

class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.messages=[dict(role='system',content='same rules'),dict(role='user',content='same public state')]

    def test_provider_inputs_have_identical_public_content_and_budget(self):
        for model,config in MODELS.items():
            p=payload(config,self.messages,'separate-identity')
            self.assertEqual(p['tools'],[])
            self.assertNotIn('temperature',p)
            if model=='gpt':
                self.assertEqual(p['instructions'],self.messages[0]['content'])
                self.assertEqual(p['input'][0]['content'][0]['text'],self.messages[1]['content'])
                self.assertEqual(p['max_output_tokens'],4096)
            elif model=='claude':
                self.assertEqual(p['system'][0]['text'],self.messages[0]['content'])
                self.assertEqual(p['messages'][0]['content'][0]['text'],self.messages[1]['content'])
                self.assertEqual(p['max_tokens'],4096)
            else:
                self.assertEqual(p['systemInstruction']['parts'][0]['text'],self.messages[0]['content'])
                self.assertEqual(p['contents'][0]['parts'][0]['text'],self.messages[1]['content'])
                self.assertEqual(p['generationConfig']['maxOutputTokens'],4096)

    def test_malformed_truncated_reply_is_saved_replayed_and_not_resampled(self):
        with tempfile.TemporaryDirectory() as temp:
            answer=dict(served=MODELS['gpt']['model'],output='{"law":',finish='incomplete')
            with patch('governor_us_10k.comparison.run.native_send',return_value=answer) as send:
                self.assertEqual(Journal(temp,'gpt')(self.messages),answer['output'])
                self.assertEqual(Journal(temp,'gpt',replay=True)(self.messages),answer['output'])
                self.assertEqual(send.call_count,1)
            with self.assertRaisesRegex(ValueError,'Saved request changed'):
                Journal(temp,'gpt',replay=True)(self.messages+[dict(role='user',content='changed')])

    def test_unanswered_request_requires_review_and_no_automatic_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch('governor_us_10k.comparison.run.native_send',side_effect=TimeoutError('test')) as send:
                with self.assertRaises(TimeoutError):Journal(temp,'gpt')(self.messages)
                with self.assertRaisesRegex(ValueError,'Unanswered request'):Journal(temp,'gpt')(self.messages)
                self.assertEqual(send.call_count,1)
                self.assertTrue((Path(temp)/'q01/transport_error.json').exists())

if __name__=='__main__':unittest.main()
