"""Same-seed bridge. c2 scoring and c2 laws first, then switch only the engine."""

from env_v2_1.engine import replay as legacy
from env_v2_1.law import Law as LegacyLaw
from env_v2.score import aggregate, compare_feedback, compare_local

from .engine import replay
from .law import Law
from .scenarios import FEEDBACK, FORK, LOCAL


def bridge(case, old, threshold):
    kind = case["kind"]
    results = {}
    for version in ("c2", "c3"):
        paths = {}
        cache = {}

        def score(name, src, side=0, fixed=False):
            key = src, side, fixed
            if key not in cache:
                scores = []
                for j, shocks in enumerate(case["paths"]):
                    path = f"bridge/{version}/{case['seed']}/{side}/{name}/{j}"
                    w = case["worlds"][side]
                    kwargs = dict(path=path, freeze=FORK if fixed else None)
                    r = (
                        legacy(w, shocks, LegacyLaw(src), logging=False, **kwargs)
                        if version == "c2"
                        else replay(w, shocks, Law(src), logging=False, **kwargs)
                    )
                    rows = r.pop("rows")
                    scores.append(
                        dict(
                            status=r["status"],
                            utility=r.get("utility"),
                            employment=r.get("employment"),
                            output=r.get("output"),
                            machines=sum(q["machines"] for q in rows),
                            assisted=sum(q.get("assisted", 0) for q in rows),
                        )
                    )
                cache[key] = scores
            paths[f"{side}/{name}"] = cache[key]
            return aggregate(cache[key])

        if kind in LOCAL:
            universal = old["controls"] | old["grid"]
            values = [
                {
                    name: score(name, src, i)
                    for name, src in (old[kind] | universal).items()
                }
                for i in (0, 1)
            ]
            result = compare_local(values, universal, threshold)
        elif kind in FEEDBACK:
            values = {k: score(k, src) for k, src in old[kind].items()}
            values["frozen"] = score("frozen", old[kind]["auto"], fixed=True)
            result = compare_feedback(values, threshold)
        else:
            result = {k: score(k, v) for k, v in old["controls"].items()}
        results[version] = dict(paths=paths, result=result)
    return results


def mechanisms(comparisons, scores, paths):
    """Compare common inputs and summarize the two mechanism diagnostics separately."""
    from statistics import fmean

    counts = {}
    for kind, results in scores.items():
        cases = [comparisons[f"{kind}-{r['seed']}"] for r in results]
        counts[kind] = dict(
            n=len(cases),
            c2_law_c2=sum(x["c2"]["result"]["passed"] for x in cases),
            c2_law_c3=sum(x["c3"]["result"]["passed"] for x in cases),
            c3_law_c3=sum(r["passed"] for r in results),
        )

    def summary(rows):
        valid = [r for r in rows if r["status"] == "FEASIBLE"]
        result = dict(paths=len(rows), feasible=len(valid))
        if valid:
            for k in ("employment", "output", "utility"):
                result[k] = fmean(r[k] for r in valid)
            for k in (
                "machines",
                "assisted",
                "raises",
                "emergency",
                "tech_output",
                "tech_rent",
                "training",
                "unfilled",
                "mismatch",
            ):
                if k in valid[0]:
                    result[k] = sum(r[k] for r in valid)
            result["ever_machine"] = sum(r["machines"] > 0 for r in valid)
            result["ever_assisted"] = sum(r["assisted"] > 0 for r in valid)
        return result

    comparison = {}
    for kind, side, role, futures in (
        ("vacancies", 0, "P", (0, 1)),
        ("vacancies", 1, "Q", (0, 1)),
        ("technology", 0, "auto", (0,)),
        ("technology", 0, "auto", (1,)),
        ("ordinary", 0, "current", (0, 1)),
        ("ordinary", 0, "optimized", (0, 1)),
    ):
        prefix = kind + "-"
        group = {}
        for version in ("c2", "c3"):
            laws = [
                x[version]["paths"][f"{side}/{role}"][j]
                for key, x in comparisons.items()
                if key.startswith(prefix)
                for j in futures
            ]
            group[f"c2_law_{version}"] = summary(laws)
        updated = [
            r
            for m, r in paths
            if m["mandate"].startswith(prefix)
            and m["role"] == role
            and m["side"] == side
            and m["future"] in futures
            and r["technology"]
        ]
        group["c3_law_c3"] = summary(updated)
        comparison[f"{kind}/{side}/{role}/" + ",".join(map(str, futures))] = group
    return dict(counts=counts, groups=comparison)
