"""Exploratory check. Retain household, technology and history. Redraw future hiring only."""
import numpy as np
from concurrent.futures import ProcessPoolExecutor
from statistics import mean
from paths import verify,make_env,branch,FIELDS,GOALS,v
from scoring import load,save,OLD
def evaluate(arg):
    x,c,seq=arg
    base=make_env(c)
    ref=make_env(dict(c,future=dict(name='reference',coverage_speed=0.,final_equipment_cost=8.,
        ownership=c['future']['ownership']))).step(v.protocol.TaskPolicy())
    for a in seq[:x['round']-1]:base=branch(base,a)
    # From this point step uses e.seed only to generate employment order. Task order already sampled.
    def one(seed,action):
        env=base
        env.seed=seed
        income=np.zeros(2)
        for a in x['plans'][action]:
            env=branch(env,a)
            income+=[sum(z[name] for z in env.history) for name in FIELDS]
        return income
    contrasts=[]
    scale=100/(60*np.array([ref[k] for k in FIELDS]))
    for seed in [c['seed']]+[61000+x['block']*16+i for i in range(16)]:
        contrasts.append((one(seed,x['other'])-one(seed,x['original']))*scale)
    g=GOALS.index(x['goal'])
    assert abs(contrasts[0][g]-x['contrast'])<1e-7
    assert max(abs(z[0]-contrasts[0][0]) for z in contrasts)<1e-7
    values=[float(t[g]) for t in contrasts[1:]]
    return x['id'],dict(all=float(contrasts[0][0]),lower=float(contrasts[0][1]),
        minimum=min(values),maximum=max(values),average=mean(values),wins=sum(y>1e-6 for y in values))
if __name__=='__main__':
    p=verify()
    v.warm(p)
    seqs={(r['model'],r['case'],r['goal']):r['actions'] for r in load(OLD/'outcomes.json') if r['arm']=='dynamic'}
    inputs=[(x,p['cases'][x['case']],seqs[x['model'],x['case'],x['goal']]) for x in load('full/states.json') if x['probe']]
    with ProcessPoolExecutor(16) as pool:data=dict(pool.map(evaluate,inputs))
    assert len(data)==594
    save('lotteries.json',data)
    print('Verified original paired gaps and redrew 16 future hiring lotteries for each of',len(data),'comparisons.')
