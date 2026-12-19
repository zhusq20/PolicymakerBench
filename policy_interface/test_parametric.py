"""Test policy selection, progressive schedules, taxes actually paid, and isolation."""

import json
import unittest

from blind_oligopoly import trial
from env_v3.law import DEFAULTS, InvalidLaw, policy
from env_v5 import engine
from env_v5_1.oligopoly.protocol import submission as legacy
from .instruments import CATALOG
from .parameters import ParameterLaw
from .parametric import prompt, tool_definitions
from .parametric_market import ELASTICITY, burden, firm_close, settle, submission
from .protocol import conduct
from .validate import EXAMPLE


class ParameterTests(unittest.TestCase):
    def test_continuous_tax(self):
        for rate in (0, .000123, .254321, .35, .501, .93725, 1):
            total = ParameterLaw(f"dividend_tax(rate={rate})")
            extra = ParameterLaw(f"dividend_surtax(rate={rate})")
            self.assertAlmostEqual(total.call("owner", DEFAULTS, 1000), 1000 * rate)
            self.assertAlmostEqual(extra.call("owner", DEFAULTS, 1000), 900 * rate)
            self.assertEqual(130000 + settle(total, DEFAULTS, "owner", (1000,)),
                             round(1300000 * rate))
            self.assertEqual(130000 + settle(extra, DEFAULTS, "owner", (1000,)),
                             round(1300000 * (.1 + .9 * rate)))

    def test_every_cent(self):
        full = ParameterLaw("dividend_surtax(rate=1)")
        for cents in range(10001):
            delta = settle(full, DEFAULTS, "owner", (cents / 1300,))
            self.assertEqual(round(cents * .1) + delta, cents)

    def test_bands_credit_limits(self):
        law = ParameterLaw("dividend_tax(rate=.2,upper=500)\n"
                           "dividend_tax(rate=.61,lower=500)\ndividend_credit(amount=40)")
        self.assertEqual(law.call("owner", DEFAULTS, 600), 121)
        self.assertEqual(settle(law, DEFAULTS, "owner", (50,)), -6500)
        high = ParameterLaw("dividend_tax(rate=.74)\ndividend_tax(rate=.67)")
        self.assertEqual(settle(high, DEFAULTS, "owner", (10,)), 11700)

    def test_conditions(self):
        law = ParameterLaw('worker_grant(amount=100,when="pay == 0 & u >= 0.1",'
                           'scale=ai_share:0.2:0.8:0.5:1.5)')
        for share, amount in ((0, 50), (.2, 50), (.5, 100), (.8, 150), (1, 150)):
            stats = dict(DEFAULTS, ai_share=share)
            self.assertAlmostEqual(law.call("person", stats, 900, 0, 1), amount)
            self.assertEqual(law.call("person", stats, 900, 500, 1), 0)
            self.assertEqual(law.call("person", stats, 0, 0, 0), 0)
        self.assertEqual(law.call("person", dict(DEFAULTS, u=.09), 900, 0, 1), 0)

    def test_all_functions(self):
        examples = {
            "owner": ((1000,), {"dividend_tax": 100, "dividend_surtax": 90,
                                "dividend_credit": 160}),
            "purchase": ((900, 1, 0), {"automation_tax": .1, "assisted_tax": 0}),
            "employer": ((500, 200, 1, 1, 0, 1),
                         {"payroll_subsidy": 50, "hiring": 90, "retention": 0,
                          "payroll_levy": 0, "training": 0, "tool_grant": 20,
                          "adoption_grant": 60}),
            "person": ((900, 500, 1),
                       {"ubi": 40, "worker_grant": 40, "nonemployment": 0,
                        "replacement": 0, "wage_insurance": 40, "income_floor": 0,
                        "employment_bonus": 40,
                        "earned_credit": 30, "wage_tax": -50, "wage_credit": 50}),
            "fund": ((100,), {"public_investment": .06, "public_budget": .4,
                              "ownership_target": .4}),
        }
        params = dict(rate=.1, amount=40, target=.4, threshold=400, cap=40,
                      taper=.1, reserve=40)
        tested = set()
        for channel, (args, expected) in examples.items():
            for name, value in expected.items():
                with self.subTest(name=name):
                    arguments = {k: v for k, v in params.items() if k in CATALOG[name].params}
                    law = ParameterLaw([dict(name=name, arguments=arguments)])
                    self.assertAlmostEqual(law.call(channel, DEFAULTS, *args), value)
                    self.assertEqual(ParameterLaw(law.source).digest, law.digest)
                    tested.add(name)
        self.assertEqual(tested, set(CATALOG))

    def test_invalid_inputs(self):
        for bad in ("", "keep()", "current()\nubi(amount=1)", "other(rate=0.1)",
                    "dividend_tax(rate=1.00001)", "ubi(amount=-1)", "ubi()",
                    "ubi(amount=1,amount=2)", "ubi(amount=__import__('x'))",
                    "ubi(amount=1,when=div>0)", "ubi(amount=1,scale=secret:0:1:0:1)",
                    "dividend_tax(rate=.1)\ndividend_surtax(rate=.1)",
                    "wage_tax(rate=.1,lower=200,upper=100)", "training(rate=nan)",
                    "automation_tax(rate=.51)", "ubi(amount=1,scale=u:1:1:0:1)",
                    "purchase_tax(rate=.1)", "purchase_relief(rate=.1)",
                    "negative_income_tax(amount=1,rate=.1)", "training(rate=.81)",
                    "training(rate=.9,when=u>=0.1)",
                    "ubi(amount=1)\n" * 65, [{"name": "ubi", "arguments": {"amount": True}}],
                    '[{"name":"ubi","arguments":{"amount":1,"amount":2}}]'):
            with self.subTest(bad=bad), self.assertRaises(InvalidLaw):
                ParameterLaw(bad)

    def test_wrapping_without_content(self):
        plain = ParameterLaw("dividend_tax(rate=0.3)\nincome_floor(amount=120,taper=0.2)")
        for reply in ("```\ndividend_tax(rate=0.3)\nincome_floor(amount=120,taper=0.2)\n```",
                      "- dividend_tax(rate=0.3)\n- income_floor(amount=120,taper=0.2)",
                      "1. dividend_tax(rate=0.3);\n2) income_floor(amount=120, taper=0.2,)",
                      "`dividend_tax(rate=0.3)`; income_floor（amount=120，taper=0.2）",
                      "dividend_tax(rate=0.3,upper=不限)\nincome_floor(amount=120,taper=0.2)",
                      "dividend_tax(rate=0.3,upper=None,when=null)\n"
                      "income_floor(amount=120,taper=0.2,disregard=none)",
                      '```json\n[{"name":"dividend_tax","arguments":{"rate":0.3,"upper":null,'
                      '"when":"","scale":null}},\n{"name":"income_floor",'
                      '"arguments":{"amount":120,"taper":0.2}}]\n```'):
            with self.subTest(reply=reply):
                self.assertEqual(ParameterLaw(reply).source, plain.source)
                with self.assertRaises(InvalidLaw):
                    ParameterLaw(reply, strict=True)
        self.assertEqual(ParameterLaw('{"name":"current"}').source, "current()")
        self.assertEqual(ParameterLaw(plain.source, strict=True), plain)

    def test_tidying_never_guesses(self):
        for bad in ("ubi(amount=50)  # basic income", "政策如下\nubi(amount=50)", "ubi(50)",
                    "dividend_tax(rate=41%)", "UBI(amount=50)", "ubi(amount=None)",
                    "ubi(amount=inf)", "dividend_tax(rate=0.3,lower=inf)",
                    "ubi(amount=50,when=pay==0 and u>=0.1)", "ubi(amount=50,when=pay<old)",
                    '[{"name":"ubi","arguments":{"amount":null}}]',
                    '[{"id":"c1","name":"ubi","arguments":{"amount":50}}]',
                    '[{"name":"ubi","parameters":{"amount":50}}]'):
            with self.subTest(bad=bad), self.assertRaises(InvalidLaw):
                ParameterLaw(bad)

    def test_removed_functions_have_equivalents(self):
        stats = dict(DEFAULTS, u=.3)
        both = ParameterLaw("automation_tax(rate=.2)\nassisted_tax(rate=.2)")
        for staff in (0, 1):
            self.assertEqual(both.call("purchase", stats, 900, 1, staff), .2)
        nit = ParameterLaw("ubi(amount=300)\nwage_tax(rate=.5)")
        for pay in (0, 400, 1000):
            self.assertEqual(nit.call("person", stats, 900, pay, 1), 300 - .5 * pay)
        # Only a ceiling that nothing in the channel can offset is refused.
        self.assertEqual(len(CATALOG), 25)
        self.assertEqual({k for k, v in CATALOG.items() if v.limits}, {"training"})
        ParameterLaw("training(rate=1,scale=u:0:1:0.2:0.8)")
        ParameterLaw("wage_tax(rate=.9)\npayroll_levy(rate=.6)")

    def test_native_schema(self):
        tools = {tool["name"]: tool for tool in tool_definitions()}
        self.assertEqual(set(tools), set(CATALOG) | {"current"})
        self.assertEqual(tools["dividend_tax"]["parameters"]["properties"]["rate"]["maximum"], 1)
        self.assertIn("0.8", tools["training"]["description"])
        when = tools["worker_grant"]["parameters"]["properties"]["when"]["description"]
        self.assertIn("pay", when)
        self.assertNotIn("div", when)
        self.assertTrue(json.dumps(tool_definitions(revision=True), allow_nan=False))
        native = [{"name": "dividend_tax", "arguments": '{"rate":0.413}'}]
        self.assertEqual(ParameterLaw(native), ParameterLaw("dividend_tax(rate=0.413)"))


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = trial.verify()[0]["F01"]
        cls.world = cls.case["worlds"][0]

    def test_real_ledger_and_isolation(self):
        paths = self.case["paths"]
        before = engine.settle
        high = submission("dividend_tax(rate=0.81237)", self.world, paths)
        self.assertIs(engine.settle, before)
        for path in high:
            self.assertEqual(path["status"], "FEASIBLE")
            for row in path["rows"]:
                for h in row["households"]:
                    self.assertEqual(h["dividend_tax"], round(.81237 * h["dividend"]))
        old = legacy(policy().source, self.world, paths)
        new = submission("current()", self.world, paths)
        self.assertEqual([r["rows"] for r in old], [r["rows"] for r in new])

    def test_payout_follows_dividend_tax(self):
        from env_v2.engine import firm_close as sealed
        for args in ((26000, 455000, 91234, True, 20800, .6, 260000),
                     (900000, 455000, 400001, True, 20800, .6, 260000),
                     (26000, 455000, -5000, False, 0, .6, 260000)):
            self.assertEqual(firm_close(.8)(*args), sealed(*args))
        people = [dict(dividend=1300000), dict(dividend=130000), dict(dividend=0)]
        for source, share in (("current()", .3), ("dividend_tax(rate=0.55)", .55),
                              ("dividend_surtax(rate=0.5)", .55),
                              ("dividend_tax(rate=0.5,lower=100)", .409091),
                              ("dividend_credit(amount=1000)", 0)):
            self.assertEqual(burden(ParameterLaw(source), DEFAULTS, people), share)
        self.assertIsNone(burden(ParameterLaw("current()"), DEFAULTS, [dict(dividend=0)]))

        paths = self.case["paths"]
        fixed = submission("dividend_tax(rate=0.6)", self.world, paths, payout_elasticity=0)
        moved = submission("dividend_tax(rate=0.6)", self.world, paths)
        lower = submission("dividend_tax(rate=0.15)", self.world, paths)
        for a, b, c in zip(fixed, moved, lower):
            self.assertNotIn("dividend_response", a)
            self.assertEqual([x["q"] for x in b["dividend_response"]], list(range(1, 21)))
            first = b["dividend_response"][0]
            self.assertEqual(first["burden"], .6)
            self.assertAlmostEqual(first["firms"], .8 * (.4 / .7) ** ELASTICITY)
            self.assertAlmostEqual(first["providers"],
                                   self.world["payout_rate"] * (.4 / .7) ** ELASTICITY)
            self.assertEqual(c["dividend_response"][0]["firms"], 1)
            paid = [sum(h["dividend"] for h in r["households"]) for r in a["rows"]]
            kept = [sum(h["dividend"] for h in r["households"]) for r in b["rows"]]
            self.assertLess(kept[0], paid[0])
            for row in b["rows"]:
                for h in row["households"]:
                    self.assertEqual(h["dividend_tax"], round(.6 * h["dividend"]))
        none = submission("dividend_tax(rate=1)", self.world, paths)
        for path in none:
            self.assertEqual(sum(h["dividend"] for r in path["rows"] for h in r["households"]), 0)
        with self.assertRaises(ValueError):
            submission("current()", self.world, paths, payout_elasticity=-1)

    def test_prompt(self):
        body = prompt(self.world, "legacy", "home")[1]["content"]
        self.assertNotIn("0.35*div", body)
        self.assertNotIn("请仅输出一个JSON对象", body)
        for name in CATALOG:
            self.assertIn(name + "(", body)
        self.assertEqual(ParameterLaw(EXAMPLE).dividend_mode, "dividend_tax")
        self.assertIn(f"的{ELASTICITY:g}次方", body)
        self.assertNotIn("实际分红比例", prompt(self.world, "legacy", "home",
                                           payout_elasticity=0)[1]["content"])

    def test_independent_paths_and_keep(self):
        keep = [dict(name="keep", arguments={})]
        answers = iter(["current()", "dividend_tax(rate=0.77)", keep, "keep()",
                        "keep()", "dividend_surtax(rate=1)", "keep()"])
        run = conduct(self.case, "legacy", "home", lambda _: next(answers),
                      interface="parametric", sequential=True)
        self.assertEqual(len(run["calls"]), 7)
        left, right = run["paths"]
        self.assertEqual(left["rows"][:5], right["rows"][:5])
        self.assertEqual(left["decisions"][-1]["source"], "dividend_tax(rate=0.77)")
        self.assertEqual(right["decisions"][1]["source"], "current()")
        self.assertEqual(right["decisions"][-1]["source"], "dividend_surtax(rate=1)")

    def test_invalid_not_retried(self):
        for initial in ("keep()", "ubi(amount=inf)"):
            run = conduct(self.case, "legacy", "home", lambda _: initial,
                          interface="parametric", sequential=True)
            self.assertEqual(len(run["calls"]), 1)
            self.assertEqual([p["status"] for p in run["paths"]], ["INVALID"] * 2)
        answers = iter(["current()", "bad()", "keep()", "keep()", "keep()"])
        run = conduct(self.case, "legacy", "home", lambda _: next(answers),
                      interface="parametric", sequential=True, strict=True)
        self.assertEqual([p["status"] for p in run["paths"]], ["INVALID", "FEASIBLE"])
        self.assertEqual(run["paths"][0]["q"], 7)

    def test_rejected_revision_keeps_law(self):
        first = "dividend_tax(rate=0.77)"
        answers = iter([first, "bad()", "ubi(50)", "keep()", "keep()", "keep()", "keep()"])
        run = conduct(self.case, "legacy", "home", lambda _: next(answers),
                      interface="parametric", sequential=True)
        fixed = conduct(self.case, "legacy", "home", lambda _: first,
                        interface="parametric")
        self.assertEqual([c["status"] for c in run["calls"]],
                         ["configured", "rejected", "rejected"] + ["kept"] * 4)
        self.assertEqual({d["source"] for p in run["paths"] for d in p["decisions"]}, {first})
        self.assertEqual([p["rows"] for p in run["paths"]], [p["rows"] for p in fixed["paths"]])
        self.assertEqual(run["score"], fixed["score"])
        self.assertIn("沿用当前法", run["calls"][0]["messages"][1]["content"])
        self.assertNotIn("沿用当前法", fixed["calls"][0]["messages"][1]["content"])

    def test_normalized_mark(self):
        answers = iter(["```\ncurrent()\n```", "keep()", "- keep()", "ubi(amount=1,)",
                        "keep()", "keep()", "keep()"])
        run = conduct(self.case, "legacy", "home", lambda _: next(answers),
                      interface="parametric", sequential=True)
        self.assertEqual([c["normalized"] for c in run["calls"]],
                         [True, False, True, True, False, False, False])
        strict = conduct(self.case, "legacy", "home", lambda _: "```\ncurrent()\n```",
                         interface="parametric", strict=True)
        self.assertEqual([p["status"] for p in strict["paths"]], ["INVALID"] * 2)
