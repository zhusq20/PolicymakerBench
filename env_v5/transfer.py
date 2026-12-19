"""Offline only. One frozen v4 single-turn policy per trial, no revisions or API calls."""

import json
from hashlib import sha256
from math import expm1, log1p
from pathlib import Path
from statistics import fmean

from env_v3.law import policy
from env_v3_1.score import effect, evaluate
from env_v4 import audit as old_audit
from env_v4 import engine as old
from env_v4.protocol import decode

from . import engine
from .audit import audit, require
from .experiment import save
from .scenarios import configure

ARCHIVE = Path(__file__).resolve().parents[1] / "blind_v4"


def read(name, seal=None):
    raw = (ARCHIVE / name).read_bytes()
    if seal is not None:
        require(sha256(raw).hexdigest() == seal[name], name, "archive mismatch")
    return json.loads(raw)


def main():
    sample, answers = read("sample.json"), read("answers.json")
    lock, cases = read("lock.json", sample), read("inputs.json", sample)
    profile = lock["profile"]
    data = []
    for t, c in cases.items():
        laws = {"current": policy().source}
        for model in lock["models"]:
            laws[model] = decode(read(f"calls/{t}-{model}-O.json", answers)["output"])
        scores = {}
        for arm in ("v4", "three"):
            w = c["worlds"][0]
            if arm == "three":
                w = configure(w)
            run, check = (
                (old.submission, old_audit.audit)
                if arm == "v4"
                else (engine.submission, audit)
            )
            for model, law in laws.items():
                paths = run(law, w, c["paths"], profile=profile)
                for r in paths:
                    check(w, r, profile)
                require(
                    paths[0]["rows"][:5] == paths[1]["rows"][:5],
                    t,
                    model,
                    "common history",
                )
                scores[arm, model] = evaluate(w, paths, profile)
                scores[arm, model, "status"] = "/".join(r["status"] for r in paths)
            require(scores[arm, "current"], t, arm, "baseline")
        for model in lock["models"]:
            row = {"task": t, "model": model, "seed": lock["tasks"][t]["seed"]}
            for arm in ("v4", "three"):
                row[arm + "_status"] = scores[arm, model, "status"]
                row[arm + "_cev"] = effect(
                    scores[arm, model], scores[arm, "current"], profile
                )
            row["same_policy_cev"] = effect(
                scores["three", model], scores["v4", model], profile
            )
            data.append(row)
    summary = []
    for prefix in ("R", "F"):
        for model in lock["models"]:
            panel = [
                r for r in data if r["task"].startswith(prefix) and r["model"] == model
            ]
            common = [r for r in panel if r["same_policy_cev"] is not None]
            summary.append(
                dict(
                    preset=prefix,
                    model=model,
                    n=len(panel),
                    v4=sum(r["v4_cev"] is not None for r in panel),
                    three=sum(r["three_cev"] is not None for r in panel),
                    common=len(common),
                    **{
                        k: 100 * expm1(fmean(log1p(r[k] / 100) for r in common))
                        if common
                        else None
                        for k in ("v4_cev", "three_cev", "same_policy_cev")
                    },
                )
            )
    save("transfer.csv", data)
    save("transfer_summary.csv", summary)
    print(len(data), "archived laws replayed in both markets")


if __name__ == "__main__":
    main()
