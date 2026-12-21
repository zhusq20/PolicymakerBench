"""Attribute the observed policy-sequence difference by replaying both cross-combinations.
No response model is queried at a counterfactual state.
"""
from itertools import product
from statistics import mean
from study import CASES, GOALS, HERE, MODELS, POLICIES, policy_name, protocol, read
from analyze import save, zero
from horizon import simulate


def crossed(taxes,caps):
    return [policy_name(dict(ai_income_tax=POLICIES[t].ai_income_tax,
              investment_limit_to_output=POLICIES[c].investment_limit_to_output))
            for t,c in zip(taxes,caps,strict=True)]


def run():
    dynamic={(r['model'],r['case'],r['goal']):r for r in read(HERE/'outcomes.json') if r['arm']=='dynamic'}
    rows=[]
    for m,k in product(MODELS,CASES):
        a,b=[dynamic[m,k,g] for g in GOALS]
        x,y=a['actions'],b['actions']
        case=CASES[k]
        # Only periods 1-60 enter this contrast.
        def lower(actions):
            return simulate(case,'lower',actions,'T00_open')[0]
        aa,bb=a['outcomes']['lower'],b['outcomes']['lower']
        ab,ba=lower(crossed(x,y)),lower(crossed(y,x))
        tax=((ba-aa)+(bb-ab))/2
        cap=((ab-aa)+(bb-ba))/2
        assert abs(tax+cap-(bb-aa))<1e-8
        rows.append(dict(model=m,case=k,owner=case['future']['ownership'],
                         invalid=a['invalid']+b['invalid'],all_tax_all_cap=aa,all_tax_lower_cap=ab,
                         lower_tax_all_cap=ba,lower_tax_lower_cap=bb,delta_lower=zero(bb-aa),
                         tax_pp=zero(tax),cap_pp=zero(cap),
                         caps_all=sum(p.endswith('limit10') for p in x),caps_lower=sum(p.endswith('limit10') for p in y)))
    save('mechanism.csv',rows)
    for m,owner in product(MODELS,['concentrated','broad']):
        part=[r for r in rows if (r['model'],r['owner'])==(m,owner)]
        print(m,owner,[round(mean(r[k] for r in part),3) for k in ['delta_lower','tax_pp','cap_pp']],
              [sum(r[k] for r in part) for k in ['caps_all','caps_lower']])

if __name__=='__main__':run()
