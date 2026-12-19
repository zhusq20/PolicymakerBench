"""Read only stored c1 results. Do not fit or replay new policies on acceptance economies."""
import gzip
import json
from statistics import fmean
from .probes import HERE
from env_v2.score import cev

OUT = HERE.parent / "results"


def analyze():
    d = json.loads((OUT / "diagnostics.json").read_text())["samples"]
    with gzip.open(OUT / "ledger.jsonl.gz") as f:
        ledger = {r["id"]: r["rows"] for line in f if (r := json.loads(line))["id"].startswith(
            ("vacancies-", "technology-"))}
    output = {}
    for field in ("vacancies", "technology"):
        rows = []
        for r in d[field]:
            seed = r["seed"]

            def path(side, role, future):
                return ledger[f"{field}-{seed}/{side}/{role}/1/{future}"]

            if field == "vacancies":
                a, b = r["scores"]
                grid = [f"tax{i}" for i in range(8)]
                # Ex-post ceiling over existing scores only; never rank an oracle as a policy.
                best_local = (max(a[k] for k in grid) + max(b[k] for k in grid))/2
                best_common = (a[r["best"]] + b[r["best"]])/2
                item = dict(seed=seed, a=r["a"], b=r["b"], common=r["common"],
                            best=r["best"], tax_grid_upper=cev(best_local - best_common))
                for s in (0, 1):
                    p = path(s, "P", 0) + path(s, "P", 1)
                    q = path(s, "Q", 0) + path(s, "Q", 1)
                    measures = {k: fmean(x[k] for x in p)
                                for k in ("orders", "openings", "employment", "failed", "inactive",
                                          "part_time", "machines")}
                    measures["unfilled"] = fmean(x["openings"] - len(x["filled"]) for x in p)
                    measures["no_credit_loss"] = sum(x["counterfactual"]["net"] for x in p)
                    measures["changed"] = {k: sum(x[k] != y[k] for x, y in zip(p, q))
                                           for k in ("employment", "orders", "openings", "filled",
                                                     "machines", "failed", "part_time", "net_output")}
                    item[str(s)] = measures
            else:
                slow, fast = [path(0, "auto", j) for j in (0, 1)]
                item = dict(seed=seed, machines=[sum(q["machines"] for q in p) for p in (slow, fast)],
                            distinct_info=sum(x["read"] != y["read"] for x, y in zip(slow, fast)),
                            distinct_u=sum(x["read"]["u"] != y["read"]["u"] for x, y in zip(slow, fast)),
                            distinct_trigger=sum((x["read"]["u"] > .25) != (y["read"]["u"] > .25)
                                                 for x,y in zip(slow, fast)),
                            trigger=[[q["q"] for q in p if q["read"]["u"] > .25] for p in (slow, fast)],
                            distinct_outcome=sum(x["utility"] != y["utility"] for x,y in zip(slow, fast)))
                for j in (0, 1):
                    for other in ("frozen","constant"):
                        assert all(x["groups"] == y["groups"] and x["budget"] == y["budget"]
                                   for x,y in zip(path(0,"auto",j),path(0,other,j), strict=True))
            rows.append(item)
        output[field] = rows
    return output


if __name__ == "__main__":
    result = analyze()
    (HERE / "archive.json").write_text(json.dumps(result, indent=2) + "\n")
    for side in ["0","1"]:
        data = [r[side] for r in result["vacancies"]]
        print({k:fmean(d[k] for d in data) for k in data[0] if k != "changed"})
        print({k:sum(d["changed"][k] for d in data) for k in data[0]["changed"]})
    print("Grid upper", [round(r["tax_grid_upper"],4) for r in result["vacancies"]])
    for row in result["technology"]:
        print(row)
