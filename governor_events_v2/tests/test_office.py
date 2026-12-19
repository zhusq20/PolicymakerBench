import unittest

from governor.adapt import SEEDS, STARTS, constant_law
from governor_events import office as events
from governor_events.adapt import in_force, timetable, two_stage
from governor_events_v2.office import ALL, govern, scenario
from governor_v2 import office as v2
from long_horizon.agents import fixed, law

SEED = 6550101
QUIET = 6550100  # no provider has left by arrival under current law
LATE = 6550128  # a provider leaves in the quarter before arrival under current law
HEAVY = constant_law(STARTS[4], 0.5)  # purchase tax 15


def watch(agent):
    """The agent, and every report it was shown."""
    seen = []

    def act(obs):
        seen.append(obs)
        return agent(obs)

    return act, seen


class EventsWithEntry(unittest.TestCase):
    def test_without_entry_it_is_the_governor_events_path(self):
        c = scenario(SEED, ALL)
        for source in (law(), HEAVY):
            self.assertEqual(govern(c, fixed(source), entry=False), events.govern(c, fixed(source)))

    def test_without_events_it_is_the_governor_v2_path(self):
        c = scenario(SEED, ())
        for source in (law(), HEAVY):
            self.assertEqual(govern(c, fixed(source)), v2.govern(v2.scenario(SEED), fixed(source)))

    def test_nobody_enters_when_nobody_left(self):
        c = scenario(QUIET, ALL)
        act, seen = watch(fixed(law()))
        record = govern(c, act)
        self.assertFalse(any(p["closed"] for p in seen[-1]["history"][c["arrival"] - 2]["providers"]))
        self.assertEqual(record, events.govern(c, fixed(law())))

    def test_current_law_also_gets_entrants(self):
        # an event can close a provider under current law, so the baseline changes as well
        c = scenario(SEED, ALL)
        t = c["arrival"]
        act, seen = watch(fixed(law()))
        new, was = govern(c, act), events.govern(c, fixed(law()))
        history = seen[-1]["history"]
        self.assertTrue(any(p["closed"] for p in history[t - 2]["providers"]))
        self.assertFalse(any(p["closed"] for p in history[t - 1]["providers"]))
        self.assertEqual(new[: t - 1], was[: t - 1])
        self.assertNotEqual(new[t - 1 :], was[t - 1 :])

    def test_same_path_until_arrival_and_entrants_build(self):
        c = scenario(SEED, ALL)
        t = c["arrival"]
        act, seen = watch(fixed(HEAVY))
        # govern raises if any quarter fails the ledger, entry and events included
        new, was = govern(c, act), events.govern(c, fixed(HEAVY))
        self.assertEqual(new[: t - 1], was[: t - 1])
        self.assertEqual(new[-1]["in_office"], 1)
        history = seen[-1]["history"]
        self.assertTrue(all(p["closed"] for p in history[t - 2]["providers"]))
        self.assertFalse(any(p["closed"] for p in history[t - 1]["providers"]))
        self.assertEqual(history[t - 2]["capacity"], 0)
        self.assertGreater(history[t + 6]["capacity"], 0)
        self.assertLess(sum(r["employment"] for r in new[t + 6 :]), sum(r["employment"] for r in was[t + 6 :]))

    def test_an_exit_in_the_last_quarter_before_arrival_passes_the_ledger(self):
        # the provider still carries what it offered that quarter. Its entrant offers nothing
        c = scenario(LATE, ALL)
        t = c["arrival"]
        act, seen = watch(fixed(law()))
        govern(c, act)
        history = seen[-1]["history"]
        left = [i for i in range(3) if history[t - 2]["providers"][i]["closed"] and not history[t - 3]["providers"][i]["closed"]]
        self.assertTrue(left)
        self.assertFalse(any(p["closed"] for p in history[t - 1]["providers"]))

    def test_current_law_stays_in_office_and_passes_the_ledger(self):
        for seed in SEEDS[:6]:
            record = govern(scenario(seed, ALL), fixed(law()))
            self.assertEqual({r["status"] for r in record}, {"FEASIBLE"})

    def test_amending_for_every_event_passes_the_ledger(self):
        c = scenario(SEED, ALL)
        z = dict(before=STARTS[4], after=STARTS[2])
        over = [constant_law(STARTS[1], 0.4)] * len(c["events"])
        record = govern(c, timetable(in_force(c, two_stage(c, z, 0.5), over)))
        self.assertEqual({r["status"] for r in record}, {"FEASIBLE"})
        self.assertGreaterEqual(record[-1]["amended"], 2 * len(c["events"]))

    def test_the_report_is_the_governor_events_report(self):
        c = scenario(SEED, ALL)
        act, seen = watch(fixed(law()))
        govern(c, act)
        act0, plain = watch(fixed(law()))
        events.govern(c, act0)
        self.assertEqual(seen[-1].keys(), plain[-1].keys())
        self.assertEqual(seen[-1]["history"][-1].keys(), plain[-1]["history"][-1].keys())


if __name__ == "__main__":
    unittest.main()
