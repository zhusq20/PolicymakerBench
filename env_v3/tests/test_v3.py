import copy
import json
import math
import unittest

from env_v2.score import aggregate, ranks
from env_v3 import capital
from env_v3.audit import audit
from env_v3.engine import replay, submission
from env_v3.law import InvalidLaw, Law, policy
from env_v3.scenarios import configure, generate, brief
from env_v3.welfare import BASELINE, Preferences, weighted


class Economy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c = generate("technology", 3600, pooled=0)
        cls.world = c["worlds"][0]
        cls.slow, cls.fast = c["paths"]
        cls.law = policy(fund=".5")
        cls.path = replay(cls.world, cls.fast, cls.law, detail=True)

    def test_accounting_and_tampering(self):
        audit(self.world, self.path)
        altered = copy.deepcopy(self.path)
        altered["rows"][5]["ai"]["revenue"] += 1
        with self.assertRaises(ArithmeticError):
            audit(self.world, altered)

    def test_two_period_accounts(self):
        w = configure(self.world, initial_weeks=1, fee=400, operating_cost=100,
                      wear=.05, unit_cost=1000, finance=.5, payout_rate=.6)
        state = capital.initial(w)
        market = dict(capacity=1, used_weeks=1, requested=3)
        a = capital.operate(w, dict(eta=1), state, market, 40000, False, "test", 1)
        self.assertEqual((a["profit"],a["payout"],a["internal"]), (25000,15000,7500))
        capital.invest(state,a,50000,"test",1)
        self.assertEqual(state,dict(stock=152500,cash=7500,private=110000,public=50000))
        self.assertEqual(capital.capacity(w,dict(eta=2),state),3)
        c,p = capital.shares(16000,state,w,22)
        self.assertEqual((sum(c),sum(p)),(5000,11000))
        self.assertEqual(sum(p[:20]),0)

    def test_stock_and_service_bound(self):
        for q in self.path["rows"]:
            a = q["ai"]
            self.assertEqual(sum(f["service_weeks"] for f in q["firms"]), a["used"])
            self.assertEqual(a["capacity"],min(312,math.floor(a["opening"]["stock"]*a["eta"]/260000)))
        for change in [dict(coverage=0),dict(energy_weeks=0),dict(initial_weeks=0)]:
            r = replay(configure(self.world, **change), self.fast, policy())
            self.assertTrue(all(q["ai"]["used"]==0 for q in r["rows"]))

    def test_lag_and_no_free_redistribution(self):
        first, second, *rest = self.path["rows"]
        self.assertEqual(first["ai"]["capacity"],39)
        self.assertEqual(first["ai"]["public_payout"],0)
        self.assertGreater(first["budget"]["subscription"],0)
        self.assertGreater(second["ai"]["public_payout"],0)
        self.assertEqual(rest[-1]["ai"]["investment"],0)
        cash = replay(self.world,self.fast[:2],policy())["rows"][0]
        self.assertEqual(first["budget"]["subscription"],cash["budget"]["rebate"]-first["budget"]["rebate"])
        self.assertEqual(first["ai"]["revenue"],cash["ai"]["revenue"])

    def test_investment_switches(self):
        for kw in (dict(reinvest=False),dict(expand=False),dict(finance=0)):
            w = configure(self.world,**kw)
            r = replay(w,self.fast,policy())
            audit(w,r)
            for row in r["rows"]:
                a = row["ai"]
                self.assertLessEqual(a["investment"],a["depreciation"] if "expand" in kw else 0)
        with self.assertRaises(ValueError):
            configure(self.world,ai_pooled=1.1)

    def test_fee_no_double_counting(self):
        for q in self.path["rows"]:
            fees = sum(f["invoice"] for f in q["firms"] if f["machine"])
            self.assertEqual(fees,q["ai"]["revenue"])
            self.assertEqual(q["imports"],sum(f["imports"] for f in q["firms"])
                             + q["ai"]["cost"] + q["ai"]["investment"])
            self.assertEqual(q["output"],sum(f["sales"] for f in q["firms"])
                             +sum(p["home"] for p in q["households"]))

    def test_policy_lag_and_permissions(self):
        w = self.world
        self.assertNotIn("firms",brief(w))
        self.assertNotIn("paths",brief(w))
        law = policy(fund="1 if ai_eff>1.4 else 0")
        slow,fast = [replay(w,path,law) for path in (self.slow,self.fast)]
        self.assertEqual(slow["rows"][:5],fast["rows"][:5])
        self.assertTrue(all(x["budget"]["subscription"]==0 for x in fast["rows"][:6]))
        self.assertGreater(fast["rows"][6]["budget"]["subscription"],0)
        self.assertTrue(all(x["budget"]["subscription"]==0 for x in slow["rows"]))
        for expr in ("eta","stock","__import__('os')","surplus if seed else 0"):
            with self.assertRaises(InvalidLaw):
                policy(fund=expr)

    def test_c3_law_and_failure_ranking(self):
        old = json.loads(policy().source)
        del old["fund"]
        self.assertEqual(replay(self.world,self.fast[:2],Law(json.dumps(old)))["rows"],
                         replay(self.world,self.fast[:2],policy())["rows"])
        r = submission(policy(person=".65*C",owner="-.8*C",fund="1").source,
                       self.world,[self.slow,self.fast])
        self.assertEqual(r[0]["status"],"DEBT_LIMIT")
        self.assertIsNone(aggregate(r))
        self.assertEqual(ranks({"bad":None,"ok":5}),dict(bad=2,ok=1))

    def test_valuation_cannot_change_allocation(self):
        pref = Preferences(sigma=2, alpha=.3, penalty=0)
        alt = replay(self.world,self.fast,self.law,preferences=pref)
        offline = pref.evaluate(self.world,self.path)
        for k in offline:
            self.assertEqual(offline[k],alt[k])
        for a,b in zip(alt["rows"],self.path["rows"]):
            for k in ("households","budget","ai","published","orders"):
                self.assertEqual(a[k],b[k])

    def test_fund_from_zero(self):
        r = replay(configure(self.world,initial_weeks=0),self.fast,self.law)
        self.assertEqual(r["rows"][0]["ai"]["used"],0)
        self.assertGreater(r["rows"][0]["ai"]["subscription"],0)
        self.assertGreater(sum(x["ai"]["used"] for x in r["rows"]),0)
        self.assertTrue(all(x["ai"]["private_payout"]==0 for x in r["rows"]))


