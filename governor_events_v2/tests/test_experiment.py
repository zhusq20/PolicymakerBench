import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from governor_events_v2.clients import claude_reply, proxy_reply
from governor_events_v2.experiment import Journal, read, replay, write
from governor_events_v2.office import ALL, scenario
from governor_events_v2.protocol import conduct


class CollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = scenario(6550100, ALL)
        cls.config = dict(provider="test", model="test")

    def test_interrupted_run_resumes_without_resampling_saved_answers(self):
        calls = []

        def sender(config, messages):
            calls.append(messages)
            if len(calls) == 4:
                raise OSError("simulated transport failure")
            return dict(output='{"law":null,"note":"Keep current law."}', served="test")

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp)
            with self.assertRaises(OSError):
                conduct(self.case, Journal(path, self.config, sender=sender))
            with self.assertRaisesRegex(ValueError, "Unanswered request"):
                conduct(self.case, Journal(path, self.config, sender=sender))
            self.assertEqual(len(calls), 4)
            result = conduct(self.case, Journal(path, self.config, sender=sender, retry_pending=True))
            self.assertEqual(len(calls), 41)  # 40 sampled answers plus one failed request
            self.assertEqual(result, replay(path, self.case, self.config))
            self.assertEqual(result["score"]["gain_weeks"], 0)
            self.assertEqual(read(path / "q04/attempt-001.json")["state"], "transport_error")
            self.assertEqual(read(path / "q04/attempt-002.json")["state"], "saved")
            inp = path / "q01/request.json"
            data = read(inp)
            data["messages"][0]["content"] += "corruption"
            write(inp, data)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                replay(path, self.case, self.config)

    def test_invalid_initial_answer_is_preserved_and_replayed(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp)
            result = conduct(self.case, Journal(path, self.config,
                             sender=lambda c, m: dict(output="bad JSON", served="test")))
            self.assertEqual(result["status"], "INVALID")
            self.assertEqual(result, replay(path, self.case, self.config))
            self.assertEqual(read(path / "q01/answer.json")["output"], "bad JSON")

    def test_extra_saved_answer_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp)
            conduct(self.case, Journal(path, self.config,
                    sender=lambda c, m: dict(output="bad JSON", served="test")))
            write(path / "q02/answer.json", dict(output="extra", served="test"))
            with self.assertRaisesRegex(ValueError, "Unused"):
                replay(path, self.case, self.config)

    def test_proxy_response_excludes_private_reasoning_and_detects_model_change(self):
        raw = dict(model="gemini-test", choices=[dict(finish_reason="stop", message=dict(
            content='{"law":null,"note":"Keep."}', reasoning_content="PRIVATE_SENTINEL"))])
        result = proxy_reply(raw, "gemini-test")
        self.assertNotIn("PRIVATE_SENTINEL", json.dumps(result))
        with self.assertRaises(RuntimeError):
            proxy_reply(raw, "other")
        raw["choices"][0]["message"]["tool_calls"] = [dict(id="test")]
        with self.assertRaises(RuntimeError):
            proxy_reply(raw, "gemini-test")

    def test_claude_requires_one_turn_one_model_and_no_tools(self):
        raw = dict(subtype="success", result="{}", num_turns=1,
                   modelUsage={"claude-test": {}}, permission_denials=[])
        self.assertEqual(claude_reply(raw, "sonnet")["served"], "claude-test")
        with self.assertRaises(RuntimeError):
            claude_reply(raw, "claude-other")
        raw["num_turns"] = 2
        with self.assertRaises(RuntimeError):
            claude_reply(raw, "sonnet")


if __name__ == "__main__":
    unittest.main()
