import json
import random
import unittest

from env_v3.law import CHANNELS, InvalidLaw
from env_v6.law import DEFAULTS, policy
from policy_interface.instruments import CATALOG
from . import library, native, run


def bundle(*items):
    return library.LibraryLaw(json.dumps(dict(instruments=[dict(name=n, arguments=a) for n,a in items])))


class AlignmentTests(unittest.TestCase):
    def test_all_25_functions_keep_their_numeric_definitions(self):
        rand = random.Random(19)
        for name, spec in CATALOG.items():
            params = {key: 0.2 if key in ("rate", "target") else 10
                      for key,p in spec.params.items() if p.default is p.empty}
            if "cap" in params:
                params["cap"] = 100
            law = bundle((name, params))
            for _ in range(10):
                x = {k:rand.uniform(1,100) for k in set(DEFAULTS)|set(CHANNELS[spec.channel])}
                for k in ("hire", "lost", "first", "staff", "software"):
                    if k in x:
                        x[k] = rand.choice((0,1))
                args = {key:params.get(key, float("inf") if p.default is None else p.default)
                        for key,p in spec.params.items()}
                expected = spec.compute(x, **args)
                if spec.channel == "owner":
                    expected += -0.1*x["div"] if name == "dividend_tax" else 0 if name == "dividend_surtax" else 0.2*x["div"]
                actual = law.call(spec.channel, {k:x[k] for k in DEFAULTS}, *(x[k] for k in CHANNELS[spec.channel]))
                self.assertAlmostEqual(actual, expected, places=9, msg=name)

    def test_debt_feedback_purchase_50_and_common_formulas(self):
        law = bundle(("automation_tax", {"rate":50}), ("ubi", {"amount":80,
            "when":[dict(field="pay",op="==",value=0)],
            "scale":dict(field="debt",lower=0,upper=0.5,start=1,end=0)}))
        stats = DEFAULTS | dict(debt=0.25)
        self.assertEqual(law.call("purchase",stats,1000,1,0),50)
        self.assertEqual(law.call("purchase",stats,1000,1,1),0)
        self.assertEqual(law.call("person",stats,1000,0,1),40)
        self.assertEqual(law.call("person",stats,1000,100,1),0)
        with self.assertRaises(InvalidLaw):
            bundle(("automation_tax",{"rate":50.1}))

    def test_illegal_fields_and_arguments_are_not_silently_fixed(self):
        for name,args in [("ubi",{"amount":-1}), ("ubi",{"amount":"100"}),
                          ("ubi",{"amount":10,"rate":0.1}),
                          ("ubi",{"amount":10,"when":[dict(field="future",op=">",value=0)]})]:
            with self.assertRaises(InvalidLaw):
                bundle((name,args))

    def test_protocol_rejections_and_no_private_data_persisted(self):
        result = native.visible("claude",dict(model="test",content=[dict(type="thinking",thinking="PRIVATE_SENTINEL"),
            dict(type="tool_use",name="submit_policy",input=dict(action="keep",instruments=[],note="Keep."))]))
        self.assertNotIn("PRIVATE_SENTINEL",json.dumps(result))
        self.assertEqual(run.decode_answer("tools",result),(None,None,None))
        self.assertEqual(run.decode_answer("formula",dict(output="not JSON",calls=[]))[1],"format")
        self.assertEqual(run.decode_answer("formula",dict(output=json.dumps(dict(law=dict(purchase="future",employer="0",person="0",owner="0"),note="x")),calls=[]))[1],"policy_validation")

    def test_same_public_start_and_same_settlement(self):
        formula = policy(purchase="0.2 if staff == 0 else 0", person="80 if pay == 0 else 0", owner="0.2*div")
        tool = dict(action="replace",instruments=[dict(name="automation_tax",arguments=dict(rate=0.2)),
            dict(name="ubi",arguments=dict(amount=80,when=[dict(field="pay",op="==",value=0)]))],note="Test.")
        job = dict(seed=6550100,quarter=8,arm="formula")
        a = run.evaluate(job,dict(output=json.dumps(dict(law=json.loads(formula.source),note="Test.")),calls=[]))
        b = run.evaluate(job|dict(arm="tools"),dict(output="",calls=[dict(name="submit_policy",arguments=tool)]))
        self.assertEqual(a["target_record"],b["target_record"])
        self.assertTrue(a["starting_public_state_matches"])
        self.assertFalse(a["interface_error"])

    def test_initial_runtime_error_is_counted(self):
        bad = dict(purchase="1/0",employer="0",person="0",owner="0.2*div")
        result = run.evaluate(dict(seed=6550100,quarter=1,arm="formula"),
            dict(output=json.dumps(dict(law=bad,note="x")),calls=[]))
        self.assertTrue(result["interface_error"])
        self.assertEqual(result["error_class"],"runtime")


if __name__ == "__main__":
    unittest.main()
