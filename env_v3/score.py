"""Score an already submitted law and a baseline on the same futures, without re-simulation."""
from itertools import combinations
from statistics import fmean

from env_v2.score import ranks
from .welfare import BASELINE, weighted


def evaluate(world, paths, preferences=BASELINE, weights=(.5,.5), *, liquidation=True):
    """Return None for the entire task if any required path failed."""
    return weighted([preferences.evaluate(world, path, liquidation=liquidation)
                     for path in paths], weights)


def compare(world, paths, reference, preferences=BASELINE, weights=(.5,.5), *, liquidation=True):
    """Reference moments always come from the reference allocation, including across futures."""
    result, base = [evaluate(world, group, preferences, weights, liquidation=liquidation)
                    for group in (paths,reference)]
    if result is None or base is None:
        return None
    return {k+"_cev": preferences.cev(result[k]-base[k],base[m])
            for k,m in (("utility","moment"),("bottom","bottom_moment"))}

def board(tasks, models, worlds, preferences=BASELINE, weights=(.5,.5), *, liquidation=True):
    """Each task maps policy names to raw paths. Rescore first, then rank."""
    table, values = {}, {}
    for key, answers in tasks.items():
        task = {name: evaluate(worlds[key], answers[name], preferences, weights,
                               liquidation=liquidation) for name in models}
        scores = {name: val and val["utility"] for name,val in task.items()}
        table[key] = dict(scores=scores, ranks=ranks(scores))
        values[key] = task
    summary, shared = {}, []
    if table:
        for name in models:
            summary[name] = dict(rank=fmean(x["ranks"][name] for x in table.values()),
                                 feasible=fmean(x[name] is not None for x in values.values()))
        for a,b in combinations(models,2):
            common = [(x[a],x[b]) for x in values.values() if x[a] and x[b]]
            effect = None
            if common:
                effect = preferences.cev(fmean(x["utility"]-y["utility"] for x,y in common),
                                         fmean(y["moment"] for x,y in common))
            shared.append(dict(a=a,b=b,n=len(common),cev=effect))
    return dict(tasks=table,summary=summary,shared=shared)
