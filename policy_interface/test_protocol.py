import itertools
import json
import unittest

from blind_oligopoly import trial
from env_v3.law import InvalidLaw, policy
from env_v5_1.oligopoly.protocol import submission
from .protocol import MENU, conduct, free_form, select


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = trial.verify()[0]["R01"]
        cls.reply = json.dumps({"law": json.loads(policy().source), "note": "含 }"})

    def test_brace_only(self):
        source = trial.decode(self.reply)
        self.assertEqual(free_form(self.reply), (source, "original"))
        self.assertEqual(free_form(self.reply + " \n} "), (source, "extra_brace"))
        for bad in (None, self.reply[:-1], self.reply + "}}", self.reply + "x}",
                    self.reply + self.reply, self.reply.replace('"purchase":', '"purchase":"0","purchase":') + "}",
                    self.reply.replace("0.2*div", "x") + "}"):
            self.assertEqual(free_form(bad)[1], "invalid")

    def test_menu(self):
        self.assertEqual(select("0 0 0 0 0").source, policy().source)
        for bad in ("0000", "000000", "90000", "00000}", "00000 because", None, 0):
            with self.assertRaises(InvalidLaw):
                select(bad)
        codes = itertools.product(*(range(len(opts)) for opts in MENU.values()))
        self.assertEqual(len({select("".join(map(str, code))).digest for code in codes}), 1280)

    def test_two_futures(self):
        case = self.case
        ref = submission(policy().source, case["worlds"][0], case["paths"])
        for interface, reply in (("free_form", self.reply + "}"), ("menu", "00000")):
            run = conduct(case, "legacy", "home", lambda _: reply,
                          interface=interface, sequential=True)
            self.assertEqual(len(run["calls"]), 7)
            for actual, expected in zip(run["paths"], ref, strict=True):
                self.assertEqual(actual["rows"], expected["rows"])
                self.assertEqual(actual["status"], "FEASIBLE")

    def test_menu_revision(self):
        codes = iter(["00000", "20000", "00000", "10000", "00000", "00000", "00000"])
        run = conduct(self.case, "legacy", "home", lambda _: next(codes),
                      interface="menu", sequential=True)
        texts = [c["messages"][1]["content"] for c in run["calls"]]
        self.assertEqual(len(texts), 7)
        for text in texts:
            self.assertNotIn("请仅输出一个JSON对象", text)
            self.assertIn("政策菜单", text)
        self.assertIn('"law":"20000"', texts[2])
        self.assertIn('"law":"00000"', texts[4])
        self.assertNotIn('"law":"10000"', texts[4])

    def test_no_retry(self):
        run = conduct(self.case, "legacy", "home", lambda _: "99999",
                      interface="menu", sequential=True)
        self.assertEqual(len(run["calls"]), 1)
        self.assertEqual([r["status"] for r in run["paths"]], ["INVALID"] * 2)
