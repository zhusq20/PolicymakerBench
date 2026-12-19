import json
import unittest

from env_v6.law import policy
from env_v6.protocol import prompt, submission
from mechanism_panel.scenarios import AXES, PREDICTION, SHOCKS, tasks

SEEDS = range(6550200, 6550212)
META, CASES = tasks(SEEDS)


def other(task):
    n = int(task[1:])
    return f"{task[0]}{n + 1 if n % 2 else n - 1:02d}"


class Panel(unittest.TestCase):
    def test_every_axis_meets_every_shock_and_stage(self):
        cells = {(m["axis"], m["shock"], m["side"], m["preset"]) for m in META.values()}
        self.assertEqual(len(cells), len(AXES) * len(SHOCKS) * 4)
        self.assertEqual(len(META), 4 * len(SEEDS))
        self.assertEqual(PREDICTION.keys(), AXES.keys())

    def test_a_pair_differs_only_in_its_axis(self):
        for k, m in META.items():
            if m["side"] != "low":
                continue
            a, b = CASES[k], CASES[other(k)]
            key, low, high = AXES[m["axis"]]
            wa, wb = a["worlds"][0], b["worlds"][0]
            self.assertEqual({x for x in wa if wa[x] != wb[x]}, {key})
            self.assertEqual((wa[key], wb[key]), (low, high))
            self.assertEqual(a["paths"], b["paths"])
            self.assertEqual(a["paths"][0][:5], a["paths"][1][:5])

    def test_only_the_wage_axis_moves_the_wage_level(self):
        for k, m in META.items():
            w = CASES[k]["worlds"][0]
            self.assertEqual(w["scale"] == w["reference_scale"], m["axis"] != "wage")

    def test_brief_shows_the_axis_value(self):
        for k in ("R01", "R02", "F03", "F04", "R05", "F06"):
            m, w = META[k], CASES[k]["worlds"][0]
            text = prompt(w, "legacy", m["shock"])[1]["content"]
            brief = json.loads(text[text.rindex('{"ai_pooled"') : text.index("\n", text.rindex('{"ai_pooled"'))])
            key = AXES[m["axis"]][0]
            self.assertEqual(brief[key], w[key])

    def test_current_law_is_feasible_and_keeps_jobs(self):
        for k in ("R01", "R02", "F03", "F04", "R05", "F06"):
            c = CASES[k]
            for p in submission(policy().source, c["worlds"][0], c["paths"]):
                self.assertEqual(p["status"], "FEASIBLE")
                self.assertGreater(p["employment"], 0)


if __name__ == "__main__":
    unittest.main()
