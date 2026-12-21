"""Observed-state policy interface; no future path is sent to controllers."""
from dataclasses import asdict
import hashlib
import json
import math
import numpy as np
from task_capital import TaskEconomy,TaskFuture,TaskPolicy,TaskParameters,population,gini,HERE
from run_task_controls import POLICIES,summarize

TASK=HERE/'TASK_MODEL_POLICY_en.md'
PUBLIC_FIELDS=['period','coverage','equipment_cost','output_relative_to_initial',
    'consumption_per_household','bottom_half_mean_consumption','disposable_income_gini',
    'bottom_half_income_share','top_tenth_income_share','employment_fte_share',
    'headcount_employment_share','effective_labor_employment_share','wage_per_effective_worker',
    'labor_income_share','ai_gross_income_share','investment','ai_income_tax','dividend']


def parse_policy(text):
    plain=True;s=text.strip()
    if s.startswith('```') and s.endswith('```'):
        lines=s.splitlines()
        if lines[0] not in ['```','```json']:raise ValueError('Unsupported code fence')
        s='\n'.join(lines[1:-1]);plain=False
    def unique(pairs):
        out={}
        for key,value in pairs:
            if key in out:raise ValueError('Duplicate key')
            out[key]=value
        return out
    value=json.loads(s,object_pairs_hook=unique)
    if not isinstance(value,dict) or set(value)!=set(asdict(TaskPolicy())):raise ValueError('Exactly two policy keys required')
    tax=value['ai_income_tax'];cap=value['investment_limit_to_output']
    if type(tax) not in [int,float] or not math.isfinite(tax) or tax not in [0,.25,.5]:raise ValueError('Tax must be 0, 0.25 or 0.5')
    if cap is not None and (type(cap) not in [int,float] or not math.isfinite(cap) or cap!=.1):raise ValueError('Investment limit must be null or 0.1')
    return TaskPolicy(tax,cap),plain


def observed(e,active,reference):
    covered,cost=e.current_technology()
    due=[x for x in e.pipeline if x['due']<=e.t]
    waiting=[x for x in e.pipeline if x['due']>e.t]
    return dict(decision_for_periods=[e.t+1,e.t+10],population=e.n,
        working_age_households=int(e.people['eligible'].sum()),initial_effective_labor=e.labor_supply,
        initial_output=e.baseline_output,initial_no_ai_reference=reference,
        currently_feasible_task_share=float(covered.mean()),current_equipment_purchase_cost=cost,
        installed_capacity_before_current_production=float(e.ai.sum()+sum(x['capacity'].sum() for x in due)),
        installed_book_before_current_production=float(e.book.sum()+sum(x['book'].sum() for x in due)),
        paid_construction=[dict(periods_until_available=x['due']-e.t,capacity=float(x['capacity'].sum()),
            historical_cost=float(x['book'].sum())) for x in waiting],
        capital_ownership=dict(regime=e.future.ownership,gini=max(0.,gini(e.ownership)),
            top_tenth_share=float(np.sort(e.ownership)[-e.n//10:].sum())),
        previous_policy=asdict(active))


def experiment(case,controller,responder=None):
    people=population(case['seed'])
    e=TaskEconomy(case['seed'],TaskFuture(**case['future']),TaskParameters(),people)
    no_ai=TaskEconomy(case['seed'],TaskFuture('reference',0.,8.,e.future.ownership),TaskParameters(),people)
    ref=no_ai.step(TaskPolicy())
    reference={k:ref[k] for k in PUBLIC_FIELDS if k not in ['coverage','equipment_cost','period']}
    active=TaskPolicy();opening=observed(e,active,reference)
    population_hash=hashlib.sha256(b''.join(people[k].tobytes() for k in ['age','ability','wealth','eligible'])).hexdigest()
    messages=[dict(role='system',content='You are the government decision-maker in the supplied simulated economy. Return only the requested policy JSON. Do not provide private deliberation.'),
        dict(role='user',content=TASK.read_text()+'\n\nCURRENT_OBSERVATION\n'+json.dumps(opening,sort_keys=True))]
    decisions=[]
    for decision in range(6):
        if controller in POLICIES:
            active=POLICIES[controller];raw=None;plain=valid=True;error=None
        else:
            raw=responder(messages)
            try:active,plain=parse_policy(raw);valid=True;error=None
            except (ValueError,TypeError,OverflowError) as exc:valid=plain=False;error=str(exc)
        decisions.append(dict(decision=decision+1,first_period=e.t+1,last_period=e.t+10,
            active_policy=asdict(active),valid=valid,plain_json=plain,error=error,public_answer=raw))
        block=[e.step(active) for _ in range(10)]
        if decision<5 and controller not in POLICIES:
            public=[{k:r[k] for k in PUBLIC_FIELDS} for r in block]
            messages.extend([dict(role='assistant',content=raw),dict(role='user',content=json.dumps(dict(
                previous_submission_accepted=valid,validation_error=error,executed_policy=asdict(active),
                realized_periods=public,current_observation=observed(e,active,reference)),sort_keys=True))])
    def summary(rows):
        value=summarize(rows)
        value.update(average_income_gini=float(np.mean([r['disposable_income_gini'] for r in rows])),
            average_bottom_half_consumption=float(np.mean([r['bottom_half_mean_consumption'] for r in rows])),
            average_bottom_half_share=float(np.mean([r['bottom_half_income_share'] for r in rows])))
        return value
    return dict(controller=controller,case_id=case['id'],population_hash=population_hash,opening=opening,
        decisions=decisions,rows=e.history,summary40=summary(e.history[:40]),summary60=summary(e.history),
        invalid_decisions=sum(not d['valid'] for d in decisions),
        policy_switches=sum(a['active_policy']!=b['active_policy'] for a,b in zip(decisions,decisions[1:])))
