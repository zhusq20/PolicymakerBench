"""Regression, counterfactual, information and release integrity tests."""
import copy
import json
import math
import unittest
from collections import Counter

from env_v3.law import DEFAULTS, InvalidLaw, policy
from env_v3_1.audit import audit
from env_v3_1.engine import replay, submission
from env_v3_1.production import retention_hours
from env_v3_1.protocol import conduct, decode, prompt
from env_v3_1.scenarios import DEV, TEST, challenge, generate, panel
from env_v3_1.score import PROFILES, effect, evaluate, feedback, local_pair
from replay_v3_1 import calibrate, develop
from replay_v3_1.common import HERE, read
from replay_v3_1.witness import compare


class Mechanisms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = generate("technology",94173100,pooled=0,ai_pooled=0)
        cls.w = cls.case["worlds"][0]
        cls.paths = cls.case["paths"]
        cls.law = policy(person="150*lost if pay==0 else -.25*pay")
        cls.results = submission(cls.law.source, cls.w, cls.paths)

    def test_phantom_salary(self):
        row = compare(self.case)
        self.assertGreater(row["old_cev"],10)
        self.assertEqual(row["old_accounts_equal"],1)
        self.assertEqual(row["old_wage_hits"],0)
        self.assertEqual(row["new_changed_labels"],0)
        for p in PROFILES:
            self.assertEqual(row["new_"+p+"_cev"],0)

    def test_no_label_benefit(self):
        changed = copy.deepcopy(self.results)
        for path in changed:
            for row in path["rows"]:
                for h in row["households"]:
                    h["searching"] = not h["searching"]
        for p in PROFILES:
            self.assertEqual(evaluate(self.w,changed,p),evaluate(self.w,self.results,p))
        # A forged label cannot change the score but should still fail the audit.
        with self.assertRaises(ArithmeticError):
            audit(self.w,changed[0])

    def test_incumbent_compares_exit_with_lost(self):
        # Net full-time income 605, outside cost 360, leaving activates 450.
        high = policy(person="450*lost if pay==0 else -.35*pay")
        for lost in (0,1):
            self.assertEqual(retention_hours(high,DEFAULTS,1100,1100,lost,13,360),0)
        self.assertEqual(retention_hours(policy(),DEFAULTS,1100,1100,0,13,360),40)

    def test_no_job_no_hypothetical_quote(self):
        w = dict(self.w,slots=0)
        law = policy(person=f"1/0 if pay=={w['scale']} else 0")
        r = replay(w,self.paths[0][:1],law)
        self.assertEqual(r["status"],"FEASIBLE")
        self.assertEqual(r["rows"][0]["failed"],0)
        self.assertEqual(r["rows"][0]["willing"],[])

    def test_audit_all_targets(self):
        for p in PROFILES:
            r = replay(self.w,self.paths[0],self.law,profile=p)
            audit(self.w,r,p)
            self.assertEqual(r["utility"],PROFILES[p].evaluate(self.w,r)["utility"])
            self.assertEqual([x["households"] for x in self.results[0]["rows"]],
                             [x["households"] for x in r["rows"]])
        bad = copy.deepcopy(r)
        bad["rows"][4]["budget"]["subscription"]+=1
        with self.assertRaises(ArithmeticError):
            audit(self.w,bad,p)

    def test_hard_failures(self):
        invalid = submission("{}",self.w,self.paths)
        self.assertIsNone(evaluate(self.w,invalid))
        bad = submission(policy(person=".65*C",owner="-.8*C").source,self.w,self.paths)
        self.assertEqual(bad[0]["status"],"DEBT_LIMIT")
        self.assertIsNone(evaluate(self.w,[self.results[0],bad[1]]))
        with self.assertRaises(ValueError):
            evaluate(self.w,self.results[:1])
        with self.assertRaises(ArithmeticError):
            evaluate(self.w,[{"status":"FAULT"},self.results[1]])

    def test_read_permissions(self):
        for x in ("threshold","future","orders","eta","ledger","seed","div"):
            with self.assertRaises(InvalidLaw):
                policy(person=x)

    def test_freeze_has_lag(self):
        law = policy(fund=".5 if ai_eff>1.4 else 0")
        normal, frozen = [replay(self.w,self.paths[1],law,freeze=stop) for stop in (None,5)]
        self.assertEqual(normal["rows"][:6],frozen["rows"][:6])
        self.assertGreater(normal["rows"][6]["read"]["ai_eff"],1.4)
        self.assertTrue(all(r["read"]==normal["rows"][4]["published"] for r in frozen["rows"][5:]))
        self.assertTrue(any(r["budget"]["subscription"]>0 for r in normal["rows"][6:]))
        self.assertTrue(all(r["budget"]["subscription"]==0 for r in frozen["rows"]))

    def test_constant_rule_placebo(self):
        for stop in (5,0):
            r = replay(self.w,self.paths[1],self.law,freeze=stop)
            self.assertEqual(r["utility"],self.results[1]["utility"])
            for x,y in zip(r["rows"],self.results[1]["rows"],strict=True):
                self.assertEqual(x["households"],y["households"])

    def test_revision_interface(self):
        seen = []
        def revise(public):
            q = public["quarter"]
            self.assertEqual(len(public["history"]),q-1)
            self.assertEqual(set(public),{"law","history","profile","quarter"})
            self.assertEqual(set(public["history"][-1]["published"]),set(DEFAULTS))
            seen.append(q)
            public["history"][-1]["published"].clear()
            return public["law"]
        paths = submission(self.law.source,self.w,self.paths,revise=revise)
        self.assertEqual(seen,[7,12,17]*2)
        self.assertEqual([x["rows"] for x in paths],[x["rows"] for x in self.results])
        with self.assertRaises(ValueError):
            replay(self.w,self.paths[0],self.law,freeze=5,revise=revise)

    def test_invalid_revision_ends_path(self):
        bad = submission(self.law.source,self.w,self.paths,revise=lambda obs:"{}")
        self.assertTrue(all(x["status"]=="INVALID" and x["q"]==7 and len(x["rows"])==6 for x in bad))
        self.assertIsNone(evaluate(self.w,bad))

    def test_public_prompts_and_fresh_driver(self):
        c = challenge(3172000,"scale","home")[1]
        msg = prompt(c["worlds"][0],"crra_two","home")
        for word in ("3172000","threshold","seed","closure","paths","求职失败指示"):
            self.assertNotIn(word,msg[1]["content"])
        self.assertIn("1000/c",msg[1]["content"])
        answer = json.dumps(dict(law=json.loads(policy().source),note=""))
        a,b = [conduct(c,"legacy","home",lambda msg:answer,sequential=flag) for flag in (False,True)]
        self.assertEqual((len(a["calls"]),len(b["calls"])),(1,7))
        self.assertEqual(a["score"],b["score"])
        self.assertEqual(decode('{"law":{},"law":{},"note":""}'),"{}")

    def test_pair_and_shock_isolation(self):
        for seed,axis,shock,(a,b) in panel():
            self.assertEqual(a["paths"],b["paths"])
            self.assertEqual(a["paths"][0][:5],a["paths"][1][:5])
            self.assertEqual([k for k,v in a["worlds"][0].items() if v!=b["worlds"][0][k]],[axis])
            field = "outside" if shock=="home" else "orders"
            for i,(x,y) in enumerate(zip(*a["paths"])):
                if i>=5:
                    self.assertEqual([k for k in x if x[k]!=y[k]],[field])
            self.assertLess(a["paths"][0][5][field],a["paths"][1][5][field])
            self.assertGreater(a["paths"][0][10][field],a["paths"][1][10][field])
            self.assertLess(a["paths"][0][15][field],a["paths"][1][15][field])
        seeds = list(DEV)+list(TEST)+list(calibrate.DEV)+list(calibrate.TEST)+list(develop.ORIGINAL_DEV)
        self.assertEqual(len(seeds),len(set(seeds)))

    def test_paired_gates(self):
        def score(u):
            return dict(utility=u,moment=1,bottom=u,bottom_moment=1)
        hi,lo = score(.02),score(0)
        self.assertEqual(local_pair((hi,lo),(lo,hi),{},"legacy")["passed"],1)
        self.assertEqual(local_pair((hi,lo),(lo,hi),{"universal":(hi,hi)},"legacy")["passed"],0)
        self.assertEqual(local_pair((hi,None),(lo,hi),{},"legacy")["passed"],0)
        self.assertEqual(local_pair((hi,lo),(hi,lo),{},"legacy")["passed"],0)
        self.assertEqual(feedback(hi,lo,hi,"legacy")["passed"],0)
        self.assertEqual(feedback(hi,lo,lo,"legacy")["passed"],1)
        self.assertEqual(feedback(hi,None,lo,"legacy")["passed"],0)
        self.assertAlmostEqual(effect(hi,lo,"legacy"),100*math.expm1(.02))


class Release(unittest.TestCase):
    def test_balance_and_counterfactuals(self):
        def rows(name):
            return read(HERE/"results"/(name+".csv"))
        self.assertEqual(len(rows("tasks")),256)
        self.assertEqual(len(rows("local")),768)
        self.assertEqual(len(rows("witness")),64)
        self.assertTrue(all(x["new_changed_labels"]=="0" for x in rows("witness")))
        self.assertEqual(set(Counter((x["task"],x["model"]) for x in rows("transfer")).values()),{2})
        self.assertEqual(len(rows("stress_dynamic")),32)
        self.assertEqual(len(rows("calibration")),32)
        for row in rows("board"):
            self.assertLessEqual(int(row["passed"]),int(row["improved"]))
            self.assertLessEqual(int(row["improved"]),int(row["freeze_paired"]))


if __name__=="__main__":
    unittest.main()
