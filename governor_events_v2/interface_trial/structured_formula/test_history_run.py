import copy
import json
from pathlib import Path
import tempfile
import unittest

from ...office import ALL, scenario
from ...protocol import DATA_MARKER, conduct
from ...study import read, write
from .. import native
from . import history_run as history
from . import trial


class ResponseHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = scenario(6550100, ALL)
        cls.original = conduct(cls.case, lambda messages: '{"law":null,"note":"Keep."}')
        cls.messages = [c["messages"] for c in cls.original["calls"]]

    def answer(self, config, note="Keep."):
        return dict(output="", calls=[dict(name="submit_policy", arguments=dict(law=None, note=note))],
                    served=config["model"])

    def test_all_providers_receive_actual_answers_and_complete_public_history(self):
        for config in native.MODELS.values():
            with self.subTest(provider=config["provider"]), tempfile.TemporaryDirectory() as tmp:
                captured = []
                def send(c, body, session):
                    captured.append(copy.deepcopy(body))
                    return self.answer(c, f"Actual response for quarter {len(captured)}.")
                journal = history.Journal(Path(tmp), config, sender=send)
                for messages in self.messages[:3]:
                    journal(messages)
                q2 = read(Path(tmp) / "q02/request.json")["messages"]
                q3 = read(Path(tmp) / "q03/request.json")["messages"]
                self.assertEqual(q3[:len(q2)], q2)
                assistants = [json.loads(m["content"]) for m in q3 if m["role"] == "assistant"]
                self.assertEqual(len(assistants), 2)
                for i, answer in enumerate(assistants, 1):
                    self.assertEqual(answer, history.visible_history(self.answer(config, f"Actual response for quarter {i}.")))
                serialized = json.dumps(captured[-1], ensure_ascii=False)
                self.assertNotIn("收到", serialized)
                self.assertIn("Actual response for quarter 1.", serialized)
                self.assertIn("Actual response for quarter 2.", serialized)
                users = [m["content"] for m in q3 if m["role"] == "user"]
                observations = [json.loads(u.split(history.layout.HISTORY, 1)[1].split("\n\n", 1)[0]) for u in users[1:]]
                original = json.loads(self.messages[2][1]["content"].split(DATA_MARKER, 1)[1])
                self.assertEqual(observations, original["observation"]["history"])
                # New history does not alter the tested submission schema/settings.
                old = trial.payload(config, trial.messages_for(self.messages[2]), journal.identity)
                self.assertEqual(old["tools"], captured[-1]["tools"])
                if config["provider"] == "claude":
                    self.assertNotIn("cache_control", captured[-1]["messages"][-1]["content"][0])

    def test_thinking_and_metadata_are_excluded_without_losing_call_arguments(self):
        public = self.answer(native.MODELS["gpt"])
        public.update(output="<thinking>PRIVATE_SENTINEL</thinking>Public text.",
                      reasoning="PRIVATE_SENTINEL", thoughtSignature="SIGNATURE_SENTINEL")
        visible = history.visible_history(public)
        self.assertEqual(visible["output"], "Public text.")
        self.assertEqual(visible["calls"], public["calls"])
        self.assertNotIn("SENTINEL", json.dumps(visible))
        public["output"] = "Public.<think>PRIVATE_SENTINEL"
        self.assertEqual(history.visible_history(public)["output"], "Public.")
        # The existing extraction also excludes provider-native reasoning blocks.
        raws = {
            "codex": dict(output=[dict(type="reasoning", text="PRIVATE_SENTINEL"),
                                  dict(type="function_call", name="submit_policy", arguments='{"law":null,"note":"Keep."}')]),
            "claude": dict(content=[dict(type="thinking", thinking="PRIVATE_SENTINEL"),
                                    dict(type="tool_use", name="submit_policy", input=dict(law=None,note="Keep."))]),
            "antigravity": dict(candidates=[dict(content=dict(parts=[dict(thought=True,text="PRIVATE_SENTINEL"),
                    dict(functionCall=dict(name="submit_policy",args=dict(law=None,note="Keep.")),thoughtSignature="SIGNATURE_SENTINEL")]))]),
        }
        for provider, raw in raws.items():
            extracted = history.visible_history(native.visible(provider, raw))
            self.assertEqual(len(extracted["calls"]), 1)
            self.assertNotIn("SENTINEL", json.dumps(extracted))

    def test_resume_replay_and_isolation(self):
        config = native.MODELS["gpt"]
        calls = []
        def sender(c, body, session):
            calls.append(body)
            return self.answer(c, f"Own response {len(calls)}.")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            first = history.Journal(path, config, sender=sender)
            for messages in self.messages[:2]:
                first(messages)
            resumed = history.Journal(path, config, sender=sender)
            for messages in self.messages[:3]:
                resumed(messages)
            self.assertEqual(len(calls), 3)
            replay = history.Journal(path, config, replay=True)
            for messages in self.messages[:3]:
                replay(messages)
            replay.check_all_used()
            self.assertEqual(resumed.turns, replay.turns)
            other = history.Journal(path / "other", config, sender=sender)
            other(self.messages[0])
            self.assertNotIn("Own response", json.dumps(calls[-1]))
            changed = read(path / "q01/answer.json")
            changed["calls"][0]["arguments"]["note"] = "Tampered history"
            write(path / "q01/answer.json", changed)
            replay = history.Journal(path, config, replay=True)
            replay(self.messages[0])
            with self.assertRaisesRegex(ValueError, "mismatch"):
                replay(self.messages[1])

    def test_pending_request_stops_and_invalid_submission_is_retained(self):
        config = native.MODELS["gpt"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            def fail(*args):
                raise OSError("transport failed")
            with self.assertRaises(OSError):
                history.Journal(path, config, sender=fail)(self.messages[0])
            with self.assertRaisesRegex(ValueError, "Unanswered request"):
                history.Journal(path, config, sender=lambda *a: self.fail("Must not retry"))(self.messages[0])
        with tempfile.TemporaryDirectory() as tmp:
            invalid = dict(output="Invalid public submission", calls=[], served=config["model"])
            journal = history.Journal(Path(tmp), config, sender=lambda *a: invalid)
            self.assertEqual(journal(self.messages[0]), "{}")
            journal(self.messages[1])
            self.assertIn("Invalid public submission", journal.turns[-1]["messages"][2]["content"])
        with self.assertRaisesRegex(ValueError, "consecutive"):
            history.conversation(self.messages[1], [])

    def test_full_term_matches_existing_engine_and_replays_offline(self):
        config = native.MODELS["gpt"]
        with tempfile.TemporaryDirectory() as tmp:
            result = history.run(Path(tmp), config, 6550100, sender=lambda *a: self.answer(config))
            self.assertEqual(result["record"], self.original["record"])
            self.assertEqual(result["score"], self.original["score"])
            self.assertEqual(len(result["calls"]), 40)
            self.assertEqual(result, history.run(Path(tmp), config, 6550100, replay=True,
                             sender=lambda *a: self.fail("Replay must not call a model")))


if __name__ == "__main__":
    unittest.main()
