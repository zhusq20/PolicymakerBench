"""English model interface for the four-event, 40-quarter entry scenario.

No provider client is required: respond(messages) returns a JSON reply. Only the
initial public brief and past public observations cross that boundary.
"""

import argparse
import json
from math import expm1
from pathlib import Path

from env_v3.law import CHANNELS, InvalidLaw, unique
from env_v5.protocol import encode
from env_v5.scenarios import brief
from env_v6.law import DEFAULTS, Law
from long_horizon.agents import fixed
from long_horizon.curve import BETA, cumulative
from long_horizon.office import CARETAKER

from .office import ALL, HORIZON, Market, endowments, govern, scenario

TASK = Path(__file__).with_name("TASK_en.md").read_text()
SYSTEM = (
    "You are the policymaker of the synthetic economy described in the task. "
    "Decide independently from the supplied rules and public information. "
    "Do not call tools or request trial simulations. Return only the specified "
    "JSON object, with an executable law and a short public explanation in English."
)
DATA_MARKER = "\n\nPUBLIC_INPUT_JSON\n"
TRANSACTIONS = {
    "purchase": {
        "old": "Baseline weekly pay for the job, in dollars.",
        "software": "1 for software, 0 for machinery.",
        "staff": "1 for collaborative use with a worker, 0 for autonomous production.",
    },
    "employer": {
        "pay": "Actual weekly pay, in dollars.",
        "invoice": "Weekly technology rental invoice, in dollars.",
        "software": "1 for software, 0 otherwise.",
        "hire": "1 for a new hire, 0 for a retained worker.",
        "course": "Verified weekly tuition in dollars; nonzero only for a separate training transaction.",
        "first": "1 for the job's first actual collaborative production, 0 otherwise.",
    },
    "person": {
        "old": "Initial reference weekly pay, in dollars; zero for nonworking owners.",
        "pay": "Actual weekly pay, in dollars.",
        "lost": "1 if initially unemployed or no longer in the initial job, 0 otherwise; zero for nonworking owners.",
    },
    "owner": {"div": "The resident's pretax weekly average dividends, in dollars."},
    "fund": {"surplus": "Refundable surplus after repayment and reserves, in dollars per resident per week."},
}
PUBLISHED = {
    "u": "Workers with an eligible job they would accept but no hire, divided by 20.",
    "wage": "Average full-time-equivalent weekly pay, in dollars.",
    "outside": "Weekly household-production value available when not employed, in dollars.",
    "vacancy": "Unfilled vacancies divided by the initial workforce of 20.",
    "rent": "Previous-quarter collaborative-tool rental index.",
    "adoption": "Firms using autonomous or collaborative production divided by producing firms.",
    "fill": "Hires divided by posted jobs.",
    "vacancy_age": "Mean consecutive unfilled quarters for currently unfilled vacancies.",
    "mismatch": "Jobs unfilled because of qualifications divided by all posted jobs.",
    "order_index": "Jobs with orders divided by the initial workforce of 20.",
    "ai_eff": "Previous-quarter baseline software efficiency, excluding provider differences.",
    "ai_load": "Service-weeks used divided by available service-weeks; zero if capacity is zero.",
    "ai_share": "Machine service-weeks divided by all paid full-time-equivalent work-weeks; zero if the denominator is zero.",
    "public_share": "Quarter-end public equity share in local AI providers.",
    "debt": "Quarter-end public debt including payables divided by the debt limit; exceeding 1 ends the government's term.",
}
REPORT_FIELDS = (
    "q", "debt_dollars", "employment", "capacity", "fee", "hhi", "price_cv",
    "margin", "energy", "compute", "pending", "mean_weekly_consumption", "public_service",
)
PROVIDER_FIELDS = ("id", "price", "capacity", "used", "margin", "load", "closed")


def fields():
    """English meanings with initial values from the actual expression evaluator."""
    if set(PUBLISHED) != set(DEFAULTS) or set(TRANSACTIONS) != set(CHANNELS) or any(
        set(TRANSACTIONS[k]) != set(v) for k, v in CHANNELS.items()
    ):
        raise ValueError("English field definitions do not match the law schema")
    return dict(transactions=TRANSACTIONS, published={
        k: dict(initial=DEFAULTS[k], meaning=v) for k, v in PUBLISHED.items()
    })


