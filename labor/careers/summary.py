"""Separate diagnostics for generated employment spells and aggregate series."""
import csv
from math import sqrt
from statistics import mean
from survey import HERE, OUT, write


def records(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def main():
    paths = records(OUT/"paths.csv")
    actual = records(HERE.parent/"evaluation.csv")[2::3]
    previous = [r for r in records(HERE.parent/"results/quarter.csv") if r["method"]=="duration"]
    totals,macro = [],[]
    for spec in ["duration","flexible","posted"]:
        rows = previous if spec=="duration" else [r for r in paths if r["mode"]==spec]
        assert {(int(r["q"]),int(r["seed"])) for r in rows} == {
            (q,s) for q in range(1,25) for s in range(271829,271893)}
        assert len(rows)==1536 and max(float(r["max_gap"]) for r in rows)<1e-8
        for metric in ("ur","vr","lfpr"):
            errors = []
            for q,obs in enumerate(actual,1):
                pred = mean(float(r[metric]) for r in rows if int(r["q"])==q)
                errors.append(pred-float(obs[metric]))
            macro.append((spec,metric,len(errors),sqrt(mean(e*e for e in errors))))
        if spec=="duration":
            continue
        for horizon in (7,24):
            sub = [r for r in rows if int(r["q"])<=horizon]
            def total(k):
                return sum(int(r[k]) for r in sub)
            n,s,l,sl,g,gl = map(total,("events","moves","loss20","moved_loss20","gap6","gap6_loss20"))
            totals.append((spec,horizon,n,s/n,l/n,sl/s,(l-sl)/(n-s),gl/g,(l-gl)/(n-g),
                           max(float(r["max_gap"]) for r in sub)))
    write("simulation","mode quarters events moved loss20 moved_loss same_loss long_loss short_loss max_gap",totals)
    write("macro","mode metric quarters rmse_pp",macro)


if __name__=="__main__":
    main()
