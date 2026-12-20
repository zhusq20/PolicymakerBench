import copy
import json
import unittest

from .. import run as previous, native, score as old_score
from ...protocol import DATA_MARKER
from . import trial


class StructuredFormulaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved=previous.read(previous.OUT/"payloads/gpt/6550100/q10/formula.json")

    def test_public_input_and_formula_rules_unchanged(self):
        original=self.saved["messages"]
        changed=trial.messages_for(original)
        self.assertEqual(changed[1]["content"].split(DATA_MARKER,1)[1],original[1]["content"].split(DATA_MARKER,1)[1])
        grammar=lambda text:text.split("Allowed expressions",1)[1].split("Example",1)[0]
        self.assertEqual(grammar(changed[1]["content"]),grammar(original[1]["content"]))
        self.assertNotIn("Return only one JSON",changed[1]["content"])

    def test_native_settings_match_prior_tool_arm(self):
        messages=trial.messages_for(self.saved["messages"])
        for config in native.MODELS.values():
            before=native.payload(config,messages,"test-id","tools")
            after=trial.payload(config,messages,"test-id")
            a,b=copy.deepcopy(before),copy.deepcopy(after)
            a.pop("tools");b.pop("tools")
            self.assertEqual(a,b)
            self.assertIn('"law"',json.dumps(after["tools"]))
            self.assertNotIn('"instruments"',json.dumps(after["tools"]))

    def test_null_keeps_and_call_errors_stay_errors(self):
        args=dict(law=None,note="Keep.")
        good=dict(output="",calls=[dict(name="submit_policy",arguments=args)])
        self.assertIsNone(json.loads(trial.unwrap(good)["output"])["law"])
        self.assertEqual(trial.intent(good),"keep")
        self.assertEqual(trial.assess(dict(quarter=10,seed=6550100),dict(output=json.dumps(args),calls=[]))["error_class"],"format")
        wrong=dict(output="",calls=[dict(name="submit_policy",arguments=args|dict(fund=None))])
        self.assertEqual(trial.assess(dict(quarter=10,seed=6550100),wrong)["error_class"],"format")

    def test_duplicate_arguments_and_invalid_formula_rejected(self):
        duplicate=dict(output="",calls=[dict(name="submit_policy",arguments='{"law":null,"note":"x","note":"y"}')])
        self.assertEqual(trial.assess(dict(quarter=10,seed=6550100),duplicate)["error_class"],"format")
        args=dict(law=dict(purchase="0",employer="0",person="1 if pay == 0 and old > 0 else 0",owner="0.2*div"),note="x")
        wrong=dict(output="",calls=[dict(name="submit_policy",arguments=args)])
        self.assertEqual(trial.assess(dict(quarter=10,seed=6550100),wrong)["error_class"],"policy_validation")

    def test_identical_formula_has_identical_economic_result(self):
        args=dict(law=dict(purchase="0.2 if staff == 0 else 0",employer="0",person="80 if pay == 0 else 0",owner="0.2*div"),note="x")
        job=dict(seed=6550100,quarter=8)
        a=old_score.assess(job|dict(arm="formula"),dict(output=json.dumps(args),calls=[]))
        b=trial.assess(job,dict(output="",calls=[dict(name="submit_policy",arguments=args)]))
        self.assertEqual(a,b)
        self.assertTrue(b["starting_public_state_matches"])


if __name__=="__main__":
    unittest.main()
