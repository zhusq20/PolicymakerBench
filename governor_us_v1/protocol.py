"""Provider-neutral real response history, with actual execution feedback."""

import argparse
from copy import deepcopy
import json
from math import expm1
from pathlib import Path

from env_v5.protocol import encode
from env_v5.scenarios import brief
from governor_events_v2 import protocol as old
from . import VERSION
from .calibration import DEVELOPMENT_SEEDS, FUTURES, HORIZON, manifest
from .law import DEFAULTS
from .office import govern
from .scenarios import scenario

TASK = Path(__file__).with_name("TASK_en.md").read_text()
DATA_MARKER = old.DATA_MARKER


def public_input(world, observation):
    public = old.public_observation(observation)
    last = observation["last_decision"]
    public["last_decision"] = None if last is None else {
        k: deepcopy(last[k]) for k in ("quarter", "outcome", "errors", "executed_law", "executed_status")
    }
    local = brief(world) | {k: world[k] for k in ("pricing", "planning", "memory")}
    fields = old.fields()
    initial = DEFAULTS | dict(wage=world["scale"], outside=world["outside"])
    for key, value in initial.items():
        fields["published"][key]["initial"] = value
    return dict(version=VERSION, initial_local_brief=local, field_table=fields,
                policy_limits=manifest()["policy"], observation=public)


def score(run, baseline):
    if baseline["status"] != "FEASIBLE" or not baseline["ledger_audited"]:
        raise ValueError("infeasible/unaudited baseline: do not report model ranking")
    weights = [.99**q for q in range(HORIZON)]
    gain = sum(w * (r["utility"] - b["utility"])
               for w, r, b in zip(weights, run["record"], baseline["record"], strict=True)) / sum(weights)
    return dict(mean_utility_gain=gain, consumption_equivalent_percent=100 * expm1(gain),
                in_office=run["in_office"], rejected=run["record"][-1]["rejected"],
                amended=run["record"][-1]["amended"])


def conduct(case, respond, *, fixed_reference_law=None):
    """respond(messages) receives all actual previous responses, with no invented replies.

    Scores, private shocks, the future label and other policies' runs are never sent.
    This function does not perform network requests itself.
    """
    history, calls = [], []

    def ask(obs):
        data = public_input(case["world"], obs)
        if not history:
            history.append(dict(role="system", content=old.SYSTEM))
            text = TASK + DATA_MARKER + encode(data)
        else:
            text = "Decide the law for the next quarter using the executed outcomes below." + DATA_MARKER + encode(data)
        history.append(dict(role="user", content=text))
        reply = respond(deepcopy(history))
        source = old.decode(reply)
        calls.append(dict(quarter=obs["quarter"], public_input=data, reply=reply, law=source))
        # Preserve malformed text verbatim as well; a non-text API result is an error.
        history.append(dict(role="assistant", content=reply if isinstance(reply, str) else encode(reply)))
        return source

    run = govern(case, ask)
    baseline = govern(case, lambda _: None)
    result = dict(version=VERSION, **run, calls=calls, score=score(run, baseline))
    if fixed_reference_law is not None:
        reference = govern(case, lambda _: fixed_reference_law)
        result["score_vs_fixed_reference"] = score(run, reference)
        result["fixed_reference_law"] = fixed_reference_law
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, choices=DEVELOPMENT_SEEDS, default=DEVELOPMENT_SEEDS[0])
    parser.add_argument("--future", choices=FUTURES, default="moderate")
    parser.add_argument("--demo", action="store_true", required=True,
                        help="40 real interface turns with keep replies, no network or model charges")
    args = parser.parse_args()
    result = conduct(scenario(args.seed, args.future), lambda _: '{"law":null,"note":"Keep the standing law."}')
    print(json.dumps(dict(version=VERSION, status=result["status"], decisions=len(result["calls"]),
                         ledger_audited=result["ledger_audited"], score=result["score"]), indent=2))


if __name__ == "__main__":
    main()
