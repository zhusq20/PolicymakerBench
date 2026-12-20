from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from .client import call, proxy_request
from .transport import annotate_native_claude, claude_blocks, proxy_headers, user_chunks, visible_messages

HERE = Path(__file__).parent
PILOT = HERE.parent / "pilot_results"


class CacheTransportTests(unittest.TestCase):
    def test_every_saved_prompt_is_byte_identical_after_chunking(self):
        count = 0
        for path in PILOT.glob("*/*/q*/request.json"):
            if not (path.parent / "answer.json").exists():
                continue
            messages = json.loads(path.read_text())["messages"]
            expected = deepcopy(messages)
            blocks = claude_blocks(messages)
            self.assertEqual("".join(b["text"] for b in blocks).encode(), messages[1]["content"].encode())
            self.assertEqual(sum("cache_control" in b for b in blocks), 1)
            self.assertEqual(messages, expected)
            count += 1
        self.assertEqual(count, 167)

    def test_history_blocks_are_stable_and_tail_stays_uncached(self):
        for model in ("gpt", "claude", "gemini"):
            prev = None
            for path in sorted((PILOT / model / "6550100").glob("q*/request.json")):
                if not (path.parent / "answer.json").exists():
                    continue
                chunks = user_chunks(json.loads(path.read_text())["messages"][1]["content"])
                if prev is not None:
                    self.assertEqual(chunks[:len(prev) - 1], prev[:-1])
                prev = chunks

    def test_native_annotation_preserves_even_cli_added_reminders(self):
        original = json.loads((HERE / "claude_original_q02.json").read_text())
        saved = deepcopy(original)
        updated = annotate_native_claude(original)
        self.assertEqual(visible_messages(original), visible_messages(updated))
        self.assertEqual(original, saved)
        for name in ("model", "thinking", "output_config", "tools", "max_tokens"):
            self.assertEqual(original[name], updated[name])

    def test_stream_input_alternative_changes_roles_and_must_be_rejected(self):
        old = json.loads((HERE / "claude_original_q02.json").read_text())
        new = json.loads((HERE / "claude_split_q02.json").read_text())
        self.assertNotEqual([m["role"] for m in old["messages"]], [m["role"] for m in new["messages"]])
        self.assertNotEqual(visible_messages(old), visible_messages(new))

    def test_ttl_capture_preserves_all_visible_information(self):
        old = json.loads((HERE / "claude_ttl_1h.json").read_text())
        new = json.loads((HERE / "claude_ttl_5m.json").read_text())
        self.assertEqual(visible_messages(old), visible_messages(new))
        for name in ("model", "thinking", "output_config", "tools", "max_tokens"):
            self.assertEqual(old[name], new[name])
        annotations = [b["cache_control"] for b in new["system"] + sum([m["content"] for m in new["messages"]], []) if "cache_control" in b]
        self.assertEqual(annotations, [dict(type="ephemeral")] * 3)

    def test_disabling_cache_also_changes_cli_reminders_and_is_rejected(self):
        original = json.loads((HERE / "claude_ttl_1h.json").read_text())
        disabled = json.loads((HERE / "claude_no_cache.json").read_text())
        self.assertNotEqual(visible_messages(original), visible_messages(disabled))

    def test_proxy_body_is_identical_and_routing_key_stable_within_path(self):
        config = dict(model="gemini-3-flash", max_tokens=4096, effort="medium", base_url="http://local.invalid/v1")
        keys = set()
        for path in sorted((PILOT / "gemini" / "6550100").glob("q*/request.json")):
            messages = json.loads(path.read_text())["messages"]
            before = deepcopy(messages)
            req = proxy_request(config, messages, "dummy")
            expected = dict(model=config["model"], messages=messages, stream=False,
                            max_tokens=4096, reasoning_effort="medium")
            self.assertEqual(req.data, json.dumps(expected).encode())
            keys.add(req.get_header("X-session-id"))
            self.assertEqual(before, messages)
        self.assertEqual(len(keys), 1)
        second = json.loads((PILOT / "gemini" / "6550101/q01/request.json").read_text())["messages"]
        self.assertNotIn(proxy_headers(second, config["model"])["X-Session-Id"], keys)

    def test_ttl_environment_is_restored_even_when_the_client_fails(self):
        with patch.dict(os.environ, {"CLAUDE_CODE_PROMPT_CACHE_TTL": "1h"}):
            saved = dict(os.environ)
            def fake(config, messages):
                self.assertEqual(os.environ["CLAUDE_CODE_PROMPT_CACHE_TTL"], "5m")
                self.assertEqual(os.environ["CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL"], "5m")
                raise RuntimeError("offline failure")
            with patch("governor_events_v2.cache_review.client.original_call", side_effect=fake):
                with self.assertRaisesRegex(RuntimeError, "offline failure"):
                    call(dict(provider="claude"), [])
            self.assertEqual(dict(os.environ), saved)


if __name__ == "__main__":
    unittest.main()
