"""Audit additional-model answers, transitions and frozen matched controls."""
from dataclasses import asdict
import gzip
import json
import math
from run_task_budget_models import OUT,BASE,PREFLIGHT,verify,read,write,digest,experiment
from task_budget_client import BudgetJournal,MODELS
from task_model_protocol import parse_policy
from task_capital import TaskPolicy


def main():
    design=read(OUT/'design.json');verify(design)
    assert read(OUT/'status.json')['status']=='complete'
    assert read(BASE/'audit.json')['status']=='pass'
    largest=0.;steps=0;calls=0;invalid={m:0 for m in MODELS};usage={};replays=[]
    for case in design['cases']:
        control=read(BASE/'controls'/case['id']/'T00_open.json')
        for model in MODELS:
            folder=OUT/'runs'/model/case['id'];result=read(folder/'result.json')
            assert digest(folder/'result.json')==read(folder/'verification.json')['result_sha256']
            assert result==experiment(case,model,BudgetJournal(folder,model,replay=True))
            assert result['population_hash']==control['population_hash'] and result['opening']==control['opening']
            active=TaskPolicy()
            for decision in result['decisions']:
                q=decision['decision'];answer=read(folder/f'q{q:02d}'/'answer.json')
                with gzip.open(folder/f'q{q:02d}'/'request.json.gz','rt') as f:request=json.load(f)
                assert answer['served']==MODELS[model]['model'] and answer['output']==decision['public_answer']
                assert request['config']==MODELS[model] and len(request['messages'])==2*q
                try:active,_=parse_policy(answer['output']);valid=True
                except (ValueError,TypeError,OverflowError):valid=False
                assert decision['valid']==valid and decision['active_policy']==asdict(active)
                invalid[model]+=not valid;calls+=1
                u=usage.setdefault(model,dict(input=0,output=0,cached=0,total=0,elapsed_seconds=0.))
                for k,v in answer['tokens'].items():u[k]+=v
                u['elapsed_seconds']+=answer['elapsed_seconds']
            previous_cap=previous_book=previous_total_book=0.;rows=result['rows']
            for t,r in enumerate(rows):
                def equal(a,b):
                    nonlocal largest
                    error=abs(a-b)/max(1.,abs(a),abs(b));largest=max(largest,error)
                    assert error<1e-8,(model,case['id'],t,a,b)
                steps+=1;p=r['policy'];equal(r['period'],t+1)
                assert all(math.isfinite(v) for v in r.values() if isinstance(v,(int,float)))
                equal(r['output'],r['wage_income']+r['ai_rent']+r['ordinary_rent'])
                equal(r['output'],r['consumption_per_household']*r['population']+r['investment'])
                equal(r['ai_income_tax'],p['ai_income_tax']*max(r['ai_rent']-r['ai_depreciation'],0.))
                equal(r['dividend']+r['investment']+r['ai_income_tax'],r['ai_rent']+r['ordinary_rent'])
                equal(r['ai_book']+r['pending_book'],previous_total_book+r['investment']-r['ai_depreciation'])
                equal(r['ai_depreciation'],.15*(previous_book+r['commissioned_book']))
                equal(r['ai_capacity'],.85*(previous_cap+r['commissioned_capacity']))
                equal(r['ai_book'],.85*(previous_book+r['commissioned_book']))
                equal(r['commissioned_book'],rows[t-2]['investment'] if t>=2 else 0.)
                equal(r['commissioned_capacity'],rows[t-2]['investment']/rows[t-2]['equipment_cost'] if t>=2 else 0.)
                equal(r['pending_book'],sum(x['investment'] for x in rows[max(0,t-1):t+1]))
                equal(r['pending_capacity'],sum(x['investment']/x['equipment_cost'] for x in rows[max(0,t-1):t+1]))
                funding=.5*(r['ai_rent']+r['ordinary_rent']-r['ai_income_tax'])
                if p['investment_limit_to_output'] is not None:funding=min(funding,.1*r['output'])
                equal(r['funding_limit'],funding);assert 0<=r['investment']<=funding+1e-7
                assert r['policy']==result['decisions'][t//10]['active_policy']
                previous_cap=r['ai_capacity'];previous_book=r['ai_book'];previous_total_book=previous_book+r['pending_book']
            replays.append(dict(model=model,case=case['id'],exact_replay=True))
    assert steps==1440 and calls==144
    preflight_usage={m:read(PREFLIGHT/m/'q01/answer.json')['tokens'] for m in MODELS}
    verify(design)
    summary=dict(status='pass',model_trajectories=24,audited_periods=steps,logical_model_decisions=calls,
        invalid_decisions=invalid,usage=usage,served_models={m:c['model'] for m,c in MODELS.items()},
        preflight_calls=3,preflight_usage=preflight_usage,exact_replays=replays,
        saved_answers=len(list((OUT/'runs').glob('*/*/q*/answer.json'))),
        transport_errors=len(list((OUT/'runs').glob('*/*/q*/transport_error.json'))),
        max_independent_relative_error=largest,matched_openings=True,
        economic_parameters_and_prompt_unchanged=True,reused_fixed_reference_files_verified=50)
    write(OUT/'audit.json',summary);print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
