"""New paired tasks: reference policies, sequential controller and archival transfer."""
import json
from blind_v3.trial import MODELS, TASKS, OWN, DRAW, old, read
from env_v3.design import CURRENT, RULES
from env_v3.law import DEFAULTS, Law
from env_v3_1.scenarios import panel
from env_v3_1.score import feedback, effect, local_pair
from .common import save, require, simulate, describe, encode


def at_publication(source, published):
    """Turn an automatic reference law into fixed terms at a review date."""
    import ast

    class Substitute(ast.NodeTransformer):
        def visit_Name(self, node):
            return ast.Constant(published[node.id]) if node.id in DEFAULTS else node

    terms = {k: ast.unparse(Substitute().visit(ast.parse(v,mode="eval")))
             for k,v in json.loads(source).items()}
    return Law(encode(terms)).source


def governance(case, auto, profile="legacy"):
    opening = at_publication(auto, DEFAULTS)
    def revise(public):
        return at_publication(auto, public["history"][-1]["published"])
    committed, _ = simulate(case,opening,profile)
    adjusted, paths = simulate(case,opening,profile,revise=revise)
    return dict(initial_valid=int(bool(committed)), revised_valid=int(bool(adjusted)),
                initial_u=committed and committed["utility"], revised_u=adjusted and adjusted["utility"],
                revision_cev=effect(adjusted,committed,profile),
                revisions=encode([x["decisions"] for x in paths]))


def selected_task(task):
    # A balanced rotation over origin, ownership and target. Same assignment for all models.
    s,o,p = TASKS[task]
    a, b = list(DRAW).index(s),list(OWN).index(o)
    return 4*a + (b ^ a)


def build(dest, choices):
    controls, local, transfers = [], [], []
    for i,(seed,axis,shock,pair) in enumerate(panel()):
        group = dict(seed=seed,axis=axis,shock=shock)
        sources = {k:v["law"] for k,v in choices[axis+"-"+shock]["legacy"].items()}
        sources.update(current=CURRENT.source,c3=RULES["c3_auto"].source)
        outcomes = []
        for side,c in zip(("low","high"),pair,strict=True):
            scores = {k:simulate(c,src)[0] for k,src in sources.items()}
            outcomes.append(scores)
            live = sources["auto_"+side]
            frozen = simulate(c,live,freeze=5)[0]
            normal, static = scores["auto_"+side], scores["static_"+side]
            controls.append(dict(**group, side=side,
                normal=int(bool(normal)), frozen=int(bool(frozen)), static=int(bool(static)),
                **feedback(normal,frozen,static,"legacy"), **governance(c,live)))
            for task,(_,_,p) in TASKS.items():
                if selected_task(task)!=i:
                    continue
                for model in MODELS:
                    src = old.decode(read(f"calls/{task}-{model}.json"))[0]
                    value,paths = simulate(c,src,p)
                    fix,other = simulate(c,src,p,freeze=5)
                    transfers.append(dict(**group, side=side, task=task, model=model, profile=p,
                        valid=int(bool(value)), frozen=int(bool(fix)), **describe(paths),
                        frozen_slow=other[0]["status"], frozen_fast=other[1]["status"],
                        utility=value and value["utility"], frozen_u=fix and fix["utility"],
                        freeze_cev=effect(value,fix,p)))
        a,b = outcomes
        for kind in ("static","auto"):
            x,y = kind+"_low",kind+"_high"
            refs = {k:(a[k],b[k]) for k in ("current","c3","static_common","auto_common")}
            local.append(dict(**group,bank=kind,**local_pair((a[x],a[y]),(b[x],b[y]),refs,"legacy")))
    require(len(transfers)==2*len(TASKS)*len(MODELS), "transfer coverage")
    save(dest/"stress_local.csv",local)
    save(dest/"stress_dynamic.csv",controls)
    save(dest/"transfer.csv",transfers)
