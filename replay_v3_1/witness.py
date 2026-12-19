"""Repeat the old counterexample in both engines, including 32 extra seeds."""
from itertools import product

from blind_v3.trial import read, DRAW, OWN
from env_v3.engine import replay as previous
from env_v3.law import policy
from env_v3.score import evaluate as old_score
from env_v3_1.scenarios import generate
from env_v3_1.score import effect, evaluate, PROFILES
from .common import save, require, simulate


def proposals(w, aid=450):
    base = f"{aid}*lost if pay==0 else -.35*pay"
    return [policy(".5*(1-staff)", "0", term, ".35*div", "1")
            for term in (base, f"0 if pay=={w['scale']} else ({base})")]


def compare(case, aid=450):
    w = case["worlds"][0]
    laws = proposals(w, aid)
    old = [[previous(w, path, law) for path in case["paths"]] for law in laws]
    new = [simulate(case, law.source)[1] for law in laws]
    x,y = [old_score(w, pair) for pair in old]
    require(x and y, "old counterexample failed")
    out = dict(aid=aid, old_utility_delta=x["utility"]-y["utility"], old_cev=effect(x,y,"legacy"))
    for name, (a,b) in (("old",old), ("new",new)):
        status = lambda pair: "|".join(r["status"]+"@"+str(r.get("q","end")) for r in pair)
        require(status(a)==status(b), "eligibility diverged")
        out[name+"_status"] = status(a)
        rows = [(r,t) for one,two in zip(a,b,strict=True)
                for r,t in zip(one["rows"],two["rows"],strict=True)]
        people = [(p,q) for r,t in rows for p,q in zip(r["households"],t["households"],strict=True)]
        same_people = all(p[k]==q[k] for p,q in people for k in p if k!="searching")
        same_market = all(r[k]==t[k] for r,t in rows for k in
                          ("groups","budget","ai","filled","net_output","invest"))
        out[name+"_accounts_equal"] = int(same_people and same_market)
        out[name+"_changed_labels"] = sum(p["searching"]!=q["searching"] for p,q in people)
        out[name+"_wage_hits"] = sum(p["wages"]==w["scale"]*1300 for p,q in people)
        if name=="old":
            out["score_only_cev"] = effect(evaluate(w,a), evaluate(w,b), "legacy")
            if same_people:
                require(out["score_only_cev"] == 0, "score on identical experiences")
        if name=="new":
            # Ignore callback trace metadata, but not actual payments or public history.
            def payments(r):
                return [(ch,uid,v) for ch,uid,trace,v in r["events"] if v]
            require(all(all(r[k]==t[k] for k in r if k!="events") and payments(r)==payments(t)
                        for r,t in rows), "policies are no longer observationally equivalent")
            for profile in PROFILES:
                left, right = [evaluate(w, pair, profile) for pair in (a,b)]
                require(left==right, "phantom wage premium", profile)
                out["new_"+profile+"_cev"] = effect(left,right,profile)
    return out


def build(dest):
    original = read("inputs.json")
    rows = [dict(group="original", case=s, ownership=o, **compare(original[s][o]))
            for s,o in product(DRAW, OWN)]
    require(all(r["old_accounts_equal"] and r["old_cev"]>0 for r in rows), "old witness lost")
    for i in range(32):
        seed = 80620000+i
        case = generate(("technology","ordinary")[i%2],seed,pooled=0,ai_pooled=0)
        rows.append(dict(group="additional",case=seed,ownership="private",**compare(case)))
    # Additional lower-transfer check, since exit eligibility can change feasibility.
    rows.extend(dict(group="low_transfer", case=s, ownership=o, **compare(original[s][o],200))
                for s,o in product(DRAW, OWN))
    save(dest/"witness.csv",rows)
