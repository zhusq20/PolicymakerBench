import unittest

from governor import office as old
from governor.adapt import SEEDS, STARTS, constant_law
from governor_events.adapt import in_force, timetable, two_stage
from governor_events.office import FIRST, GAP, HORIZON, KINDS, LENGTH, LEVELS, SERVICE, apply, draw, govern, scenario
from long_horizon.agents import fixed, law

SEED = 6550100
ALL = (*KINDS, "wage")


def watch(agent):
    """The agent, and the last report it was shown."""
    seen = {}

    def act(obs):
        seen.update(obs)
        return agent(obs)

    return act, seen


class Events(unittest.TestCase):
    def test_without_events_it_is_the_governor_path(self):
        c = scenario(SEED, ())
        self.assertEqual((c["events"], c["outlay"]), ([], [0] * HORIZON))
        for source in (law(), constant_law(STARTS[2], 0.5)):
            self.assertEqual(govern(c, fixed(source)), old.govern(old.scenario(SEED), fixed(source)))

    def test_one_event_of_each_kind_in_separate_windows(self):
        for seed in SEEDS:
            for kinds in (KINDS, ALL):
                events = draw(seed, kinds)
                self.assertEqual(sorted(e["kind"] for e in events), sorted(kinds))
                self.assertGreaterEqual(events[0]["start"], FIRST)
                self.assertLessEqual(events[-1]["end"], HORIZON)
                for e in events:
                    self.assertIn(e["level"], LEVELS[e["kind"]])
                    self.assertTrue(LENGTH[0] <= e["end"] - e["start"] + 1 <= LENGTH[1])
                for a, b in zip(events, events[1:]):
                    self.assertGreaterEqual(b["start"] - a["end"] - 1, GAP)
        self.assertEqual(draw(SEED), draw(SEED))

    def test_order_dates_and_strength_differ_by_seed(self):
        drawn = [draw(s) for s in SEEDS]
        self.assertGreater(len({tuple(e["kind"] for e in d) for d in drawn}), 3)
        self.assertGreater(len({d[0]["start"] for d in drawn}), 5)
        for kind in KINDS:
            self.assertEqual({e["level"] for d in drawn for e in d if e["kind"] == kind}, set(LEVELS[kind]))

    def test_events_leave_the_governor_case_untouched_outside_their_windows(self):
        base, c = old.scenario(SEED), scenario(SEED, ALL)
        inside = {q for e in c["events"] for q in range(e["start"], e["end"] + 1)}
        for q in range(1, HORIZON + 1):
            same = (c["worlds"][q - 1], c["path"][q - 1], c["outlay"][q - 1]) == (base["worlds"][q - 1], base["path"][q - 1], 0)
            self.assertEqual(same, q not in inside)
        self.assertEqual((c["arrival"], c["speed"], c["world"]), (base["arrival"], base["speed"], base["world"]))

    def test_the_same_path_until_the_first_event(self):
        c = scenario(SEED)
        first = c["events"][0]["start"]
        a, b = govern(c, fixed(law())), old.govern(old.scenario(SEED), fixed(law()))
        self.assertEqual(a[: first - 1], b[: first - 1])
        self.assertNotEqual(a[first - 1 :], b[first - 1 :])

    def test_current_law_stays_in_office_and_passes_the_ledger(self):
        # govern raises if any quarter fails the sealed ledger checks
        for seed in SEEDS[:6]:
            record = govern(scenario(seed, ALL), fixed(law()))
            self.assertEqual({r["status"] for r in record}, {"FEASIBLE"})

    def test_amending_for_every_event_passes_the_ledger(self):
        c = scenario(SEED, ALL)
        z = dict(before=STARTS[2], after=STARTS[4])
        over = [constant_law(STARTS[1], 0.4)] * len(c["events"])
        record = govern(c, timetable(in_force(c, two_stage(c, z, 0.5), over)))
        self.assertEqual({r["status"] for r in record}, {"FEASIBLE"})
        # into and out of every window, and once at arrival
        self.assertGreaterEqual(record[-1]["amended"], 2 * len(c["events"]))

    def test_what_each_event_does(self):
        base = old.scenario(SEED)
        for kind in ALL:
            e = dict(kind=kind, start=10, end=15, level=LEVELS[kind][-1 if kind != "power" else 0])
            act, seen = watch(fixed(law()))
            govern(apply(base, [e]), act)
            act0, plain = watch(fixed(law()))
            old.govern(base, act0)
            now, was = seen["history"][11], plain["history"][11]
            if kind == "energy":
                self.assertGreater(min(p["price"] for p in now["providers"]), 1.2 * max(p["price"] for p in was["providers"]))
            elif kind == "power":
                self.assertAlmostEqual(now["energy"] / was["energy"], e["level"])
                self.assertLess(now["capacity"], 0.5 * was["capacity"])
            elif kind == "outlay":
                self.assertEqual(now["public_service"], SERVICE + e["level"])
                self.assertEqual(seen["history"][20]["public_service"], SERVICE)
            else:
                self.assertGreater(now["published"]["wage"], 1.1 * was["published"]["wage"])

    def test_the_report_does_not_name_the_events(self):
        act, seen = watch(fixed(law()))
        govern(scenario(SEED, ALL), act)
        act0, plain = watch(fixed(law()))
        old.govern(old.scenario(SEED), act0)
        self.assertEqual(seen.keys(), plain.keys())
        self.assertEqual(seen["history"][-1].keys() - plain["history"][-1].keys(), {"public_service"})
        self.assertEqual(seen["history"][-1]["published"].keys(), plain["history"][-1]["published"].keys())

    def test_timetable_enacts_only_changes(self):
        c = scenario(SEED)
        z = dict(before=STARTS[2], after=STARTS[4])
        none = [None] * len(c["events"])
        laws = in_force(c, two_stage(c, z, 0.5), none)
        self.assertEqual(len(set(laws)), 2)
        self.assertEqual(laws.index(laws[-1]) + 1, c["arrival"])
        late = in_force(c, two_stage(c, z, 0.5), none, lag=2)
        self.assertEqual(late.index(late[-1]) + 1, c["arrival"] + 2)
        act = timetable(laws)
        self.assertEqual(act(dict(history=[])), laws[0])
        self.assertIsNone(act(dict(history=[0])))
        self.assertEqual(act(dict(history=[0] * (c["arrival"] - 1))), laws[-1])


if __name__ == "__main__":
    unittest.main()
