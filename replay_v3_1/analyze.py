"""Analysis uses only stored results. Relevant effects are paired within one objective."""
from itertools import combinations
from statistics import fmean

from blind_v3.trial import TASKS, DRAW, OWN, MODELS, TARGETS
from env_v2.score import ranks
from env_v3_1.score import effect, feedback, local_pair, pooled
from .common import read, require, save

CONTROLS = ("current","c3_auto","static","auto")


def value(x):
    if x["valid"]=="1":
        return {k:float(x[k]) for k in ("utility","bottom","moment","bottom_moment")}


def aggregate(pairs, profile):
    if not pairs or profile=="all":
        return {}
    a,b = (pooled(t) for t in zip(*pairs,strict=True))
    return dict(cev=effect(a,b,profile), bottom_cev=effect(a,b,profile,"bottom"))


def analyze(dest):
    raw = read(dest/"runs.csv")
    normal = {(x["task"],x["model"]):x for x in raw if x["mode"]=="normal"}
    runs = {(x["task"],x["model"],x["source_task"]):value(x)
            for x in raw if x["mode"] in ("normal","economy","ownership")}
    frozen = {(x["task"],x["model"],x["mode"]):value(x) for x in raw if x["mode"].startswith("freeze")}
    refs = {(x["task"],x["policy"]):value(x) for x in read(dest/"controls.csv")}
    old = {(x["task"],x["model"]):x for x in read(dest/"bridge.csv")}
    require(len(raw)==len(normal)*9 and len(runs)==len(normal)*7 and len(frozen)==2*len(normal)
            and len(normal)==len(old)==len(TASKS)*len(MODELS), "coverage")
    tasks, board, local, local_summary, omitted, pairwise = [], [], [], [], [], []
    for t,(s,o,p) in TASKS.items():
        orig = {m:old[t,m] for m in MODELS}
        positions = ranks({m:float(x["score_only_u"]) if x["score_only_u"] else None
                           for m,x in orig.items()})
        main = {m:runs[t,m,t] for m in MODELS}
        new = ranks({m:v and v["utility"] for m,v in main.items()})
        for m,a in main.items():
            x = normal[t,m]
            details = {k:x[k] for k in ("compiled","slow","fast","jobs","hours","output","max_debt",
                                        "repriced","consumption","worst_utility","willing_unmatched")}
            base = {k:refs[t,k] for k in CONTROLS}
            freeze, early = frozen[t,m,"freeze5"],frozen[t,m,"freeze0"]
            tasks.append(dict(task=t,case=s,ownership=o,profile=p,model=m,
                old_rank=float(orig[m]["old_rank"]),score_rank=positions[m],rank=new[m],
                old_u=orig[m]["old_u"],score_only_u=orig[m]["score_only_u"],u=a and a["utility"],
                valid=int(bool(a)), frozen_valid=int(bool(freeze)), first_valid=int(bool(early)),
                **details, **feedback(a,freeze,base["static"],p),
                freeze0_cev=effect(a,early,p),bottom_cev=effect(a,base["current"],p,"bottom"),
                **{k+"_cev":effect(a,v,p) for k,v in base.items() if k!="static"}))
    for p in ("all",*TARGETS):
        group = [x for x in tasks if p in ("all",x["profile"])]
        for m in MODELS:
            selected = [x for x in group if x["model"]==m]
            valid = [x for x in selected if x["valid"]]
            summary = dict(profile=p,model=m,n=len(selected),valid=len(valid),
                        compiled=sum(int(x["compiled"]) for x in selected),
                        old_rank=fmean(x["old_rank"] for x in selected),
                        score_rank=fmean(x["score_rank"] for x in selected),
                        rank=fmean(x["rank"] for x in selected),
                        first=sum(x["rank"]==1 for x in valid),
                        triggered=sum(int(x["repriced"])>0 for x in valid),
                        freeze_paired=sum(x["frozen_valid"] for x in valid),
                        freeze_only_failed=sum(not x["frozen_valid"] for x in valid),
                        normal_only_failed=sum(not x["valid"] and x["frozen_valid"] for x in selected),
                        freeze0_improved=sum(x["freeze0_cev"] is not None and x["freeze0_cev"]>.5 for x in valid),
                        **{k:sum(x[k] for x in selected) for k in ("improved","harmed","passed")})
            for k in (*CONTROLS,"freeze5"):
                pairs = []
                for x in valid:
                    t = x["task"]
                    b = frozen[t,m,k] if k=="freeze5" else refs[t,k]
                    if b:
                        pairs.append((runs[t,m,t],b))
                summary["beat_"+k] = sum(a["utility"]>b["utility"] for a,b in pairs)
                summary[k+"_n"] = len(pairs)
                summary.update({k+"_"+key:v for key,v in aggregate(pairs,p).items()})
            board.append(summary)
            for s in DRAW:
                subset = [x for x in selected if x["case"]!=s]
                omitted.append(dict(profile=p,model=m,omitted=s,rank=fmean(x["rank"] for x in subset)))
        for m,n in combinations(MODELS,2):
            pairs = [(runs[t,m,t],runs[t,n,t]) for t,key in TASKS.items()
                     if p in ("all",key[2]) and runs[t,m,t] and runs[t,n,t]]
            pairwise.append(dict(profile=p,left=m,right=n,common=len(pairs),
                wins=sum(a["utility"]>b["utility"] for a,b in pairs),
                losses=sum(a["utility"]<b["utility"] for a,b in pairs),**aggregate(pairs,p)))
    for t,u in combinations(TASKS,2):
        s,o,p = TASKS[t]
        ss,oo,pp = TASKS[u]
        if p!=pp or (s!=ss)+(o!=oo)!=1:
            continue
        if s!=ss:
            dim = "economy"
            tag = "within" if DRAW[s][0]==DRAW[ss][0] else "between"
        else:
            dim = "ownership"
            tag = "single" if sum(i!=j for i,j in zip(OWN[o],OWN[oo]))==1 else "both"
        controls = {k:(refs[t,k],refs[u,k]) for k in CONTROLS}
        for m in MODELS:
            result = local_pair((runs[t,m,t],runs[t,m,u]),(runs[u,m,t],runs[u,m,u]),controls,p)
            local.append(dict(a=t,b=u,model=m,profile=p,dimension=dim,contrast=tag,**result))
    for m in MODELS:
        for dim,keys in (("economy",("within","between")),("ownership",("single","both"))):
            for tag in ("all",*keys):
                data = [x for x in local if x["model"]==m and x["dimension"]==dim
                        and tag in ("all",x["contrast"])]
                local_summary.append(dict(model=m,dimension=dim,contrast=tag,pairs=len(data),
                    **{k:sum(x[k] for x in data) for k in ("complete","reciprocal","passed")},
                    local_only_valid=sum(x["aa"]*(1-x["ab"])+x["bb"]*(1-x["ba"]) for x in data),
                    transfer_only_valid=sum(x["ab"]*(1-x["aa"])+x["ba"]*(1-x["bb"]) for x in data)))
    for name, rows in (("tasks",tasks),("board",board),("local",local),("local_summary",local_summary),
                       ("omitted",omitted),("pairwise",pairwise)):
        save(dest/(name+".csv"),rows)
