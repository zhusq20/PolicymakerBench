"""Post-hoc analysis of v3 legacy laws. Run from the repository root with -m."""
import gzip
import json
from collections import defaultdict
from math import expm1, log
from statistics import fmean

from env_v3.audit import audit, require
from env_v3.engine import replay
from env_v3.law import Law, SPEC, money, person
from env_v3.welfare import low_ids
from .audit import near, table
from .evaluate import INDEX, OUT, save
from .trial import HERE, OWN, TASKS, check, old, read

DEST = HERE / "exits"
W = SPEC["weeks"]
D = 100 * W
BETA = SPEC["discount"]
TOTAL_WEIGHT = sum(BETA**i for i in range(20))
FACTUAL = ("Astra", "Sol", "current", "c3_auto")


def load():
    check()
    for file, digest in read(OUT / "manifest.json").items():
        require(old.sha(OUT / file) == digest, file)
    results = defaultdict(dict)
    with gzip.open(OUT / "ledger.jsonl.gz") as stream:
        for r in map(json.loads, stream):
            t = INDEX[r["case"], r["ownership"], "legacy"]
            m = r["model"]
            if m in FACTUAL and r["source_task"] == (t if m in FACTUAL[:2] else "control"):
                group = results[t, r["future"]]
                require(m not in group, t, m)
                group[m] = r["result"]
    require(len(results) == 32, "paths")
    laws = {r["task"]: r["law"] for r in table("policies")
            if r["profile"] == "legacy" and r["model"] == "Astra"}
    return results, laws, read("inputs.json")


def status(p):
    return "work" if p["hours"] else "search" if p["searching"] else "inactive"


def wallet(p):
    # All dividends are taxed jointly. Preserve gross components and the actual tax.
    require(p["claim"] == p["paid_claim"] == p["profit_share"] == 0, "unexpected flow")
    fields = {k: p[k] / D for k in (
        "wages", "wage_tax", "transfer", "home", "rebate", "ai_private", "ai_public",
        "dividend_tax", "resources", "opening", "consumption", "settlement")}
    c = fields["consumption"]
    lc = log(c)
    terminal = log((p["consumption"] + p["settlement"]) / D) - lc
    free = .08 * (1 - p["hours"]/40)
    search = -.15 * p["searching"]
    switch = -.06 * p["switched"]
    return dict(**fields, hours=p["hours"], net_wage=(p["wages"]-p["wage_tax"])/D,
                firms=(p["dividend"]-p["ai_private"]-p["ai_public"])/D,
                net_div=(p["dividend"]-p["dividend_tax"])/D,
                personal=max(0, p["transfer"])/D, surcharge=max(0, -p["transfer"])/D,
                fiscal=(p["transfer"]+p["rebate"])/D,
                lc=lc, terminal=terminal, free=free, search=search, switch=switch,
                u=lc+terminal+free+search+switch)


def incentive(world, shock, law, row, i):
    """Reprice the engine's reference offer for a nonemployed worker."""
    old_pay = world["old"][i]
    wage = world["scale"] * shock["wage"]
    cost = money(world["outside"] * shock["outside"] + .1 * old_pay, W)

    def payment(pay):
        return person(law, row["read"], old_pay, pay, 1, W)

    grant = payment(0)
    require(grant == row["households"][i]["transfer"], "unpaid benefit")
    out = dict(grant=grant/D)
    for name, pay, reserve in (("full", wage, cost), ("half", wage/2, .6*cost)):
        gross = money(pay, W)
        net = gross - round(SPEC["base_tax"] * gross)
        extra = payment(pay)
        out.update({name+"_"+k: x/D for k, x in dict(
            gross=gross, net=net, personal=extra, cost=reserve,
            gain=net+extra-grant-reserve, neutral=net-reserve).items()})
    full, half = out["full_gain"], out["half_gain"]
    require(max(full, half) <= 0, "inactive despite reference offer")
    out.update(best=max(full, half),
               neutral=max(out["full_neutral"], out["half_neutral"]) > 0,
               no_grant=max(full, half)+out["grant"] > 0,
               no_surcharge=max(full+max(0, -out["full_personal"]),
                                half+max(0, -out["half_personal"])) > 0)
    return out


