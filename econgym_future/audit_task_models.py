"""Independent journal reconciliation plus exact saved-answer replay."""
import gzip
import json
import math
from run_task_models import OUT,verify,experiment,Journal,read,write,digest,MODELS
from task_model_protocol import parse_policy
from task_capital import TaskPolicy
from dataclasses import asdict


def main():
    design=read(OUT/'design.json');verify(design)
    assert read(OUT/'status.json')['status']=='complete'
    largest=0.;steps=0;invalid=0;calls=0;results=[];served={};usage={};population_hashes=set()
    def audit(result):
        nonlocal largest,steps
        previous_cap=previous_book=previous_total_book=0.
        rows=result['rows'];population_hashes.add(result['population_hash'])
        for t,row in enumerate(rows):
            def equal(a,b):
                nonlocal largest
                err=abs(a-b)/max(1.,abs(a),abs(b));largest=max(largest,err)
                assert err<1e-8,(result['case_id'],result['controller'],t,a,b)
            steps+=1
            assert all(math.isfinite(v) for v in row.values() if isinstance(v,(int,float)))
            p=row['policy'];equal(row['period'],t+1)
            equal(row['output'],row['wage_income']+row['ai_rent']+row['ordinary_rent'])
            equal(row['output'],row['consumption_per_household']*row['population']+row['investment'])
            equal(row['ai_income_tax'],p['ai_income_tax']*max(0.,row['ai_rent']-row['ai_depreciation']))
            equal(row['dividend']+row['investment']+row['ai_income_tax'],row['ai_rent']+row['ordinary_rent'])
            equal(row['ai_book']+row['pending_book'],previous_total_book+row['investment']-row['ai_depreciation'])
            equal(row['ai_depreciation'],.15*(previous_book+row['commissioned_book']))
            equal(row['ai_capacity'],.85*(previous_cap+row['commissioned_capacity']))
            equal(row['ai_book'],.85*(previous_book+row['commissioned_book']))
            equal(row['commissioned_book'],rows[t-2]['investment'] if t>=2 else 0.)
            equal(row['commissioned_capacity'],rows[t-2]['investment']/rows[t-2]['equipment_cost'] if t>=2 else 0.)
            equal(row['pending_book'],sum(x['investment'] for x in rows[max(0,t-1):t+1]))
            equal(row['pending_capacity'],sum(x['investment']/x['equipment_cost'] for x in rows[max(0,t-1):t+1]))
            funding=.5*(row['ai_rent']+row['ordinary_rent']-row['ai_income_tax'])
            if p['investment_limit_to_output'] is not None:funding=min(funding,.1*row['output'])
            equal(row['funding_limit'],funding)
            assert 0<=row['investment']<=funding+1e-7
            if row['investment']>1e-8:
                assert row['coverage']>0 and row['project_initial_rent']>=row['project_hurdle']-1e-8
                assert row['project_final_rent']>=row['project_hurdle']-1e-8
            assert row['policy']==result['decisions'][t//10]['active_policy']
            previous_cap=row['ai_capacity'];previous_book=row['ai_book'];previous_total_book=previous_book+row['pending_book']
    for case in design['cases']:
        base=read(OUT/'controls'/case['id']/'T00_open.json')
        for name in design['controls']:
            result=read(OUT/'controls'/case['id']/(name+'.json'))
            assert result==experiment(case,name);audit(result)
        for model in design['models']:
            folder=OUT/'runs'/model/case['id'];result=read(folder/'result.json')
            assert read(folder/'verification.json')['result_sha256']==digest(folder/'result.json')
            assert result==experiment(case,model,Journal(folder,model,replay=True))
            assert result['opening']==base['opening'] and result['population_hash']==base['population_hash']
            active=TaskPolicy()
            for decision in result['decisions']:
                q=decision['decision'];answer=read(folder/f'q{q:02d}'/'answer.json')
                with gzip.open(folder/f'q{q:02d}'/'request.json.gz','rt') as f:request=json.load(f)
                assert answer['served']==MODELS[model]['model'] and answer['output']==decision['public_answer']
                assert len(request['messages'])==2*q
                try:active,_=parse_policy(answer['output']);valid=True
                except (ValueError,TypeError,OverflowError):valid=False
                assert decision['valid']==valid and decision['active_policy']==asdict(active)
                invalid+=not valid;calls+=1
                served[model]=answer['served']
                total=usage.setdefault(model,dict(input=0,output=0,cached=0,total=0,elapsed_seconds=0.))
                for k,v in answer['tokens'].items():total[k]+=v
                total['elapsed_seconds']+=answer['elapsed_seconds']
            audit(result);results.append(dict(model=model,case=case['id'],exact_replay=True))
    for owner in ['concentrated','broad']:
        result=read(OUT/'references'/(owner+'.json'));audit(result)
        for r in result['rows']:
            assert abs(r['output_relative_to_initial']-1)<1e-8 and abs(r['employment_fte_share']-1)<1e-8
            assert r['investment']==0
    assert len(population_hashes)==1 and calls==144 and steps==4440
    verify(design)
    report=dict(status='pass',trajectories=74,model_trajectories=24,fixed_trajectories=48,no_ai_references=2,
        audited_periods=steps,logical_model_decisions=calls,invalid_decisions=invalid,
        saved_answer_files=len(list((OUT/'runs').glob('*/*/q*/answer.json'))),
        transport_error_files=len(list((OUT/'runs').glob('*/*/q*/transport_error.json'))),
        max_independent_relative_error=largest,served_models=served,usage=usage,
        exact_model_replays=results,exact_fixed_replays=48,paired_population=True,
        policy_executed_for_ten_periods=True,frozen_economy_unchanged=True,frozen_pilot_unchanged=True)
    write(OUT/'audit.json',report);print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
