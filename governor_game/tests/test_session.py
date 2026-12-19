import csv
import unittest

from governor.adapt import STARTS, ZERO, constant_law, piece_agent
from governor.office import govern, scenario
from governor_game.session import CARETAKER, RESULTS, Session, check, compose, references
from long_horizon.agents import AGENTS, fixed
from long_horizon.curve import cumulative

SEED = 6550100


def play(session, agent):
    """Drive a session with a scripted government that only sees what the session publishes."""
    while not session.finished:
        obs = dict(quarter=session.quarter + 1, law=session.law, history=session.public)
        session.step(agent(obs))
    return session


class Stepwise(unittest.TestCase):
    def same(self, agent_a, agent_b):
        c = scenario(SEED)
        whole = govern(c, agent_a)
        s = play(Session(SEED), agent_b)
        self.assertEqual(whole, s.record)
        return whole, s

    def test_one_law_matches_the_whole_term(self):
        source = constant_law(STARTS[2], 0.5)
        self.same(fixed(source), fixed(source))

    def test_amending_every_quarter_matches(self):
        whole, s = self.same(AGENTS["tuner"](), AGENTS["tuner"]())
        self.assertGreater(whole[-1]["amended"], 20)
        self.assertEqual(s.events.count("enacted"), whole[-1]["amended"] + 1)  # the first law is not an amendment

    def test_rejections_match_and_are_reported(self):
        whole, s = self.same(AGENTS["garbled"](), AGENTS["garbled"]())
        self.assertGreater(whole[-1]["rejected"], 30)
        self.assertEqual(s.events.count("rejected"), whole[-1]["rejected"])
        self.assertEqual(s.events[0], "enacted")

    def test_a_struck_law_ends_the_term(self):
        whole, s = self.same(AGENTS["reckless"](), AGENTS["reckless"]())
        out = next(r["q"] for r in whole if not r["in_office"])
        self.assertEqual(s.events[out - 1], "struck")
        self.assertEqual(set(s.events[out:]), {"caretaker"})
        self.assertEqual(s.laws[out - 1], CARETAKER)
        self.assertEqual(s.final()["out_of_office"], out)

    def test_an_amendment_on_the_arrival_date(self):
        c = scenario(SEED)
        x = dict(before=STARTS[2], after=STARTS[4])
        self.same(piece_agent(x, 0.5, c["arrival"]), piece_agent(x, 0.5, c["arrival"]))

    def test_first_law_that_does_not_compile_is_rejected(self):
        s = Session(SEED)
        self.assertEqual(s.step("not a law"), ["rejected"])
        self.assertEqual(s.law, CARETAKER)
        self.assertEqual(s.state()["status"][0]["rejected"], 1)

    def test_several_quarters_in_one_step(self):
        source = AGENTS["reckless"]()(dict(history=[]))
        one, many = Session(SEED), Session(SEED)
        one.step(source)
        while not one.finished:
            one.step()
        self.assertEqual(many.step(source, 7)[0], "enacted")
        many.step(None, 99)
        self.assertTrue(many.finished and many.audited)
        self.assertEqual((one.record, one.events, one.laws, one.public), (many.record, many.events, many.laws, many.public))

    def test_current_law_scores_zero(self):
        s = play(Session(SEED), lambda obs: None)
        self.assertEqual(set(s.events), {"kept"})
        self.assertEqual(s.curve(), [0.0] * 40)

    def test_nothing_about_the_future_is_published_before_the_end(self):
        s = Session(SEED)
        for _ in range(5):
            s.step()
        state = s.state()
        self.assertNotIn("final", state)
        self.assertEqual(len(state["history"]), 5)
        text = repr(state)
        for hidden in ("arrival", "speed", "regimes", "utility"):
            self.assertNotIn(hidden, text)
        self.assertNotIn("curve", s.state(score=False))

    def test_only_development_seeds(self):
        with self.assertRaises(ValueError):
            Session(6560100)


class Family(unittest.TestCase):
    def test_sliders_are_clamped_and_compile(self):
        source = compose(dict(p=900, o_rate=-1, idle=120), 3)
        self.assertIsNone(check(source))
        self.assertIn("(50.000) if staff == 0", source)
        self.assertIn("debt < 1.000", source)
        self.assertIsNotNone(check('{"purchase": "0"}'))

    def test_start_of_the_sliders_is_current_law(self):
        self.assertEqual(compose({}, 0.3), CARETAKER)
        s, t = Session(SEED), Session(SEED)
        for _ in range(8):
            s.step(constant_law(ZERO, 0.5))
            t.step()
        self.assertEqual([r["utility"] for r in s.record], [r["utility"] for r in t.record])


class References(unittest.TestCase):
    def test_replayed_references_match_the_stored_results(self):
        ref = references(SEED)
        with (RESULTS / "hindsight.csv").open() as f:
            row = next(r for r in csv.DictReader(f) if int(r["seed"]) == SEED)
        self.assertAlmostEqual(ref["universal_fixed"]["weeks"], float(row["joint_constant_held_out"]), places=6)
        self.assertAlmostEqual(ref["universal_contingent"]["weeks"], float(row["joint_contingent_held_out"]), places=6)
        self.assertAlmostEqual(ref["hindsight"]["weeks"], float(row["hindsight"]), places=6)
        self.assertEqual(len(ref["hindsight"]["curve"]), 40)


if __name__ == "__main__":
    unittest.main()