def variations(src):
    terms = json.loads(src)
    formula = terms["person"]
    yield "no_grant", Law(json.dumps(terms | {
        "person": f"0 if (old>0)*(pay==0) else ({formula})"}))
    yield "no_surcharge", Law(json.dumps(terms | {"person": f"max(0,({formula}))"}))
    for name, changes in (("no_person", dict(person="0")), ("no_fund", dict(fund="0")),
                          ("neither", dict(person="0", fund="0"))):
        yield name, Law(json.dumps(terms | changes))


def summarize(group, base, rows):
    # Selection is identical on the two sides. Discount utility, not cash flows.
    n = len(rows)
    weights = [BETA**(r["q"]-1) for r in rows]
    a, b = ([r[m] for r in rows] for m in ("Astra", base))
    result = dict(group=group, base=base, n=n,
                  c_up=sum(x["consumption"] > y["consumption"] for x,y in zip(a,b)),
                  u_up=sum(x["u"] > y["u"] for x,y in zip(a,b)),
                  u_up_no_search=sum(x["u"]-x["search"] > y["u"]-y["search"]
                                     for x,y in zip(a,b)))
    for k in a[0]:
        w = weights if k in ("lc", "terminal", "free", "search", "switch", "u") else None
        for tag, side in (("a", a), ("b", b)):
            result[tag+"_"+k] = fmean((x[k] for x in side), weights=w)
        result["d_"+k] = result["a_"+k] - result["b_"+k]
    du = result["d_u"]
    near(du, sum(result["d_"+k] for k in ("lc","terminal","free","search","switch")))
    result.update(cev=100*expm1(du), no_search=100*expm1(du-result["d_search"]),
                  no_search_no_terminal=100*expm1(du-result["d_search"]-result["d_terminal"]),
                  consumption_only=100*expm1(result["d_lc"]+result["d_terminal"]),
                  contribution=du*sum(weights)/(32*22*TOTAL_WEIGHT))
    return result


