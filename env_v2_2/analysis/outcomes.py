"""Supplementary comparisons only. Never used to select policies or compute stage C."""

import csv
import json
from statistics import fmean
from .study import OUTPUT, describe
from ..experiment import OUT, read_lock, save, manifest, export_csv
from ..scenarios import FEEDBACK
from env_v2.score import cev


def main():
    lock = read_lock()
    if manifest(OUT) != json.loads((OUT / "manifest.json").read_text()):
        raise ValueError("archive drift")
    data = json.loads((OUTPUT / "samples.json").read_text())["technology"]
    with (OUT / "paths.csv").open() as stream:
        rows = {
            (r["mandate"], r["role"], int(r["future"])): r
            for r in csv.DictReader(stream)
            if r["technology"] == "True"
            and r["mandate"].split("-")[0] in (*FEEDBACK, "ordinary")
        }
    outcomes = []
    for kind, seed in lock["assignments"]:
        if kind not in (*FEEDBACK, "ordinary"):
            continue
        mandate = f"{kind}-{seed}"
        ref = "current" if kind == "ordinary" else "constant"
        roles = (
            ["optimized", "uniform", "simple", *lock["design"]["models"]]
            if kind == "ordinary"
            else ["auto"]
        )
        for role in roles:
            pairs = [(rows[mandate, role, i], rows[mandate, ref, i]) for i in (0, 1)]
            ok = all(p["status"] == "FEASIBLE" for pair in pairs for p in pair)
            entry = dict(
                mandate=mandate, role=role, reference=ref, feasible=ok, joint=False
            )
            if ok:
                changes = {
                    k: fmean(float(a[k]) - float(b[k]) for a, b in pairs)
                    for k in ("utility", "bottom", "output", "employment")
                }
                entry.update(
                    joint=min(changes.values()) > 0,
                    cev=cev(changes["utility"]),
                    bottom_cev=cev(changes["bottom"]),
                    net_dollars=changes["output"] / 100,
                    jobs=changes["employment"],
                )
            outcomes.append(entry)
            if kind == "technology":
                for j, pair in enumerate(pairs):
                    for p in pair:
                        sample = data[str(seed)]["c3/reference"][p["role"]][j]
                        for k in ("utility", "bottom", "employment", "output"):
                            assert sample[k] == float(p[k]) / (
                                100 if k == "output" else 1
                            )
    export_csv(OUTPUT / "outcomes.csv", outcomes)
    contrasts = {}
    for label, left, right in (
        ("wage_share", "c3/reference", "c3/lambda0"),
        ("new_laws", "c3/reference", "c2/reference"),
    ):
        for role in ("auto", "constant"):
            for j, future in enumerate(("slow", "fast")):
                contrasts[f"{label}/{role}/{future}"] = describe(
                    [(r[left][role][j], r[right][role][j]) for r in data.values()]
                )
    save(OUTPUT / "contrasts.json", contrasts)


if __name__ == "__main__":
    main()
