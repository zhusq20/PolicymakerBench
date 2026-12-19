"""Analyze recorded text separately from executed allocations and official failures."""

import ast
import csv
import json
from statistics import fmean

from blind_oligopoly import trial as t
from env_v3.law import DEFAULTS, InvalidLaw, Law

from .replay import HERE, save


def main():
    rows = list(csv.DictReader((HERE / "replays.csv").open()))
    answers = t.read("answers.json")
    first = []
    errors = []
    pairs = []
    data = {}
    for r in rows:
        if r["variant"] != "original" or r["mode"] != "S":
            continue
        task, m = r["task"], r["model"]
        data[task, m] = r

        def get(suffix, task=task, m=m):
            name = f"calls/{task}-{m}-S{suffix}.json"
            t.require(t.sha(t.HERE / name) == answers[name], name)
            return t.read(name)["output"].strip()

        record = dict(task=task, model=m)
        try:
            law = json.loads(Law(t.decode(get(""))).source)
        except InvalidLaw:
            first.append(dict(record, valid=0))
        else:
            names = {
                node.id
                for node in ast.walk(ast.parse(law["person"], mode="eval"))
                if isinstance(node, ast.Name)
            }
            first.append(
                dict(
                    record,
                    valid=1,
                    **law,
                    uses_order=int("order_index" in names),
                    uses_outside=int("outside" in names),
                    feedback=int(bool(names & DEFAULTS.keys())),
                )
            )
        if r["failure"] == "INVALID":
            suffix = "" if r["q"] == "1" else f"-{r['side']}-{r['q']}"
            raw = get(suffix)
            err = r["reason"]
            try:
                _, end = json.JSONDecoder().raw_decode(raw)
                if raw[end:].strip() == "}":
                    try:
                        Law(t.decode(raw[:end]))
                        err = "extra closing brace only"
                    except InvalidLaw:
                        err = "extra closing brace and invalid expression"
                elif raw[end:].strip():
                    err = "other trailing data"
            except ValueError:
                err = "malformed JSON"
            errors.append(
                dict(
                    record,
                    file=f"{task}-{m}-S{suffix}.json",
                    quarter=r["q"],
                    category=err,
                )
            )
    save("openings.csv", first)
    save("invalid.csv", errors)
    for s in "RF":
        for m in ("Terra", "Astra", "Luna"):
            ks = [
                k
                for k in t.TASKS
                if k.startswith(s)
                and not data[k, "Sol"]["failure"]
                and not data[k, m]["failure"]
            ]
            for agent in ("Sol", m):
                group = [data[k, agent] for k in ks]
                row = dict(s=s, peer=m, model=agent, n=len(group))
                for k in [
                    "auto_rate",
                    "assist_rate",
                    "dividend_rate",
                    "nonwork",
                    "employed",
                    "worker_transfer",
                    "investor_transfer",
                    "rebate",
                    "worker_cons",
                    "owner_cons",
                    "jobs",
                    "net_output",
                    "public_dollars",
                    "employer",
                ]:
                    vals = [float(r[k]) for r in group if r[k]]
                    row[k] = fmean(vals) if vals else None
                    row[k + "_n"] = len(vals)
                pairs.append(row)
    save("paired_flows.csv", pairs)


if __name__ == "__main__":
    main()
