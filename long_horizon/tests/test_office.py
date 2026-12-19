import unittest

from long_horizon.agents import AGENTS, fixed, law
from long_horizon.office import HORIZON, govern, scenario

WORLD, PATH, REGIMES = scenario(6550100, "R")


class Office(unittest.TestCase):
    def test_path_length_and_hidden_regimes(self):
        self.assertEqual(len(PATH), HORIZON)
        self.assertGreaterEqual(len(REGIMES), 4)
        self.assertEqual(scenario(6550100, "R")[2], REGIMES)

    def test_breach_is_struck_down_and_ends_the_term(self):
        record = govern(WORLD, PATH, AGENTS["reckless"]())
        self.assertEqual(record[-1]["in_office"], 0)
        # The caretaker replays the breaching quarter, so debt never passes the limit.
        self.assertTrue(all(r["status"] == "FEASIBLE" and r["debt"] <= 1 for r in record))

    def test_a_breach_in_the_last_quarter_gains_nothing(self):
        keep = govern(WORLD, PATH, fixed(law(owner="0.35*div")))

        def splurge(obs):
            late = len(obs["history"]) == HORIZON - 1
            return law(owner="0.35*div", person="1e9" if late else "0")

        record = govern(WORLD, PATH, splurge)
        self.assertEqual(record[-1]["in_office"], 0)
        self.assertLess(record[-1]["utility"], keep[-1]["utility"])
        self.assertEqual([r["utility"] for r in record[:-1]], [r["utility"] for r in keep[:-1]])

    def test_invalid_amendments_are_rejected_without_ending_the_term(self):
        record = govern(WORLD, PATH, AGENTS["garbled"]())
        self.assertEqual(record[-1]["in_office"], 1)
        self.assertGreater(record[-1]["rejected"], 30)

    def test_keeping_the_law_equals_never_amending(self):
        once = govern(WORLD, PATH, AGENTS["tax_all"]())
        source = law(purchase="0.5 if staff == 0 else 0", employer="-0.15*min(pay,C)", owner="0.35*div",
                     person="0 if old == 0 else ((0.00 - 0.35*pay) if pay > 0 else 0)")
        again = govern(WORLD, PATH, lambda obs: source)
        self.assertEqual([r["utility"] for r in once], [r["utility"] for r in again])
        self.assertEqual(again[-1]["amended"], 0)


if __name__ == "__main__":
    unittest.main()
