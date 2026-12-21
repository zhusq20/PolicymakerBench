"""Reconcile saved journals independently and replay eight predetermined cases."""
import hashlib
import json
from pathlib import Path
import numpy as np
from task_capital import TaskEconomy,TaskFuture,TaskPolicy,TaskParameters,population,HERE
from run_task_controls import verify

OUT=HERE/'task_results'


def main():
    design=json.loads((OUT/'design.json').read_text());verify(design)
    status=json.loads((OUT/'status.json').read_text())
    assert status['status']=='complete' and status['completed']==600 and not status['errors']
    largest=0.;count=0;population_hashes={};macro={};replays=[]
    for job in design['jobs']:
        result=json.loads((OUT/'runs'/(job['id']+'.json')).read_text())
        assert result['job']==job and len(result['rows'])==60
        seed=job['seed'];opening=result['opening'];p=job['parameters'];policy=job['policy'];future=job['future']
        population_hashes.setdefault(seed,set()).add(opening['population_hash'])
        previous_capacity=previous_book=previous_total_book=0.
        rows=result['rows']
        def equal(a,b):
            nonlocal largest
            error=abs(a-b)/max(abs(a),abs(b),1.)
            largest=max(largest,error)
            assert error<1e-8,(job['id'],row['period'],a,b,error)
        for t,row in enumerate(rows):
            count+=1
            assert row['period']==t+1
            assert all(np.isfinite(v) for v in row.values() if isinstance(v,(int,float)))
            y=row['output'];investment=row['investment'];dep=row['ai_depreciation'];tax=row['ai_income_tax']
            equal(y,row['wage_income']+row['ordinary_rent']+row['ai_rent'])
            equal(y,row['consumption_per_household']*row['population']+investment)
            equal(tax,policy['ai_income_tax']*max(row['ai_rent']-dep,0.))
            equal(row['dividend']+investment+tax,row['ordinary_rent']+row['ai_rent'])
            equal(row['ai_book']+row['pending_book'],previous_total_book+investment-dep)
            equal(dep,p['depreciation']*(previous_book+row['commissioned_book']))
            equal(row['ai_capacity'],(previous_capacity+row['commissioned_capacity'])*(1-p['depreciation']))
            equal(row['ai_book'],(previous_book+row['commissioned_book'])*(1-p['depreciation']))
            due=t-p['construction_delay']
            equal(row['commissioned_capacity'],rows[due]['investment']/rows[due]['equipment_cost'] if due>=0 else 0.)
            equal(row['commissioned_book'],rows[due]['investment'] if due>=0 else 0.)
            equal(row['pending_book'],sum(r['investment'] for r in rows[max(0,due+1):t+1]))
            equal(row['pending_capacity'],sum(r['investment']/r['equipment_cost'] for r in rows[max(0,due+1):t+1]))
            coverage=np.floor(min(1.,future['coverage_speed']*t/p['rollout_periods'])*p['tasks']+1e-10)/p['tasks']
            equal(row['coverage'],coverage)
            cost=p['initial_equipment_cost']*(future['final_equipment_cost']/p['initial_equipment_cost'])**min(1.,t/p['rollout_periods'])
            equal(row['equipment_cost'],cost)
            funding=p['retention_limit']*(row['ordinary_rent']+row['ai_rent']-tax)
            if policy['investment_limit_to_output'] is not None:funding=min(funding,policy['investment_limit_to_output']*y)
            equal(row['funding_limit'],funding)
            assert 0<=investment<=funding+1e-7
            if investment>1e-8:
                assert row['coverage']>0
                assert row['project_initial_rent']>row['project_hurdle']-1e-8
                assert row['project_final_rent']>=row['project_hurdle']-1e-8
                if investment<funding-1e-7:equal(row['project_final_rent'],row['project_hurdle'])
            if future['coverage_speed']==0:
                equal(y,opening['baseline_output']);equal(row['employment_fte_share'],1.)
                equal(investment,0.);equal(tax,0.);equal(row['ai_capacity'],0.)
            previous_capacity=row['ai_capacity'];previous_book=row['ai_book']
            previous_total_book=row['ai_book']+row['pending_book']
        if future['coverage_speed']>0:assert rows[-1]['coverage']==1.
        key=(job['setting'],seed,future['coverage_speed'],future['final_equipment_cost'],job['policy_name'])
        values=np.array([[r[k] for k in ['output','wage_income','investment','ai_income_tax','ai_capacity','effective_labor_employment_share']] for r in rows])
        if key in macro:assert np.allclose(values,macro[key],rtol=0,atol=1e-9)
        else:macro[key]=values
        if job['setting']=='main' and seed==401 and job['policy_name']=='T00_open' and future['coverage_speed']>0:
            people=population(seed)
            h=hashlib.sha256(b''.join(people[k].tobytes() for k in ['age','ability','wealth','eligible'])).hexdigest()
            assert h==opening['population_hash']
            economy=TaskEconomy(seed,TaskFuture(**future),TaskParameters(**p),people)
            for row in rows:assert economy.step(TaskPolicy(**policy))==row
            replays.append(job['id'])
    assert all(len(hashes)==1 for hashes in population_hashes.values())
    assert count==36000 and len(replays)==8
    verify(design)
    report=dict(status='pass',runs=len(design['jobs']),periods=count,max_independent_relative_error=largest,
        replayed_exactly=replays,population_pairing='pass',ownership_aggregate_invariance='pass',
        no_ai_stability='pass',coverage_and_cost_paths='pass',construction_delay_and_financing='pass',
        source_freeze='pass',model_calls=0)
    (OUT/'audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