def main():
    results, laws, cases = load()
    people, selection, offers, experiments, transitions = [], [], [], [], []
    for (t, future), paths in sorted(results.items()):
        s, o, _ = TASKS[t]
        case = cases[s][o]
        world = case["worlds"][0]
        shocks = case["paths"][int(future == "fast")]
        info = dict(task=t, case=s, ownership=o, future=future)
        law = Law(laws[t])
        require(law.digest == paths["Astra"]["law"] and set(paths) == set(FACTUAL), t)
        for name, variant in variations(laws[t]):
            paths[name] = replay(world, shocks, variant)
        for m, path in paths.items():
            audit(world, path)
            require(path["status"] == "FEASIBLE" and len(path["rows"]) == 20, t, m)
            seq = path["rows"]
            workers = [p for row in seq for p in row["households"][:20]]
            # Hold the search criterion fixed at the basic-tax reference wage.
            for shock in shocks:
                wage = money(world["scale"] * shock["wage"], W)
                cost = world["outside"] * shock["outside"] + .1 * max(world["old"])
                require(wage - round(SPEC["base_tax"]*wage) > money(cost, W), t)
            inactive_rate = sum(x["inactive"]*BETA**j for j,x in enumerate(seq)) / (22*TOTAL_WEIGHT)
            experiments.append(dict(**info, model=m, jobs=path["employment"],
                inactive=fmean(x["inactive"] for x in seq), failed=fmean(x["failed"] for x in seq),
                net_output=path["output"]/100, worker_c=fmean(p["consumption"]/D for p in workers),
                worker_div=fmean((p["dividend"]-p["dividend_tax"])/D for p in workers),
                subscription=fmean(x["budget"]["subscription"]/100 for x in seq),
                revenue=fmean(x["budget"]["revenue"]/100 for x in seq),
                tech_levy=fmean(x["groups"]["firms"]["levy"]/100 for x in seq),
                div_tax=fmean(sum(p["dividend_tax"] for p in x["households"])/100 for x in seq),
                fixed_search_u=path["utility"]-.15*inactive_rate,
                utility=path["utility"], bottom=path["bottom"]))
        for i in range(22):
            worker = i < 20
            init = i < world["initial"]
            who = dict(**info, uid=i, initial_job=int(init), low=int(i in low_ids(world)))
            prev = "work" if init else "unknown"
            history = []
            for j, shock in enumerate(shocks):
                p = {m: path["rows"][j]["households"][i] for m,path in paths.items()}
                state = status(p["Astra"]) if worker else "owner"
                key = dict(**who, q=j+1, state=state, prev=prev,
                           **{m+"_state":status(p[m]) for m in paths if worker})
                r = dict(**key, **{m:wallet(x) for m,x in p.items()})
                people.append(r)
                if state == "inactive":
                    require(history, "missing previous period")
                    r["previous"] = history[-1]["Astra"]
                    offers.append(dict(**key, **incentive(world, shock, law, paths["Astra"]["rows"][j], i)))
                    selection.append(r)
                history.append(r)
                prev = state
            if not worker:
                continue
            inactive = [r for r in history if r["state"] == "inactive"]
            if not inactive:
                continue
            data = dict(**who, quarters=len(inactive), first=inactive[0]["q"],
                        from_job=sum(r["prev"]=="work" for r in inactive),
                        last4=int(all(r["state"]=="inactive" for r in history[-4:])),
                        early_work=sum(r["state"]=="work" for r in history[:5]))
            for window, subset in (("all", history), ("inactive", inactive)):
                z = summarize("", "Sol", subset)
                data.update({window+"_"+k:z[k] for k in (
                    "a_consumption","b_consumption","d_consumption","d_u","cev","no_search")})
            transitions.append(data)

    summaries = []
    def add(group, rows, bases=("Sol",)):
        if rows:
            summaries.extend(summarize(group, b, rows) for b in bases)

    add("all", people)
    add("inactive", selection, ("Sol", "current", "c3_auto", "no_person", "no_fund",
                                "neither", "no_grant", "no_surcharge"))
    add("other", [r for r in people if r["state"]!="inactive"])
    add("direct", [r for r in selection if r["prev"]=="work"], ("previous",))
    add("from_search", [r for r in selection if r["prev"]=="search"], ("previous",))
    min_q = {}
    for r in selection:
        if r["prev"] == "work":
            min_q.setdefault((r["task"], r["future"], r["uid"]), r["q"])
    add("first_direct", [r for r in selection if r["prev"]=="work" and
        r["q"]==min_q[(r["task"],r["future"],r["uid"])]], ("previous",))
    for col, values in (("ownership", OWN), ("case", cases), ("future", ("slow", "fast")),
                        ("low", (0,1)), ("initial_job", (0,1)), ("prev", ("work","search","inactive","unknown")),
                        ("task", laws), ("Sol_state", ("work","search")), ("current_state", ("work","search")),
                        ("no_person_state", ("work","search","inactive"))):
        for v in values:
            rows = [r for r in selection if r[col]==v]
            add(f"{col}={v}", rows, ("current",) if col=="current_state" else ("Sol",))
    for o in OWN:
        for v in ("work","search"):
            add(o+"_"+v, [r for r in selection if r["ownership"]==o and r["Sol_state"]==v])
    for label, cohort in (
        ("ever", transitions), ("initial_to_last4", [x for x in transitions if x["initial_job"] and x["last4"]]),
        ("direct_ever", [x for x in transitions if x["from_job"]]),
        ("early_to_last4", [x for x in transitions if x["early_work"] and x["last4"]])):
        ids = {(x["task"],x["future"],x["uid"]) for x in cohort}
        rows = [r for r in people if (r["task"],r["future"],r["uid"]) in ids]
        add(label, rows, ("Sol","current"))
        for period, subset in (("early", [r for r in rows if r["q"]<=5]),
                               ("late", [r for r in rows if r["q"]>=17])):
            add(label+"_"+period, subset)
    parts = [x["contribution"] for x in summaries if x["base"]=="Sol"
             and x["group"] in ("inactive","other")]
    near(summaries[0]["d_u"], sum(parts))
    near(summaries[0]["d_u"], fmean(x["utility"] for x in experiments if x["model"]=="Astra")
         - fmean(x["utility"] for x in experiments if x["model"]=="Sol"))
    out = []
    for r, offer in zip(selection, offers, strict=True):
        out.append(dict(**offer, **{m+"_"+k:x for m in (*FACTUAL,"previous") for k,x in r[m].items()}))
    DEST.mkdir(exist_ok=True)
    for title, data in (("summary",summaries), ("matched",out), ("workers",transitions),
                        ("replays",experiments)):
        save(DEST, title, data)
    print(len(people), len(selection), len(transitions), len(experiments))


if __name__ == "__main__":
    main()
