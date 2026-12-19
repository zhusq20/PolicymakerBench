"""Local tests use development cases only. No inference or score selection."""

import json
import tempfile
import unittest
from pathlib import Path
from env_v2.score import ranks, aggregate
from env_v2_2.scenarios import generate
from env_v2_2.experiment import read_lock
from env_v2_2.engine import replay
from env_v2_2.law import Law, InvalidLaw
from .trial import prompt, decode, MODELS, verify
from .evaluate import details, run, combine, diff, bootstrap


class TestTrial(unittest.TestCase):
    def setUp(self):
        self.case = generate("technology", 52500)
        self.w = self.case["worlds"][0]
        self.sources = read_lock()["policies"]["controls"]
        self.law = Law(self.sources["current"])

    def test_seal(self):
        verify()

    def test_public(self):
        p = prompt(self.w)
        s = str(p)
        for forbidden in [
            "52500",
            "自动法",
            "技术降价",
            "四项同时",
            "0.76",
            "firms",
            "difficulty",
            "最优固定",
            "候选",
            '"price":',
            '"orders":',
            '"closure":',
            '"seed":',
            *MODELS,
        ]:
            self.assertNotIn(forbidden, s)
        for required in [
            "owner",
            "purchase",
            "employer",
            "person",
            "profit_share",
            "wage_share",
            "weekly_cap",
            "published",
        ]:
            self.assertIn(required, s)
        self.assertEqual(p, prompt(dict(self.w, firms=[])))

    def test_laws(self):
        src = self.sources["current"]
        draft = '{"law":' + src + ',"note":"demo"}'
        obj, note = decode(dict(output="\n```json\n" + draft + "\n```\n"))
        self.assertEqual(json.loads(obj), json.loads(src))
        self.assertEqual(note, "demo")
        for x in [
            draft + draft,
            src,
            '{"law":{},"law":' + src + "}",
            draft.replace("0.2*div", "pay"),
        ]:
            with self.assertRaises(InvalidLaw):
                Law(decode(dict(output=x))[0])

    def test_units(self):
        paths = [replay(self.w, p, self.law) for p in self.case["paths"]]
        self.assertEqual(paths[0]["rows"][:5], paths[1]["rows"][:5])
        x = combine([details(self.w, p) for p in paths], (0, 1))
        self.assertEqual(len(x["low_ids"]), 9)
        self.assertAlmostEqual(x["utility"], aggregate(paths))
        self.assertAlmostEqual(x["output"], sum(p["output"] for p in paths) / 200)
        self.assertEqual(diff(x, x)["joint"], 0)
        self.assertEqual(diff(x, x)["low_harmed"], 0)
        self.assertIsNone(
            combine([details(self.w, paths[0]), {"status": "INVALID"}], (0, 1))
        )

    def test_failures(self):
        laws = {("B01", m): self.law.source for m in MODELS}
        laws["B01", "Terra"] = "{}"
        with tempfile.TemporaryDirectory() as tmp:
            p = run({"B01": self.case}, laws, Path(tmp))["B01"]
        self.assertEqual(
            ranks({m: aggregate(p[m]) for m in MODELS}),
            {"Astra": 2, "Sol": 2, "Luna": 2, "Terra": 4},
        )
        self.assertEqual(bootstrap({"B01": 0, "B13": 0}), [0, 0])
        self.assertIsNone(bootstrap({}))


if __name__ == "__main__":
    unittest.main()
