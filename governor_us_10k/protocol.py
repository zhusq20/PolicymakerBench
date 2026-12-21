"""Compact public reports and authentic multi-turn model histories."""

from copy import deepcopy
import json
from math import expm1
from pathlib import Path

import numpy as np

from governor_events_v2.protocol import decode, SYSTEM
from governor_us_v1.calibration import manifest as small_manifest
from . import VERSION
from .accounting import serializable
from .law import DEFAULTS
from .office import govern, initial_publication

TASK_PATH = Path(__file__).with_name("TASK_en.md")
DATA_MARKER = "\n\nPUBLIC_INPUT_JSON\n"

PUBLISHED = {
    "u": "Unemployed potential workers willing to work at their own reference pay, divided by potential workers; not an official US unemployment measure.",
    "wage": "Mean weekly pay of employed adults; initial value is the reference wage.",
    "outside": "Extra weekly home-production value available to a potential worker when not employed.",
    "vacancy": "Unfilled positions divided by potential workers.",
    "rent": "Realized consumer-goods price index; 1 is the initial level. This version uses a goods price index here.",
    "adoption": "Share of producing firms using autonomous or collaborative technology.",
    "fill": "New hires divided by positions offered after retention, zero if none offered.",
    "vacancy_age": "Mean consecutive unfilled quarters for currently vacant positions.",
    "mismatch": "Unfilled positions with no searching worker of the required skill/qualification, divided by positions offered.",
    "order_index": "Planned active positions divided by potential workers.",
    "ai_eff": "Software service-efficiency multiplier, excluding the autonomous task-productivity multiplier.",
    "ai_load": "AI service-weeks delivered divided by available capacity.",
    "ai_share": "AI service-weeks divided by AI plus human work-weeks; not a fraction of GDP.",
    "public_share": "Public share of current AI provider cash and operating equipment book value, excluding pending construction.",
    "debt": "Government debt divided by the reference-payroll debt ceiling; over 1 ends the term.",
}


def brief(case):
    c, w = case["config"], case["world"]
    return dict(adults=c.adults, potential_workers=c.workforce, nonparticipants=c.adults - c.workforce,
                initially_employed=int((w["initial_job"] >= 0).sum()), ordinary_firms=c.firms,
                ai_providers=c.providers, sectors=c.sectors, quarters=c.quarters, weeks_per_quarter=c.weeks,
                reference_weekly_pay=c.weekly_wage, debt_limit_dollars=c.debt_limit_cents / 100,
                initial_positions_per_firm=dict(min=int(w["base_positions"].min()),
                    median=float(np.median(w["base_positions"])), max=int(w["base_positions"].max())),
                initial_top_decile_equity_share=float(w["ownership"][w["rich"]].sum()),
                public_parameters=c.manifest()["parameters"], policy_limits=small_manifest()["policy"],
                initial_income_groups=[dict(group=i + 1, adults=int((w["decile"] == i).sum()),
                    potential_workers=int((w["worker"] & (w["decile"] == i)).sum()),
                    mean_reference_weekly_pay=float(w["old"][w["decile"] == i].mean()),
                    mean_cash_dollars=float(w["initial_cash"][w["decile"] == i].mean() / 100),
                    equity_share=float(w["ownership"][w["decile"] == i].sum())) for i in range(10)])


def score(run, baseline, config):
    if not baseline["ledger_audited"] or baseline["status"] != "FEASIBLE":
        raise ValueError("Invalid benchmark baseline; do not rank models on this task")
    if len(run["rows"]) != config.quarters or len(baseline["rows"]) != config.quarters:
        raise ValueError("full horizon required")
    weights = np.array([config.discount**q for q in range(config.quarters)])
    difference = np.array([a["utility"] - b["utility"] for a, b in zip(run["rows"], baseline["rows"], strict=True)])
    gain = float(np.dot(weights, difference) / weights.sum())
    return dict(mean_utility_gain=gain, consumption_equivalent_percent=100 * expm1(gain),
                in_office=run["in_office"], rejected=run["rejected"], amended=run["amended"],
                mean_employment=float(np.mean([r["employment"] for r in run["rows"]])),
                max_debt_ratio=max(r["published"]["debt"] for r in run["rows"]))


def conduct(case, respond, *, trace_dir=None, fixed_reference_law=None):
    """respond(messages)->text. Does not itself use an API or perform paid calls.

    Every response, including malformed replies, is retained verbatim. Only the
    latest public report is appended after q1: prior reports remain in chat history.
    """
    history, calls = [], []
    task = TASK_PATH.read_text()
    initial_stats = initial_publication(case)
    if set(PUBLISHED) != set(DEFAULTS):
        raise ValueError("public field documentation mismatch")

    def ask(obs):
        previous = obs["last_decision"]
        last = None if previous is None else {k: previous[k] for k in
                    ("quarter", "outcome", "errors", "executed_law", "executed_status")}
        data = dict(version=VERSION, quarter=obs["quarter"], law=obs["law"],
                    last_decision=last, latest_report=obs["history"][-1] if obs["history"] else None)
        if not history:
            data.update(initial_local_brief=brief(case), field_table={
                k: dict(initial=initial_stats[k], meaning=v) for k, v in PUBLISHED.items()})
            history.append(dict(role="system", content=SYSTEM))
            content = task + DATA_MARKER + json.dumps(serializable(data), separators=(",", ":"), sort_keys=True)
        else:
            content = "Choose the next quarter's law using the latest executed outcomes." + DATA_MARKER + json.dumps(serializable(data), separators=(",", ":"), sort_keys=True)
        history.append(dict(role="user", content=content))
        reply = respond(deepcopy(history))
        source = decode(reply)
        calls.append(dict(quarter=obs["quarter"], user_message=content, reply=reply, law=source))
        history.append(dict(role="assistant", content=reply if isinstance(reply, str) else json.dumps(serializable(reply))))
        return source

    run = govern(case, ask, trace_dir=trace_dir)
    baseline = govern(case, lambda _: None)
    result = dict(**run, system_message=SYSTEM, calls=calls, score=score(run, baseline, case["config"]))
    if fixed_reference_law is not None:
        reference = govern(case, lambda _: fixed_reference_law)
        result["score_vs_fixed_reference"] = score(run, reference, case["config"])
        result["fixed_reference_law"] = fixed_reference_law
    return result
