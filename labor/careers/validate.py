"""Temporal transport tests, with no observed destination in the joint forecast."""
from survey import OCC, CUTOFF, NAMES, load, write
from fit import train, band, bucket, quantile, export, audit


def avg(rows, value):
    return sum(r.weight*value(r) for r in rows)/sum(r.weight for r in rows)


def predict(r, model, method):
    profile,transition,prior,wage,flat,pay,original,move,recent_flat,recent_pay = model
    if method=="original":
        wage = original
    b = band(r.old) if r.old>0 and method not in ("original","no_pay_move") else 0
    p = prior if method=="pooled" else transition[r.origin,r.gap,b]
    if method=="constant_move":
        p = [1-move if d==r.origin else move*prior[d-1]/(1-prior[r.origin-1]) for d in OCC]
    if method=="stay":
        p = [float(d==r.origin) for d in OCC]
    q = [0.]*6
    if r.old>0:
        for d,t in enumerate(p,1):
            dist = wage[band(r.old),int(d!=r.origin),r.gap,band(profile[d][1])]
            if method=="pooled":
                dist = flat
            elif method=="pay_only":
                dist = pay[band(r.old)]
            elif method=="constant_move":
                dist = recent_flat
            elif method=="recent_pay":
                dist = recent_pay[band(r.old)]
            elif method=="stay":
                dist = ([0,0,0,1,0,0],None)
            for j,x in enumerate(dist[0]):
                q[j] += x*t
    return p,q


def metrics(rows, model, method):
    forecasts = {r:predict(r,model,method) for r in rows}
    def moved(r):
        return 1-forecasts[r][0][r.origin-1]
    def loss(r):
        return sum(forecasts[r][1][:2])
    def multi(r):
        return sum((x-int(i==r.dest))**2 for i,x in enumerate(forecasts[r][0],1))
    def wage_score(r):
        return sum((x-int(i==bucket(r.ratio)))**2 for i,x in enumerate(forecasts[r][1]))
    pairs = [r for r in rows if r.paired]
    assert pairs
    return [len(rows), len(pairs),avg(rows,lambda r:r.moved),avg(rows,moved),
            avg(rows,lambda r:(r.moved-moved(r))**2), avg(rows,multi),
            avg(pairs,lambda r:r.ratio<=.8),avg(pairs,loss),
            avg(pairs,lambda r:((r.ratio<=.8)-loss(r))**2),avg(pairs,wage_score)]


def by_group(rows):
    yield "all",rows
    yield "one_job",[r for r in rows if r.jobs==1]
    yield "full_time",[r for r in rows if r.old_ft and r.new_ft]
    yield "no_topcode",[r for r in rows if not r.topcoded]
    for g in range(1,4):
        yield f"gap{g}",[r for r in rows if r.gap==g]
    for b in range(1,5):
        yield f"pay{b}",[r for r in rows if r.old>0 and band(r.old)==b]


def conditional(rows,model):
    # Diagnostic conditional on observed destination. Never treated as a forecast
    # made before finding out where the worker ended up.
    for group,subset in by_group(rows):
        for moved in [False, True]:
            pairs = [r for r in subset if r.paired and r.moved==moved]
            if not pairs:
                continue
            def risk(r):
                dist = model[3][band(r.old),int(moved),r.gap,band(model[0][r.dest][1])]
                return sum(dist[0][:2])
            hour = [r for r in pairs if r.hourly_ratio is not None]
            yield [group,int(moved),len(pairs),avg(pairs,lambda r:r.ratio<=.8),
                   avg(pairs,risk),avg(pairs,lambda r:r.nominal<=.8),
                   quantile([(r.ratio,r.weight) for r in pairs],.5)-1,
                   len(hour),avg(hour,lambda r:r.hourly_ratio<=.8) if hour else "",
                   avg(hour,lambda r:r.ratio<=.8) if hour else ""]


def main():
    base,waves = load()
    model = train(base,waves)
    export(model)
    audit(waves)
    tests = {y:[r for r in rr if r.lost>=CUTOFF and r.match and r.weeks>0]
             for y,rr in waves.items() if y>CUTOFF}
    tests["all"] = [r for rows in tests.values() for r in rows]
    historical = []
    for y,rr in waves.items():
        rows = [r for r in rr if r.match and r.weeks>0]
        pairs = [r for r in rows if r.paired]
        historical.append((y,len(rows),len(pairs),avg(rows,lambda r:r.moved),
                           avg(pairs,lambda r:r.ratio<=.8),avg(pairs,lambda r:r.nominal<=.8)))
    write("history","wave n pairs move real_loss nominal_loss",historical)
    summaries,conditional_rows,matrices = [],[],[]
    for y,rows in tests.items():
        for group,subset in by_group(rows):
            for method in ("model","original","no_pay_move","pay_only","recent_pay","constant_move","pooled","stay"):
                summaries.append([y,group,method,*metrics(subset,model,method)])
        conditional_rows.extend([y,*q] for q in conditional(rows,model))
        for o in OCC:
            src = [r for r in rows if r.origin==o]
            if src:
                for d in OCC:
                    matrices.append([y,NAMES[o-1],NAMES[d-1],len(src),sum(r.dest==d for r in src),
                                     avg(src,lambda r:r.dest==d),avg(src,lambda r:model[1][o,r.gap,band(r.old) if r.old>0 else 0][d-1])])
    write("scores","year subset method n pairs move_obs move_pred move_brier dest_brier loss_obs loss_pred loss_brier pay_brier",summaries)
    write("conditional","year subset moved pairs loss_obs loss_cond nominal_loss median_real_change hourly_n hourly_loss weekly_same_sample",conditional_rows)
    write("matrix","year origin destination n_origin n_pair observed predicted",matrices)


if __name__=="__main__":
    main()
