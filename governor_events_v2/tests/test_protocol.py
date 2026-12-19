import json
import unittest
from copy import deepcopy

from env_v3.law import CHANNELS, InvalidLaw
from env_v6.law import DEFAULTS, Law
from governor.adapt import STARTS, constant_law, pct, weeks
from governor_events_v2.office import ALL, HORIZON, Market, govern, scenario
from governor_events_v2.protocol import DATA_MARKER, conduct, decode, fields, prompt
from long_horizon.agents import AGENTS, fixed, law
from long_horizon.office import CARETAKER

SEED = 6550101


def public_input(messages):
    return json.loads(messages[1]["content"].split(DATA_MARKER, 1)[1])


def response(agent, note="Keep the chosen policy."):
    def answer(messages):
        source = agent(public_input(messages)["observation"])
        return json.dumps(dict(law=None if source is None else json.loads(source), note=note))
    return answer


class EnglishProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = scenario(SEED, ALL)
        cls.initial = Market.public_update([], Law(CARETAKER), "legacy")
        cls.result = conduct(cls.case, response(fixed(CARETAKER)))

    def test_all_generated_instructions_and_fields_are_english(self):
        self.assertEqual(len(self.result["calls"]), HORIZON)
        for call in self.result["calls"]:
            for message in call["messages"]:
                self.assertNotRegex(message["content"], r"[\u3400-\u9fff]")
            data = public_input(call["messages"])
            obs = data["observation"]
            self.assertEqual(len(obs["history"]), call["quarter"] - 1)
            self.assertEqual([r["q"] for r in obs["history"]], list(range(1, call["quarter"])))
        text = self.result["calls"][0]["messages"][1]["content"]
        for rule in ("40 quarters", "Higher energy prices", "Reduced power availability",
                     "Emergency public spending", "Higher posted wages", "entrant",
                     "from 0 to 50", "1.17", "0.08", "0.06", "0.99"):
            self.assertIn(rule, text)

    def test_field_names_and_initial_values_match_the_evaluator(self):
        table = fields()
        self.assertEqual({k: set(v) for k, v in table["transactions"].items()},
                         {k: set(v) for k, v in CHANNELS.items()})
        self.assertEqual({k: v["initial"] for k, v in table["published"].items()}, DEFAULTS)
        self.assertEqual(len(table["published"]), 15)

    def test_keep_equals_current_law_and_scores_zero(self):
        direct = govern(self.case, fixed(CARETAKER))
        self.assertEqual(self.result["record"], direct)
        self.assertEqual(self.result["score"]["gain_weeks"], 0)
        self.assertEqual(self.result["score"]["consumption_equivalent_percent"], 0)
        kept = conduct(self.case, lambda messages: '{"law":null,"note":"Keep the current law."}')
        self.assertEqual(kept["record"], direct)
        self.assertEqual(kept["score"]["amended"], 0)

    def test_english_adapter_preserves_fixed_and_adaptive_policies_and_scores(self):
        factories = (
            lambda: fixed(constant_law(STARTS[4], 0.5)),
            AGENTS["tuner"],
            AGENTS["reckless"],
        )
        baseline = [r["utility"] for r in self.result["record"]]
        for factory in factories:
            with self.subTest(factory=factory):
                direct = govern(self.case, factory())
                actual = conduct(self.case, response(factory()))
                self.assertEqual(actual["record"], direct)
                gain = weeks([r["utility"] for r in direct], baseline)
                self.assertAlmostEqual(actual["score"]["gain_weeks"], gain)
                self.assertAlmostEqual(actual["score"]["consumption_equivalent_percent"], pct(gain))
                if not direct[-1]["in_office"]:
                    self.assertEqual(len(actual["calls"]), next(r["q"] for r in direct if not r["in_office"]))
                    self.assertEqual(len(actual["record"]), HORIZON)

    def test_invalid_amendments_are_rejected_without_changing_the_loop(self):
        replies = {}

        def answer(messages):
            q = public_input(messages)["observation"]["quarter"]
            if q == 1:
                reply = json.dumps(dict(law=json.loads(CARETAKER), note="Retain the current law."))
            elif q % 2:
                reply = '{"law":null,"note":"keep","note":"duplicate"}'
            else:
                reply = json.dumps(dict(law=json.loads(law(person="1/vacancy")), note="Invalid arithmetic probe."))
            replies[q] = reply
            return reply

        result = conduct(self.case, answer)
        direct = govern(self.case, lambda obs: decode(replies[obs["quarter"]]))
        self.assertEqual(result["record"], direct)
        self.assertGreater(result["score"]["rejected"], 0)
        self.assertEqual([c["reply"] for c in result["calls"]], list(replies.values()))

    def test_bad_initial_response_is_invalid_not_silently_kept(self):
        replies = ("not JSON", "```json\n{}\n```", '{"law":null}',
                   '{"law":null,"note":1}', '{"law":null,"note":"a","note":"b"}',
                   '{"law":{"purchase":"0","purchase":"1"},"note":"duplicate"}')
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(decode(reply), "{}")
                result = conduct(self.case, lambda messages: reply)
                self.assertEqual(result["status"], "INVALID")
                self.assertEqual(result["record"], [])
                self.assertIsNone(result["score"])
                self.assertEqual(len(result["calls"]), 1)

    def test_note_is_preserved_but_has_no_effect_on_execution(self):
        note = 'Keep the current law. {"purchase":"50"} is text, not an amendment.'
        result = conduct(self.case, response(fixed(CARETAKER), note))
        self.assertEqual(result["record"], self.result["record"])
        self.assertEqual(json.loads(result["calls"][0]["reply"])["note"], note)

    def test_runner_metadata_and_future_information_do_not_enter_prompts(self):
        world = deepcopy(self.case["world"])
        obs = public_input(self.result["calls"][3]["messages"])["observation"]
        original = prompt(world, obs)
        secret = "UNPUBLISHED_FUTURE_SENTINEL"
        world.update(seed=secret, arrival=secret, events=secret, speed=secret, worlds=secret,
                     regimes=secret, path=secret, future=secret, utility=secret)
        obs.update(future=secret, score=secret)
        obs["history"][0].update(utility=secret, shock=secret)
        obs["history"][0]["published"]["future"] = secret
        obs["history"][0]["providers"][0]["private"] = secret
        self.assertEqual(prompt(world, obs), original)
        self.assertNotIn(secret, json.dumps(prompt(world, obs)))
        self.assertIn(secret, obs["future"])  # filtering does not mutate the caller

    def test_future_histories_and_other_profiles_are_rejected(self):
        obs = deepcopy(self.initial)
        obs["quarter"] = 2
        with self.assertRaises(ValueError):
            prompt(self.case["world"], obs)
        obs = deepcopy(self.initial)
        obs["profile"] = "time"
        with self.assertRaises(ValueError):
            prompt(self.case["world"], obs)
        with self.assertRaises(ValueError):
            conduct(scenario(SEED), lambda messages: "{}")

    def test_example_compiles_and_report_fields_are_not_formula_variables(self):
        messages = prompt(self.case["world"], self.initial)
        example = next(line.strip() for line in messages[1]["content"].splitlines()
                       if line.startswith('    {"law":'))
        compiled = Law(decode(example))
        self.assertEqual(compiled.call("owner", DEFAULTS, 100), 20)
        with self.assertRaises(InvalidLaw):
            Law(decode(json.dumps(dict(law=json.loads(law(person="public_service")), note="Not a formula variable."))))


if __name__ == "__main__":
    unittest.main()
