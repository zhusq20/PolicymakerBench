"""Replay every policy and reconcile ledgers independently, without model calls."""
from dataclasses import asdict
import gzip
import json
import math
from run_compact_pilot import OUT,verify,read,write,digest,experiment,load_snapshot,MODELS
from task_compact import compact_messages,compact_packet,rule_responder,ADAPTIVE_CONTROLLERS
from compact_client import CompactJournal
from task_model_protocol import parse_policy


def main():
    design=read(OUT/'design.json');verify(design)
    assert read(OUT/'status.json')['status']=='complete'
    largest=0.;steps=0;calls=0;invalid=0;usage={};population_hashes=set();state_groups={}
    def reconcile(result):
        nonlocal largest,steps
        population_hashes.add(result['population_hash']);rows=result['rows']
        previous_cap=previous_book=previous_total_book=0.
        for t,r in enumerate(rows):
            def equal(a,b):
                nonlocal largest
                error=abs(a-b)/max(1.,abs(a),abs(b));largest=max(largest,error)
                assert error<1e-8,(result['case_id'],result['controller'],t,a,b)
            steps+=1;p=r['policy']
            assert all(math.isfinite(v) for v in r.values() if isinstance(v,(int,float)))
            equal(r['period'],t+1)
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
    for case in design['cases']:
        for controller in list(design['controls'])+ADAPTIVE_CONTROLLERS:
            result=read(OUT/'controls'/case['id']/(controller+'.json'))
            replay=experiment(case,controller,rule_responder(controller) if controller in ADAPTIVE_CONTROLLERS else None)
            assert result==replay;reconcile(result)
    for owner in ['concentrated','broad']:reconcile(read(OUT/'references'/(owner+'.json')))
    for job in design['jobs']:
        folder=OUT/'runs'/job['id'];result=read(folder/'result.json');model=job['model']
        assert digest(folder/'result.json')==read(folder/'verification.json')['result_sha256']
        if job['kind']=='state':
            original=load_snapshot(model,job['case'],job['q'])
            messages=compact_messages(original) if job['variant']=='compact' else original
            answer=CompactJournal(folder,model,replay=True)(messages)
            assert answer==result['public_answer']
            previous=compact_packet(original)['previous_policy']
            try:policy,_=parse_policy(answer);valid=True;active=list(asdict(policy).values())
            except (ValueError,TypeError,OverflowError):valid=False;active=previous
            assert result['valid']==valid and result['executed_policy']==active
            state_groups.setdefault((model,job['case'],job['q']),set()).add(result['public_state_digest'])
            count=1
        else:
            case=next(c for c in design['model_cases'] if c['id']==job['case'])
            journal=CompactJournal(folder,model,replay=True)
            replay=experiment(case,model,lambda messages:journal(compact_messages(messages) if job['variant']=='compact' else messages))
            assert replay==result;reconcile(result)
            control=read(OUT/'controls'/case['id']/'T00_open.json')
            assert result['opening']==control['opening'] and result['population_hash']==control['population_hash'];count=6
        for q in range(1,count+1):
            answer=read(folder/f'q{q:02d}'/'answer.json')
            with gzip.open(folder/f'q{q:02d}'/'request.json.gz','rt') as f:request=json.load(f)
            assert answer['served']==MODELS[model]['model'] and request['config']==MODELS[model]
            if job['variant']=='compact':assert len(request['messages'])==2
            try:parse_policy(answer['output']);valid=True
            except (ValueError,TypeError,OverflowError):valid=False
            invalid+=not valid;calls+=1
            key=model+'_'+job['kind']+'_'+job['variant']
            u=usage.setdefault(key,dict(calls=0,input=0,output=0,cached=0,total=0))
            u['calls']+=1
            for k,v in answer['tokens'].items():u[k]+=v
    assert len(population_hashes)==1 and steps==4680 and calls==117
    assert len(state_groups)==15 and all(len(v)==1 for v in state_groups.values())
    verify(design)
    summary=dict(status='pass',calls=calls,invalid_decisions=invalid,usage=usage,
        exact_state_request_replays=45,exact_closed_loop_replays=12,exact_control_replays=64,
        audited_periods=steps,max_independent_relative_error=largest,paired_openings=True,
        identical_snapshot_states=True,frozen_economy_unchanged=True,frozen_pilot_unchanged=True,
        transport_errors=len(list((OUT/'runs').glob('*/q*/transport_error.json'))),formal_experiment_started=False)
    write(OUT/'audit.json',summary);print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
