"""Estimate the conditional distribution of occupations and real weekly earnings."""
from collections import defaultdict
from math import exp, log
from statistics import mean
from survey import CUTOFF, OCC, NAMES, load, write, official

CUTS = (600, 900, 1400)
BANDS = range(1,5)
GAPS = range(1,4)
# Weakly informative prior centres, one per pay-ratio bin.
CENTRES = (.45,.7,.9,1.09,1.34,1.8)


def band(pay):
    return 1+sum(pay>=t for t in CUTS)


def bucket(x):
    return int(x>.6)+int(x>.8)+int(x>=1)+int(x>=1.2)+int(x>=1.5)


def quantile(pairs,q):
    rank = sum(w for _,w in pairs)*q
    for x,w in sorted(pairs):
        rank -= w
        if rank<=0:
            return x
    raise ValueError("Empty sample")


def combine(counts, prior, strength):
    return [(x+strength*p)/(sum(counts)+strength) for x,p in zip(counts,prior)]


def profiles(base):
    total = sum(w for sample in base.values() for _,w in sample)
    return {k:(sum(w for _,w in sample)/total, quantile(sample,.5),
               *(quantile(sample,(i+.5)/10) for i in range(10))) for k,sample in base.items()}


def destinations(rows,profile):
    cnt = defaultdict(lambda:[0.]*22)
    normal = mean(r.weight for r in rows)
    for r in rows:
        for key in ((),(r.origin,), (r.origin,r.gap)):
            cnt[key][r.dest-1] += r.weight/normal
    prior = combine(cnt[()], [profile[k][0] for k in OCC], 1)
    dist = {}
    for o in OCC:
        pooled = combine(cnt[o,],prior,10)
        for g in GAPS:
            dist[o,g] = combine(cnt[o,g],pooled,60)
    # Shift the odds of changing occupation by prior pay. Preserve the
    # relative probabilities of the 21 other destinations. Band 0 is unknown.
    result = {(o,g,0):q for (o,g),q in dist.items()}
    for b in BANDS:
        sample = [r for r in rows if r.old>0 and band(r.old)==b]
        mass = defaultdict(float)
        moves = 0.
        for r in sample:
            mass[r.origin,r.gap] += r.weight
            moves += r.weight*r.moved
        lo,hi = 0.,100.
        for _ in range(50):
            odds = (lo+hi)/2
            expected = 0.
            for (o,g),w in mass.items():
                stay = dist[o,g][o-1]
                expected += w*(1-stay)*odds/(stay+(1-stay)*odds)
            if expected < moves:
                lo = odds
            else:
                hi = odds
        for (o,g),q in dist.items():
            adj = [x if d==o else x*odds for d,x in enumerate(q,1)]
            result[o,g,b] = [x/sum(adj) for x in adj]
    return result,prior


def wages(rows,profile):
    # Back off to broader groups in sparse cells. A cell consists of weighted
    # counts and sums of log pay ratios, kept separately within each bin.
    cnt = defaultdict(lambda:[0.]*6)
    sums = defaultdict(lambda:[0.]*6)
    normal = mean(r.weight for r in rows)
    for r in rows:
        k = (band(r.old),r.moved,r.gap,band(profile[r.dest][1]))
        j = bucket(r.ratio)
        for length in range(5):
            cnt[k[:length]][j] += r.weight/normal
            sums[k[:length]][j] += r.weight/normal * log(min(2.5,max(.2,r.ratio)))

    def smooth(k):
        p,m = [1/6]*6, list(map(log,CENTRES))
        for depth,s in enumerate((1,40,30,30,45)[:len(k)+1]):
            n,tot = cnt[k[:depth]],sums[k[:depth]]
            m = [(v+s*w*a)/(c+s*w) for c,v,w,a in zip(n,tot,p,m)]
            p = combine(n,p,s)
        return p,list(map(exp,m))

    model = {(b,m,g,d):smooth((b,m,g,d)) for b in BANDS for m in (0,1) for g in GAPS for d in BANDS}
    return model, smooth(()), {b:smooth((b,)) for b in BANDS}


def recenter(wage, rows, profile):
    # Preserve the within-bin earnings representatives. Apply the same bin
    # multipliers to all cells, matching the recent training distribution
    # after averaging over its observed covariates.
    latest = [r for r in rows if r.survey >= CUTOFF-2]
    mass = defaultdict(float)
    target = [0.]*6
    total = sum(r.weight for r in latest)
    for r in latest:
        mass[band(r.old),int(r.moved),r.gap,band(profile[r.dest][1])] += r.weight/total
        target[bucket(r.ratio)] += r.weight/total
    adjusted = wage.copy()
    for _ in range(100):
        fitted = [sum(w*adjusted[k][0][j] for k,w in mass.items()) for j in range(6)]
        if max(abs(x-y) for x,y in zip(fitted,target)) < 1e-10:
            return adjusted
        for k,(probs,ratios) in adjusted.items():
            q = [p*t/f for p,t,f in zip(probs,target,fitted)]
            adjusted[k] = ([v/sum(q) for v in q],ratios)
    raise ArithmeticError("Wage calibration failed to converge")


def train(base,waves):
    rows = [r for y in waves if y<=CUTOFF for r in waves[y] if r.match and r.weeks>0]
    assert max(r.lost for r in rows) < CUTOFF
    profile = profiles(base)
    transition,prior = destinations(rows,profile)
    pairs = [r for r in rows if r.paired]
    wage,flat,pay = wages(pairs,profile)
    recent = recenter(wage,pairs,profile)
    move = sum(r.weight*r.moved for r in rows)/sum(r.weight for r in rows)
    _,recent_flat,recent_pay = wages([r for r in pairs if r.survey>=CUTOFF-2],profile)
    return profile,transition,prior,recent,flat,pay,wage,move,recent_flat,recent_pay


def export(model):
    profile,transition,_,wage,*_ = model
    write("occupations","code name share median "+" ".join(f"q{i}" for i in range(5,100,10)),
          ((o,NAMES[o-1],*v) for o,v in profile.items()))
    write("transitions","origin gap old_band "+" ".join(NAMES),((*k,*p) for k,p in transition.items()))
    write("wages","old_band moved gap destination_band "+" ".join(f"p{i}" for i in range(6))
          +" "+" ".join(f"ratio{i}" for i in range(6)),((*k,*p,*v) for k,(p,v) in wage.items()))


def audit(waves):
    assert official(waves[2026]) == [1942,1593,369,317,354,302]
    write("bls","survey old_fulltime new_fulltime down20 smaller_loss small_gain up20",
          ((y,*official(rr)) for y,rr in waves.items()))
    counts = []
    for y,rr in waves.items():
        sample = [r for r in rr if r.employed and r.weeks>0 and (y<=CUTOFF or r.lost>=CUTOFF)]
        match = [r for r in sample if r.match]
        pairs = [r for r in match if r.paired]
        counts.append((y,len(rr),len(sample),len(match),len(pairs),
                       sum(r.weight for r in match)/sum(r.weight for r in sample),
                       sum(r.weight for r in pairs)/sum(r.weight for r in match)))
    write("coverage","year known_year eligible matched pairs occ_coverage pay_coverage",counts)


if __name__=="__main__":
    base,waves=load()
    audit(waves)
    export(train(base,waves))
