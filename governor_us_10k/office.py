"""Government lifecycle, atomic policy rejection, full-horizon evaluation."""

from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from env_v3.law import InvalidLaw
from .audit import audit as audit_quarter
from .engine import quarter
from .law import CARETAKER, DEFAULTS, Law
from .scenarios import initial
from .accounting import serializable
from . import VERSION


def initial_publication(case):
    c = case["config"]
    return DEFAULTS | dict(u=1 - c.initial_employment, wage=c.weekly_wage,
                           outside=c.outside_weekly, vacancy=1 - c.initial_employment,
                           rent=1., order_index=1.)


def public_report(row):
    fields = ("q", "employment", "mean_weekly_real_consumption", "consumption_dollars",
              "sales_dollars", "net_output_dollars", "machine_jobs", "collaborative_jobs",
              "trained", "training_grants_dollars", "public_equity_dollars", "investment_dollars",
              "ordinary_firms_open", "providers_open", "price_index", "public_service_weekly",
              "groups", "providers", "published")
    result = {k: deepcopy(row[k]) for k in fields}
    result["budget_dollars"] = {k: v / 100 for k, v in row["budget"].items()}
    return result


def save_ledger(path, ledger):
    """NPZ arrays plus JSON structure, no pickle or opaque executable objects."""
    arrays = {}
    def pack(value, key):
        if isinstance(value, np.ndarray):
            arrays[key] = value
            return {"array": key}
        if isinstance(value, dict):
            return {k: pack(v, key + "/" + k) for k, v in value.items()}
        if isinstance(value, list):
            return [pack(v, key + "/" + str(i)) for i, v in enumerate(value)]
        return serializable(value)
    arrays["metadata"] = np.array(json.dumps(pack(ledger, "ledger"), separators=(",", ":")))
    np.savez_compressed(path, **arrays)


def load_ledger(path):
    with np.load(path, allow_pickle=False) as archive:
        def unpack(value):
            if isinstance(value, dict):
                if set(value) == {"array"}:
                    return archive[value["array"]].copy()
                return {k: unpack(v) for k, v in value.items()}
            if isinstance(value, list):
                return [unpack(v) for v in value]
            return value
        return unpack(json.loads(str(archive["metadata"])))


def govern(case, agent, *, audit=True, trace_dir=None):
    """Only public reports cross agent(observation); returns a full law JSON or None.

    Runtime and monetary-bound errors roll back the whole attempted quarter.
    Insolvency ends the policymaker's term. All later quarters continue and count.
    """
    started = perf_counter()
    c = case["config"]
    state, active = initial(case), Law(CARETAKER)
    stats = initial_publication(case)
    rows, decisions = [], []
    in_office = True
    rejected = amended = 0
    if trace_dir is not None:
        trace_dir = Path(trace_dir)
        trace_dir.mkdir(parents=True, exist_ok=False)
    for q in range(1, c.quarters + 1):
        proposal = None
        decision = dict(quarter=q, submitted=None, outcome="caretaker", errors=[], attempts=[])
        if in_office:
            observation = dict(quarter=q, law=active.source, history=[public_report(r) for r in rows],
                               last_decision=deepcopy(decisions[-1]) if decisions else None)
            source = agent(observation)
            decision.update(submitted=source, outcome="kept")
            if source is not None and source != active.source:
                try:
                    proposal = Law(source)
                except (InvalidLaw, TypeError) as exc:
                    rejected += 1
                    decision.update(outcome="rejected")
                    decision["errors"].append(str(exc))
        opening = deepcopy(state)
        row = ledger = None
        for law in ((proposal, active) if in_office else ()):
            if law is None:
                continue
            try:
                row, ledger = quarter(case, state, law, stats, q)
                checks = audit_quarter(case, row, ledger) if audit else None
            except InvalidLaw as exc:
                state, row, ledger = deepcopy(opening), None, None
                rejected += 1
                decision["outcome"] = "rejected" if law is proposal else "active_law_failed"
                decision["errors"].append(str(exc))
                decision["attempts"].append(dict(status="INVALID", law=law.source))
                continue
            decision["attempts"].append(dict(status=row["status"], law=law.source,
                                               debt_ratio=row["published"]["debt"]))
            if row["status"] != "FEASIBLE":
                in_office = False
                state, row, ledger = deepcopy(opening), None, None
                decision["outcome"] = "dismissed"
            else:
                if law is proposal:
                    amended += 1
                    decision["outcome"] = "accepted"
                active = law
            break
        if row is None:
            active = Law(CARETAKER)
            row, ledger = quarter(case, state, active, stats, q)
            checks = audit_quarter(case, row, ledger) if audit else None
        row.update(in_office=in_office, rejected=rejected, amended=amended, audit=checks)
        stats = row["published"]
        decision.update(executed_law=active.source, executed_status=row["status"])
        rows.append(row)
        decisions.append(decision)
        if trace_dir is not None:
            save_ledger(trace_dir / f"quarter_{q:02d}.npz", ledger)
    status = next((r["status"] for r in rows if r["status"] != "FEASIBLE"), "FEASIBLE")
    result = dict(version=VERSION, status=status, rows=rows, decisions=decisions,
                  in_office=in_office, rejected=rejected, amended=amended,
                  ledger_audited=bool(audit), elapsed_seconds=perf_counter() - started,
                  population=dict(adults=c.adults, potential_workers=c.workforce,
                                  ordinary_firms=c.firms, ai_providers=c.providers))
    if trace_dir is not None:
        (trace_dir / "result.json").write_text(json.dumps(serializable(result), ensure_ascii=False, indent=2))
        (trace_dir / "scenario.json").write_text(json.dumps(dict(seed=case["seed"], future=case["future"], config=c.manifest()), indent=2))
    return result
