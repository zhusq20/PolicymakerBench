"""Offline end-to-end checks using recorded economies but no model responses."""

import csv
from pathlib import Path

from blind_oligopoly import trial
from env_v3.law import policy
from env_v4.audit import require
from env_v5_1.oligopoly import protocol as old
from .protocol import conduct


EXAMPLE = """dividend_tax(rate=0.173,upper=250)
dividend_tax(rate=0.6275,lower=250)
automation_tax(rate=0.315)
assisted_tax(rate=0.025)
training(rate=0.725)
hiring(rate=0.052,when=u>=0.05)
income_floor(amount=120,taper=0.18,scale=ai_share:0:1:0.7:1.6)
wage_insurance(rate=0.135)
public_investment(rate=0.425,reserve=60,when=ai_load>=0.75)"""


def check():
    cases, _ = trial.verify()
    rows = []
    for task, case in cases.items():
        legacy = old.submission(policy().source, case["worlds"][0], case["paths"])
        for name, law in (("current", "current()"), ("sample", EXAMPLE),
                          ("full_surtax", "dividend_surtax(rate=1)")):
            replies = iter([law] + ["keep()"] * 6)
            run = conduct(case, trial.PROFILE, trial.TASKS[task]["shock"],
                          lambda _: next(replies), interface="parametric", sequential=True)
            for side, result in enumerate(run["paths"]):
                ledger = result["rows"]
                require(result["status"] != "INVALID", task, side, name)
                if name == "current":
                    require(len(run["calls"]) == 7 and ledger == legacy[side]["rows"],
                            task, side, "legacy mismatch")
                people = [h for r in ledger for h in r["households"]]
                for h in people:
                    tax, gross = h["dividend_tax"], h["dividend"]
                    require(0 <= tax <= gross, task, side, "dividend tax")
                    if name == "full_surtax":
                        require(tax == gross, task, side, "full tax")
                rows.append(dict(task=task, policy=name, side=side, status=result["status"],
                                 quarters=len(ledger), dividends_cents=sum(h["dividend"] for h in people),
                                 tax_cents=sum(h["dividend_tax"] for h in people)))
    with Path(__file__).with_name("validation.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "audited paths")


if __name__ == "__main__":
    check()
