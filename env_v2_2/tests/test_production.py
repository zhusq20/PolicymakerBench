import random
import unittest

from env_v2_2.engine import initial, replay
from env_v2_2.law import DEFAULTS, money, policy
from env_v2_2.market import Applicant, Slot, clearing, quote
from env_v2_2.production import W, allocate, contract, course_payment, machine
from env_v2_2.scalar import audit
from env_v2_2.scenarios import generate


class Production(unittest.TestCase):
    def setUp(self):
        case = generate("technology", 30100)
        self.w = case["worlds"][0]
        self.shock = dict(case["paths"][0][0], price=1, closure=-1)
        self.people, self.firms = initial(self.w)
        self.w.update(scale=1000, finance=1)
        self.w["firms"][0].update(
            relative=1,
            productivity=1.4,
            difficulty=1.35,
            cost=0.12,
            tuition=0.22,
            assist_gain=0.20,
            robot_gain=0.10,
            tool_cost=0.15,
            skill=2,
        )
        self.firms[0]["capital"] = 0
        for p in self.people:
            p.update(occupation=2, skill=1, job=None)

    def allocate(self, law, tech=True):
        return allocate(
            self.w,
            self.shock,
            law,
            DEFAULTS,
            self.people,
            self.firms,
            1,
            100,
            tech,
            False,
            False,
            lambda *args: None,
        )

    def test_modes_and_invoices(self):
        setting, state = self.w["firms"][0], self.firms[0]
        s = contract(0, 1000, setting, state, 1, True, True)
        # Sales 1680, assisted rent 202.50. A 50% staffed fee reverses the choice.
        t = quote(s, policy(), DEFAULTS, 1, 40, False)
        self.assertEqual(
            (t["sales"], t["invoice"], t["gain"], t["margin"]),
            (168000, 20250, 28000, 47750),
        )
        tax = policy(purchase=".5*staff")
        self.assertFalse(quote(s, tax, DEFAULTS, 1, 40, False)["assisted"])
        subsidized = policy(purchase=".5*staff", employer=".5*invoice")
        t = quote(s, subsidized, DEFAULTS, 1, 20, False)
        self.assertEqual((t["subsidy"], t["levy"], t["sales"]), (5062, 5062, 84000))
        auto = machine(s, state, setting, 0.5, policy(), DEFAULTS)
        self.assertEqual(
            (auto["sales"], auto["invoice"], auto["gain"]),
            (money(1540, W), money(675, W), money(140, W)),
        )
        self.shock["price"] = 0.5
        self.people[0].update(occupation=0, skill=2, job=0)
        m, t, a, _ = self.allocate(policy())
        self.assertTrue(t[0]["machine"])
        self.assertFalse(a or m["posted"])
        self.assertGreater(state["experience"], 0)
        self.assertGreater(
            machine(s, state, setting, 0.5, policy(), DEFAULTS)["sales"], auto["sales"]
        )

    def test_unfilled_fallback(self):
        m, t, a, _ = self.allocate(policy())
        self.assertFalse(a)
        self.assertEqual(m["mismatch"], [(0, 0)])
        self.assertTrue(t[0]["fallback"])
        self.assertEqual(t[0]["invoice"], money(1350, 10))
        self.assertEqual(t[0]["sales"], money(1540, 10))
        self.assertEqual((m["credits"], m["hires"]), (0, 0))

    def test_training_delay_and_wage(self):
        law = policy(employer=".8*course")
        self.assertEqual(
            course_payment(policy(employer="9999"), DEFAULTS, 100), money(80, W)
        )
        m, t, a, _ = self.allocate(law, False)
        self.assertFalse(a)
        self.assertEqual(len(m["courses"]), 1)
        self.assertEqual((m["grants"], t[0]["imports"]), (money(176, W), money(220, W)))
        self.assertEqual(self.people[0]["skill"], 1)
        self.assertEqual(self.people[0]["course"], (0, 2))
        self.assertEqual(self.firms[0]["age"], 1)
        m, t, a, slots = self.allocate(law, False)
        self.assertEqual(self.people[0]["skill"], 2)
        self.assertEqual(self.people[0]["certified"], (0,))
        self.assertEqual(slots[0].pay, 1045)
        self.assertEqual(m["hires"], 1)
        self.assertEqual(a[0], (0, 40, True))
        self.assertFalse(m["courses"])

    def test_no_unfunded_training(self):
        m, _, _, _ = self.allocate(policy(), False)
        self.assertFalse(m["courses"])
        self.w["finance"] = 0
        m, _, _, _ = self.allocate(policy(employer=".8*course"), False)
        self.assertFalse(m["courses"])

    def test_stable_matching(self):
        jobs = [Slot(0, 0, 0, 1, 100, 150, 2), Slot(1, 0, 0, 1, 110, 150, 2)]
        workers = [Applicant(0, (0,), 1, 100), Applicant(1, (0,), 2, 100)]
        a = clearing(jobs, workers, policy(), DEFAULTS)
        b = clearing(jobs[::-1], workers[::-1], policy(), DEFAULTS)
        self.assertEqual(a, b)
        self.assertEqual([t["uid"] for t in a["records"]], [0, 1])

    def test_assisted_scalar(self):
        rng = random.Random(410)
        for _ in range(75):
            jobs = [
                Slot(
                    i,
                    0,
                    i % 3,
                    1 + i % 2,
                    rng.randrange(70, 140),
                    130,
                    12,
                    3,
                    assisted=rng.randrange(110, 190),
                    tool=rng.randrange(10, 60),
                    software=i % 2,
                    base=100,
                )
                for i in range(9)
            ]
            people = [
                Applicant(
                    i, (i % 3, (i + 1) % 3), rng.randint(1, 2), 90, rng.randint(0, 90)
                )
                for i in range(12)
            ]
            law = policy(
                "0.25*staff", "0.12*hire*pay+.4*invoice", "25 if pay < 70 else -.2*pay"
            )
            a = clearing(jobs, people, law, DEFAULTS, W)
            a["filled"] = [(*r["job"], r["uid"]) for r in a["records"]]
            for name, value in audit(jobs, people, law, DEFAULTS, W).items():
                self.assertEqual(a[name], value)

    def test_lagged_price_and_off_switch(self):
        case = generate("technology", 30101)
        law = policy(".5 if rent < 1 else 0", ".4*invoice if rent < 1 else 0")
        a, b = [replay(case["worlds"][0], s, law) for s in case["paths"]]
        self.assertEqual(a["rows"][:5], b["rows"][:5])
        self.assertEqual(b["rows"][5]["read"]["rent"], 1.38)
        self.assertEqual(b["rows"][6]["read"]["rent"], 0.76)
        self.assertTrue(any(r["changes"] for r in b["rows"][6:]))
        off = replay(case["worlds"][0], case["paths"][1], law, technology=False)
        for row in off["rows"]:
            self.assertEqual(
                sum(row[k] for k in ("machines", "assisted", "rentals", "tech_output")),
                0,
            )
