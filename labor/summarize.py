"""Score the standalone forecasts and the integrated US experiment separately."""
import csv
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, quantiles

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
SPECS = ("original", "global", "local", "buffer", "net", "duration")
FLOWS = ("EU", "EN", "switch", "UE", "UN", "NE", "NU")


def read(path):
    with path.open() as f:
        for row in csv.DictReader(f):
            yield {k: v if k in ("method", "metric", "origin", "month", "cutoff") else float(v)
                   for k, v in row.items() if v != ""}


def write(name, header, rows):
    with (OUT / name).open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split(","))
        for row in rows:
            w.writerow(round(v, 7) if isinstance(v, float) else v for v in row)


def score():
    errors = defaultdict(list)
    for r in read(OUT / "predictions.csv"):
        date = r["month"]
        phase = ("2008-09" if date < "2010" else "2010-14" if date < "2015" else
                 "2015-19" if date < "2020" else "2020-21" if date < "2022" else "2022-25")
        for period in ("all", phase):
            k = (r["cutoff"], period, int(r["horizon"]), r["metric"], r["method"])
            errors[k].append(r["predicted"]-r["actual"])
    for (cut, period, h, metric, model), v in errors.items():
        if period == "all":
            assert len(v) == (85 if cut == "2007-12" else 130)-h
        yield cut, period, h, metric, model, len(v), math.sqrt(mean(x*x for x in v)), mean(map(abs,v)), mean(v)


def distribution(x):
    q = quantiles(x, n=20, method="inclusive")
    return mean(x), q[0], q[-1]


def macro(history):
    quarters = defaultdict(list)
    for r in read(OUT / "quarter.csv"):
        assert r["max_gap"] < 1e-8 and r["E"]+r["U"]+r["N"] == 2700
        quarters[r["method"], int(r["q"])].append(r)
    assert len(quarters) == len(SPECS)*24
    for (method, q), rows in quarters.items():
        assert len(rows) == len({r["seed"] for r in rows}) == 64
        for metric in ("ur", "lfpr", "vr", "gdp_ratio", "wage_ratio", "debt", "coexist"):
            values = [int(r["V"]>0 and r["U"]>0) if metric=="coexist" else r[metric] for r in rows]
            ref = history[q*3].get(metric, "") if q*3 in history else ""
            yield method, q, metric, len(rows), *distribution(values), ref


def monthly(history):
    groups = defaultdict(list)
    for r in read(OUT / "monthly.csv"):
        assert r["E"] == r["E0"] - r["EU"] - r["EN"] + r["UE"] + r["NE"]
        assert r["U"] == r["U0"] - r["UE"] - r["UN"] + r["EU"] + r["NU"]
        assert r["filled"] == r["switch"] + r["UE"] + r["NE"]
        groups[r["method"], int(r["t"])].append(r)
    assert len(groups) == (len(SPECS)-1)*72
    for (method, t), rows in groups.items():
        assert len(rows) == len({r["seed"] for r in rows}) == 64
        ref = history[t] if t in history else {}
        for k in FLOWS + ("long", "mean_fill_months", "vacancies_per_hire", "forced"):
            actual = ""
            if k in FLOWS:
                src = "E" if k=="switch" else k[0]
                values = [100*r[k]/r[src+"0"] for r in rows if r[src+"0"]]
                if k in ref:
                    actual = 100*ref[k] if k=="switch" else 100*ref[k]/sum(ref[src+j] for j in "EUN")
            elif k == "long":
                if t < 7:  # do not score left-censored initial spells
                    continue
                values = [100*r[k]/r["U"] for r in rows if r["U"]]
                actual = ref.get("long","")
            elif k == "forced":
                values = [100*r[k]/r["E0"] for r in rows]
            elif k == "mean_fill_months":
                values = [r["months_open"]/r["filled"] for r in rows if r["filled"]]
            else:
                values = [r["V"]/r["filled"] for r in rows if r["filled"]]
                if ref:
                    actual = ref["V"]/ref["hires"]
            yield method, t, k, len(values), *distribution(values), actual


def duration():
    # Diagnostic with perfect knowledge of realised monthly retention, never
    # used to initialise, calibrate or score forecasts. Six months separate
    # the first and seventh observations. Population margins are omitted.
    rows = list(read(ROOT / "panel.csv"))
    for i in range(6,len(rows)):
        stay = math.prod(r["UU"]/(r["UU"]+r["UE"]+r["UN"]) for r in rows[i-5:i+1])
        yield rows[i]["month"], 100*rows[i-6]["U"]*stay/rows[i]["U"], rows[i]["long"]


def comparisons():
    # Avoid treating seeds as independent historical observations.
    block = defaultdict(list)
    origin = next(r for r in read(ROOT/"panel.csv") if r["month"]=="2024-12")
    for source in ("macro", "flows"):
        for r in read(OUT/(source+".csv")):
            if "reference" not in r:
                continue
            k = r["metric"]
            block[source,k,r["method"]].append((r["mean"],r["reference"]))
            if source == "macro" and r["method"] == "original":
                block[source,k,"last"].append((origin[k],r["reference"]))
    for r in read(OUT/"duration_test.csv"):
        for k in ("homogeneous","duration","last"):
            block[r["cutoff"],"long",k].append((r[k],r["reported"]))
    for (source,metric,method),v in block.items():
        yield (source,metric,method,len(v),mean(a for a,b in v),mean(b for a,b in v),
               math.sqrt(mean((a-b)**2 for a,b in v)),mean(abs(a-b) for a,b in v))


def main():
    history = dict(enumerate(read(ROOT / "evaluation.csv"),1))
    assert len(history) == 21
    write("duration.csv","month,homogeneous_pct,reported_pct",duration())
    write("scores.csv","cutoff,period,horizon,metric,method,n,rmse_pp,mae_pp,bias_pp",score())
    write("macro.csv","method,q,metric,n,mean,p05,p95,reference",macro(history))
    write("flows.csv","method,t,metric,n,mean,p05,p95,reference",monthly(history))
    write("comparison.csv","source,metric,method,n,model_mean,observed_mean,rmse,mae",comparisons())


if __name__ == "__main__":
    main()
