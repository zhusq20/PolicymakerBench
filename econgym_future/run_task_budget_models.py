"""Additional requested models on the exact previous cases and policy interface."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
import subprocess
import sys
import threading
from task_capital import HERE,ROOT
from task_model_protocol import experiment,parse_policy
from run_task_models import OUT as BASE,verify as verify_base
from governor_us_10k.comparison.run import read,write,now,digest
from task_budget_client import MODELS,BudgetJournal

OUT=HERE/'task_budget_results'
PREFLIGHT=HERE/'task_budget_preflight'


def preflight():
    messages=[dict(role='system',content='Return only the exact JSON requested. Do not provide private deliberation.'),
        dict(role='user',content='Return exactly {"ai_income_tax":0,"investment_limit_to_output":null}')]
    results=[]
    for model in MODELS:
        answer=BudgetJournal(PREFLIGHT/model,model)(messages)
        policy,_=parse_policy(answer)
        assert policy.ai_income_tax==0 and policy.investment_limit_to_output is None
        results.append(dict(model=model,served=MODELS[model]['model'],transport_and_format='pass'))
    write(PREFLIGHT/'summary.json',dict(calls=3,scored=False,results=results,at=now()))


def verify(design):
    assert digest(BASE/'design.json')==design['base_design_sha256']
    verify_base(read(BASE/'design.json'))
    for rel,h in design['source_sha256'].items():
        if digest(ROOT/rel)!=h:raise RuntimeError('Frozen additional-model source changed: '+rel)
    for rel,h in design['fixed_results_sha256'].items():
        if digest(BASE/rel)!=h:raise RuntimeError('Matched fixed reference changed: '+rel)


def prepare():
    if OUT.exists():raise RuntimeError('Refusing to replace existing additional-model experiment')
    base=read(BASE/'design.json');verify_base(base)
    assert read(PREFLIGHT/'summary.json')['calls']==3
    files=[HERE/f for f in ['task_budget_client.py','run_task_budget_models.py','test_task_budget_client.py','TASK_BUDGET_PILOT_zh.md']]
    refs=list((BASE/'controls').glob('*/*.json'))+list((BASE/'references').glob('*.json'))
    design=dict(created=now(),models=MODELS,cases=base['cases'],parameters=base['parameters'],
        periods=60,decision_periods=base['decision_periods'],report_horizons=[40,60],
        logical_model_decisions=144,model_trajectories=24,reused_fixed_trajectories=48,reused_no_ai_references=2,
        preflight_calls=3,controls=base['controls'],base_design_sha256=digest(BASE/'design.json'),
        shared_conditions=base['shared_conditions'],
        source_sha256={str(f.relative_to(ROOT)):digest(f) for f in files},
        fixed_results_sha256={str(f.relative_to(BASE)):digest(f) for f in refs},
        preflight_summary_sha256=digest(PREFLIGHT/'summary.json'),
        unchanged='Same frozen task economy, prompt, current-state interface, six actions, cases, seed501, horizon and output budget',
        descriptive_ordering='Equal mean across eight futures for each separate full-60-period metric; also report endpoint and low-equipment-cost subset. No total score.',
        pricing='Requested economical model candidates; proxy price schedule unavailable, no dollar-cost or cost-effectiveness claim',
        limitations='One population seed and one answer trajectory per model-case; additions run in a later batch, not a reliable capability ranking')
    write(OUT/'design.json',design);verify(design)
    write(OUT/'status.json',dict(status='prepared',expected=24,completed=0,at=now()))
    print('Prepared 24 additional model trajectories / 144 decisions, reusing matched fixed controls.',flush=True)


def run_one(model,case_id):
    design=read(OUT/'design.json');verify(design)
    case=next(c for c in design['cases'] if c['id']==case_id)
    folder=OUT/'runs'/model/case_id
    if (folder/'verification.json').exists():return
    result=experiment(case,model,BudgetJournal(folder,model))
    write(folder/'result.json',result)
    assert result==experiment(case,model,BudgetJournal(folder,model,replay=True))
    control=read(BASE/'controls'/case_id/'T00_open.json')
    assert result['opening']==control['opening'] and result['population_hash']==control['population_hash']
    verify(design)
    write(folder/'verification.json',dict(exact_public_answer_replay=True,matched_opening=True,
        decisions=6,periods=60,invalid_decisions=result['invalid_decisions'],result_sha256=digest(folder/'result.json'),finished=now()))


def run_all():
    design=read(OUT/'design.json');verify(design)
    limits={p:threading.Semaphore(2) for p in ['codex','claude']}
    def worker(model,case):
        folder=OUT/'runs'/model/case['id'];folder.mkdir(parents=True,exist_ok=True)
        with limits[MODELS[model]['provider']],(folder/'worker.log').open('a') as log:
            proc=subprocess.run([sys.executable,'-B','-u',str(__file__),'--model',model,'--case',case['id']],cwd=ROOT,stdout=log,stderr=log)
        if proc.returncode:raise RuntimeError(f'Worker exited {proc.returncode}; inspect local worker log')
        return dict(model=model,case=case['id'])
    completed=[];errors=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks={pool.submit(worker,m,c):(m,c['id']) for c in design['cases'] for m in MODELS}
        for task in as_completed(tasks):
            model,case=tasks[task]
            try:completed.append(task.result())
            except Exception as exc:errors.append(dict(model=model,case=case,error=str(exc)))
            status=dict(status='running',completed=len(completed),expected=24,errors=errors,at=now())
            write(OUT/'status.json',status);print(status,flush=True)
    verify(design)
    write(OUT/'status.json',dict(status='complete' if not errors else 'incomplete',completed=len(completed),expected=24,errors=errors,at=now()))
    if errors:raise RuntimeError('Unresolved model transport failure')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preflight',action='store_true');parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--model',choices=list(MODELS));parser.add_argument('--case');args=parser.parse_args()
    if args.preflight:preflight()
    elif args.prepare:prepare()
    elif args.model:run_one(args.model,args.case)
    else:run_all()
