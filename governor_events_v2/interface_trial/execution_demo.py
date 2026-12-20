"""Offline example: native call -> formula evaluator -> payment -> actual simulator.

Run from the repository root:
    python3.12 -B -m governor_events_v2.interface_trial.execution_demo

The response below is an illustrative fixture, not a new model answer. No network
request is made. All decoding, expression evaluation, settlement, and full-state
simulation calls use the existing benchmark implementation.
"""

from copy import deepcopy
import json

from env_v3.engine import settle
from env_v3.production import W
from env_v6.law import DEFAULTS, Law
from .native import visible
from .run import decode_answer
from .structured_formula.trial import assess, formula_schema, unwrap


# 1. This is the definition sent to a model API. It describes arguments, not
#    the Python implementation of a function to be remotely executed.
TOOL_DEFINITION = dict(
    type="function",
    name="submit_policy",
    description="Submit policy formulas and a public explanation.",
    parameters=formula_schema(),
    strict=False,
)

# 2. Illustrative model-chosen arguments. The formula is in person, because
#    that is the pre-existing hook for a resident's weekly net transfer.
#    pay is actual weekly pay in dollars. The note is deliberately short here.
ARGUMENTS = dict(
    law=dict(
        purchase="0",
        employer="0",
        person="100 if pay == 0 else 0",
        owner="0.2*div",
        fund="0",
    ),
    note="Pay 100 dollars per week to residents with no wages. Keep other additional policies unchanged.",
)


def main():
    # 3. Shape of an API Responses function-call item. arguments is serialized
    #    JSON in this provider's native response; other providers use objects.
    api_response = dict(
        model="illustrative-fixture-no-model-request",
        status="completed",
        output=[dict(type="function_call", name="submit_policy",
                     arguments=json.dumps(ARGUMENTS))],
        usage={},
    )

    # 4. Our native client extracts the function-call record. The collector
    #    saves this entire answer, including note. The envelope adapter checks
    #    the name and arguments. The formula decoder keeps only law for execution.
    answer = visible("codex", api_response)
    normalized_answer = unwrap(answer)
    source, error, detail = decode_answer("formula", normalized_answer)
    if error:
        raise ValueError((error, detail))
    law = Law(source)

    # 5. Show two concrete transaction inputs. These are illustration inputs,
    #    separate from the synthetic population used in the complete run below.
    payments = []
    for weekly_pay in (0, 500):
        old_pay, left_original_job = 1000, 1
        args = (old_pay, weekly_pay, left_original_job)
        weekly_amount = law.call("person", DEFAULTS, *args)
        # The real settlement routine clips to the legal limits, multiplies by
        # the quarter's 13 weeks, and returns integer cents.
        quarter_cents = settle(law, DEFAULTS, "person", args)
        payments.append(dict(weekly_wage_dollars=weekly_pay,
            weekly_transfer_dollars=weekly_amount,
            quarter_weeks=W,
            quarter_transfer_cents=quarter_cents,
            quarter_transfer_dollars=quarter_cents/100))

    # 6. Send the same answer through the real matched-state simulator wrapper.
    #    It constructs the scenario, selects this law for quarter 1, and runs
    #    the existing employment, transaction, household and treasury code.
    job = dict(seed=6550100, quarter=1, arm="structured_formula")
    execution = assess(job, answer)

    # 7. Change only the note to a contradictory claim. The simulation still
    #    executes the original 100-dollar formula; note is never interpreted.
    changed = deepcopy(ARGUMENTS)
    changed["note"] = "Pay everyone 999 dollars per week."
    changed_api = deepcopy(api_response)
    changed_api["output"][0]["arguments"] = json.dumps(changed)
    changed_execution = assess(job, visible("codex", changed_api))
    assert changed_execution == execution
    assert payments[0]["quarter_transfer_cents"] == 130000
    assert payments[1]["quarter_transfer_cents"] == 0
    assert not execution["interface_error"]
    assert execution["starting_public_state_matches"]

    print(json.dumps(dict(
        example_type="illustrative answer; real benchmark execution; no model request",
        model_call=api_response["output"][0],
        law_source_sent_to_simulator=json.loads(source),
        payments=payments,
        actual_scenario=dict(seed=6550100, quarter=1,
                             record=execution["target_record"],
                             economic_failure=execution["economic_failure"]),
        note_only_change_leaves_execution_identical=True,
    ), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