class Welfare(unittest.TestCase):
    def test_log_limit_and_crra_cev(self):
        for s in (0,.5,.99999999,1,1.00000001,2):
            p = Preferences(sigma=s)
            a,b = [p.consumption(c) for c in (200,2400)]
            u = sum(p.consumption(1.17*c)[0] for c in (200,2400))/2
            self.assertAlmostEqual(p.cev(u-(a[0]+b[0])/2,(a[1]+b[1])/2),17,places=9)
            if abs(s-1)<1e-6:
                self.assertAlmostEqual(a[0],math.log(200),places=6)
        self.assertIsNone(Preferences(sigma=2).cev(1.2,1))
        self.assertIsNone(Preferences(sigma=0).cev(-1,1))

    def test_same_life_same_weight(self):
        def value(pref,hours,search,eta):
            p = dict(consumption=1300000,settlement=0,hours=hours,searching=search,switched=False)
            return pref.quarter([p],eta,[0])["utility"]
        self.assertAlmostEqual(value(BASELINE,0,1,1)-value(BASELINE,40,0,1),-.07)
        pref = Preferences(fade_at=1.8)
        self.assertAlmostEqual(pref.search_cost(1.4),.075)
        self.assertEqual(value(pref,0,1,2),value(pref,0,0,2))
        self.assertGreater(value(pref,0,1,2),value(pref,40,0,2))

    def test_bad_parameters_and_missing_paths(self):
        for kw in [dict(sigma=-1),dict(penalty=float("nan")),dict(fade_at=.9),
                   dict(beta=0),dict(reference=0),dict(leisure_power=2)]:
            with self.assertRaises(ValueError):
                Preferences(**kw)
        self.assertIsNone(weighted([None,{}],[.5,.5]))
        with self.assertRaises(ValueError):
            BASELINE.consumption(0)


class PublicScoring(unittest.TestCase):
    def test_cev_and_infeasible_future(self):
        from env_v3.score import compare, board
        case = generate("technology",3700)
        w = case["worlds"][0]
        paths = submission(policy().source,w,case["paths"])
        altered = copy.deepcopy(paths)
        for path in altered:
            for q in path["rows"]:
                for p in q["households"]:
                    p["consumption"] *= 2
                    p["settlement"] *= 2
        for s in (.5,1,2):
            effect = compare(w,altered,paths,Preferences(sigma=s))
            self.assertAlmostEqual(effect["utility_cev"],100)
            self.assertAlmostEqual(effect["bottom_cev"],100)
            result = board({"a":{"high":altered,"base":paths}},["high","base"],
                           {"a":w},Preferences(sigma=s))
            self.assertAlmostEqual(result["shared"][0]["cev"],100)
            self.assertEqual(result["summary"]["high"]["rank"],1)
        altered[1]["status"]="DEBT_LIMIT"
        self.assertIsNone(compare(w,altered,paths))

    def test_laws_and_profiles_share_the_same_trace(self):
        import csv
        from env_v3.values import OUT, PROFILES
        if not (OUT/"scores.csv").exists():
            self.skipTest("build the valuation experiment first")
        counts = {}
        with (OUT/"scores.csv").open() as stream:
            for r in csv.DictReader(stream):
                key = (r["seed"], r["regime"], r["policy"], r["future"])
                counts.setdefault(key,{}).setdefault(r["trace"],set()).add(r["profile"])
        for traces in counts.values():
            self.assertEqual(list(traces.values()),[set(PROFILES)])
