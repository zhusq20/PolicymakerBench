import unittest
import json
from env_v2.score import ranks
from blind_v2_2 import evaluate
from .registry import (
    ADDED,
    DRAW,
    MODELS,
    base,
    request,
    original,
    read,
    HERE,
    labels,
    records,
)
from .score import entrants, unchanged, OUT, manifest


class Tests(unittest.TestCase):
    def test_isolation(self):
        self.assertEqual(len(original()) >= 96, True)
        prompts = base.read("prompts.json")
        self.assertEqual(set(prompts), set(DRAW))
        for b in DRAW:
            for m in ADDED:
                p = request(b, m)
                self.assertEqual(
                    set(p), {"model", "messages", "reasoning_effort", "stream"}
                )
                self.assertEqual(p["messages"], prompts[b])
                self.assertEqual([v["role"] for v in p["messages"]], ["system", "user"])
                self.assertEqual(p["reasoning_effort"], "medium")

    def test_ranks(self):
        self.assertEqual(
            ranks(dict(a=1, b=3, c=3, d=None, e=None, f=0)),
            dict(a=3, b=1.5, c=1.5, d=6, e=6, f=4),
        )
        self.assertEqual(len(base.MODELS), 4)
        with entrants():
            self.assertEqual(evaluate.MODELS, MODELS)
            self.assertEqual(len(evaluate.MODELS), 6)
        self.assertEqual(len(evaluate.MODELS), 4)

    def test_no_repair(self):
        raw = json.dumps(
            dict(law=dict(owner="0", purchase="0", person="0", employer="0"), note="x")
        )
        self.assertEqual(base.decode(dict(output=raw + "}")), ("{}", ""))
        self.assertEqual(
            base.decode(dict(output="```json\n" + raw + "\n```")),
            base.decode(dict(output=raw)),
        )

    @unittest.skipUnless((HERE / "labels.json").exists(), "before sealed labels")
    def test_all_submissions(self):
        self.assertEqual(len(labels()), 144)
        self.assertEqual(
            {(b, m) for b, m, *_ in records()}, {(b, m) for b in DRAW for m in MODELS}
        )

    @unittest.skipUnless((OUT / "manifest.json").exists(), "before scoring")
    def test_original_paths(self):
        self.assertEqual(manifest(OUT), read(OUT / "manifest.json"))
        self.assertEqual(unchanged(OUT), 1680)
