import json
from pathlib import Path
import unittest

from governor_events_v2 import study_client as client
from governor_events_v2 import study_layout as layout

ROOT = Path(__file__).resolve().parents[1]


class ValidatedTransportTests(unittest.TestCase):
    def test_gpt_payload_matches_successful_fixed_key_batch(self):
        old = ROOT / "cache_review/codex_fixed_key_quarters_results"
        lock = json.loads((old / "lock.json").read_text())
        for pair in lock["pairs"]:
            for quarter in (31, 32):
                messages = json.loads((ROOT / "pilot_results/gemini" / str(pair["source_seed"])
                                       / f"q{quarter}/request.json").read_text())["messages"]
                built = client.payload(client.MODELS["gpt"], messages, pair["namespace"])
                built["prompt_cache_key"] = pair["prompt_cache_key"]
                self.assertEqual(built, json.loads((old / "payloads" / pair["pair"] / f"q{quarter}.json").read_text()))

    def test_public_layout_matches_all_saved_quarters_without_extra_law_history(self):
        from governor_events_v2.cache_review.prompt_layout_candidate import build as validated
        paths = list((ROOT / "pilot_results/gemini").glob("*/q*/request.json"))
        self.assertGreaterEqual(len(paths), 74)
        for path in paths:
            messages = json.loads(path.read_text())["messages"]
            self.assertEqual(layout.build(messages), validated(messages))

    def test_no_model_answers_or_keys_enter_another_paths_public_input(self):
        path = ROOT / "pilot_results/gemini/6550100/q31/request.json"
        messages = json.loads(path.read_text())["messages"]
        for name, config in client.MODELS.items():
            built = client.payload(config, messages, "identity")
            self.assertIn("CURRENT_PUBLIC_STATE_JSON", json.dumps(built))
            if name == "claude":
                markers = [m for m in built["messages"] if "cache_control" in m["content"][0]]
                self.assertEqual(len(markers), 2)
                self.assertNotIn("cache_control",built["messages"][-1]["content"][0])
            elif name == "gemini":
                self.assertTrue(all(m["parts"]==[{"text":"收到"}]
                                    for m in built["contents"] if m["role"]=="model"))


if __name__ == "__main__":
    unittest.main()