def public_observation(update):
    """Copy only known public fields; never serialize arbitrary runner metadata."""
    q, history = update["quarter"], update["history"]
    if update["profile"] != "legacy":
        raise ValueError("this English task specifies the legacy welfare profile")
    if type(q) is not int or not 1 <= q <= HORIZON or len(history) != q - 1:
        raise ValueError("only completed quarters may be shown")
    if [r["q"] for r in history] != list(range(1, q)):
        raise ValueError("public history must contain consecutive past quarters")
    return dict(quarter=q, profile="legacy", law=update["law"], history=[
        {k: row[k] for k in REPORT_FIELDS}
        | dict(published={k: row["published"][k] for k in DEFAULTS}, providers=[
            {k: p[k] for k in PROVIDER_FIELDS} for p in row["providers"]
        ]) for row in history
    ])


def prompt(world, update):
    """Build English messages from initial conditions and a public observation only."""
    if world["horizon"] != HORIZON or world["providers"] != 3 or world["memory"] != 4:
        raise ValueError("this task requires 40 quarters and three providers with four-quarter memory")
    if len(world["old"]) != 20 or len(world["firms"]) != 24:
        raise ValueError("this task requires 20 workers, two nonworking residents, and 24 firms")
    local = brief(world) | {k: world[k] for k in ("pricing", "planning", "memory")}
    local["entry_cash_dollars_by_provider"] = [x / 100 for x in endowments(world)]
    data = dict(initial_local_brief=local, field_table=fields(), observation=public_observation(update))
    return [dict(role="system", content=SYSTEM), dict(role="user", content=TASK + DATA_MARKER + encode(data))]


def decode(reply):
    """Keep is None; malformed replies become an invalid law, never an implicit keep."""
    if not isinstance(reply, str):
        return "{}"
    try:
        obj = json.loads(reply, object_pairs_hook=unique)
        if not isinstance(obj, dict) or set(obj) != {"law", "note"} or not isinstance(obj["note"], str):
            return "{}"
        return None if obj["law"] is None else encode(obj["law"])
    except (ValueError, RecursionError):
        return "{}"


class _InvalidInitialLaw(ValueError):
    pass


def conduct(case, respond):
    """Run the English four-event task, recording all messages and unmodified replies.

    The caller supplies an isolated text responder; no clients or model calls are
    built in. Evaluation data is returned only after the term, never in a prompt.
    Replays must run in separate processes, not concurrent threads.
    """
    if sorted(e["kind"] for e in case["events"]) != sorted(ALL) or not case["arrival"]:
        raise ValueError("this English task requires all four event kinds and a technology transition")
    calls = []

    def ask(obs):
        messages = prompt(case["world"], obs)
        reply = respond(messages)
        source = decode(reply)
        calls.append(dict(quarter=obs["quarter"], messages=messages, reply=reply, law=source))
        if obs["quarter"] == 1:
            try:
                Law(CARETAKER if source is None else source)
            except InvalidLaw as exc:
                raise _InvalidInitialLaw(str(exc)) from exc
        return source

    try:
        record = govern(case, ask)
    except _InvalidInitialLaw as exc:
        return dict(status="INVALID", reason=str(exc), calls=calls, record=[], score=None)
    baseline = govern(case, fixed(CARETAKER))
    curve = cumulative([r["utility"] for r in record], [r["utility"] for r in baseline])
    scale = 13 * sum(BETA ** q for q in range(HORIZON))
    score = dict(
        gain_weeks=curve[-1], mean_utility_gain=curve[-1] / scale,
        consumption_equivalent_percent=100 * expm1(curve[-1] / scale),
        cumulative_gain_weeks=curve, in_office=record[-1]["in_office"],
        rejected=record[-1]["rejected"], amended=record[-1]["amended"],
    )
    status = next((r["status"] for r in record if r["status"] != "FEASIBLE"), "FEASIBLE")
    return dict(status=status, calls=calls, record=record, score=score)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, choices=range(6550100, 6550132), default=6550100,
                        help="development seed only; reserved evaluation seeds are not exposed")
    parser.add_argument("--demo", action="store_true", help="run the current law through all 40 English decisions, without a model")
    args = parser.parse_args()
    case = scenario(args.seed, ALL)
    if args.demo:
        result = conduct(case, lambda messages: encode(dict(law=None, note="Keep the current additional law.")))
        output = dict(status=result["status"], decisions=len(result["calls"]), score=result["score"])
    else:
        output = prompt(case["world"], Market.public_update([], Law(CARETAKER), "legacy"))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
