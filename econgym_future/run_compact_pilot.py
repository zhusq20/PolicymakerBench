"""Freeze and run a small representation pilot, never the formal benchmark."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import asdict
import gzip
import json
import random
import subprocess
import sys
import threading
from task_capital import HERE,ROOT,TaskFuture
from task_model_protocol import experiment,parse_policy
from task_compact import compact_messages,compact_packet,rule_responder,ADAPTIVE_CONTROLLERS
from run_task_models import OUT as ORIGINAL,verify as verify_original
from run_task_budget_models import OUT as BUDGET,verify as verify_budget
from compact_client import MODELS,CompactJournal
from governor_us_10k.comparison.run import read,write,now,digest

OUT=HERE/'compact_pilot_results'
SNAPSHOTS=[('case01',3),('case07',3),('case07',6),('case08',3),('case08',6)]


def verify(design):
    assert digest(ORIGINAL/'design.json')==design['original_design_sha256']
    assert digest(BUDGET/'design.json')==design['budget_design_sha256']
    verify_original(read(ORIGINAL/'design.json'));verify_budget(read(BUDGET/'design.json'))
    for rel,h in design['source_sha256'].items():
        if digest(ROOT/rel)!=h:raise RuntimeError('Frozen compression pilot source changed: '+rel)
    for rel,h in design['snapshot_source_sha256'].items():
        if digest(ROOT/rel)!=h:raise RuntimeError('Saved state source changed: '+rel)


def load_snapshot(model,case,q):
    base=BUDGET if model=='haiku55' else ORIGINAL
    with gzip.open(base/'runs'/model/case/f'q{q:02d}'/'request.json.gz','rt') as f:return json.load(f)['messages']


def prepare():
    if OUT.exists():raise RuntimeError('Refusing to overwrite compression pilot')
    base=read(ORIGINAL/'design.json');verify_original(base);verify_budget(read(BUDGET/'design.json'))
    cases=[dict(c,seed=601) for c in base['cases']]
    model_cases=[c for c in cases if c['id'] in ['case07','case08']]
    sources=[HERE/f for f in ['task_compact.py','compact_client.py','run_compact_pilot.py','test_task_compact.py','COMPACT_PILOT_zh.md']]
    old_sources=[]
    for model in MODELS:
        for case,q in SNAPSHOTS:
            old=(BUDGET if model=='haiku55' else ORIGINAL)/'runs'/model/case/f'q{q:02d}'/'request.json.gz'
            old_sources.append(old)
    jobs=[]
    for model in MODELS:
        for case,q in SNAPSHOTS:
            for variant in ['full_a','full_b','compact']:
                jobs.append(dict(id=f'state_{model}_{case}_q{q:02d}_{variant}',kind='state',model=model,case=case,q=q,variant=variant))
        for case in model_cases:
            for variant in ['full','compact']:
                jobs.append(dict(id=f'closed_{model}_{case["id"]}_{variant}',kind='closed',model=model,case=case['id'],variant=variant))
    random.Random(9021).shuffle(jobs)
    design=dict(created=now(),models=MODELS,cases=cases,model_cases=model_cases,jobs=jobs,
        economic_parameters=base['parameters'],controls=base['controls'],adaptive_controls=ADAPTIVE_CONTROLLERS,
        snapshot_decisions=45,closed_loop_decisions=72,max_model_decisions=117,
        fixed_trajectories=48,adaptive_trajectories=16,no_ai_references=2,closed_loop_trajectories=12,
        periods=60,decision_periods=base['decision_periods'],
        original_design_sha256=digest(ORIGINAL/'design.json'),budget_design_sha256=digest(BUDGET/'design.json'),
        source_sha256={str(f.relative_to(ROOT)):digest(f) for f in sources},
        snapshot_source_sha256={str(f.relative_to(ROOT)):digest(f) for f in old_sources},
        representation='Unchanged objectives, economic rules and actions; replace observation-layout paragraph, six-significant-digit public state, block summary and latest row. No model-generated summaries.',
        adaptive_rule='Ownership tax: concentrated50%, broad0%. Guard: cap if prior-block mean employment<90% or bottom consumption<95% of initial; release if employment>=95% and bottom consumption>=initial; otherwise retain cap.',
        prespecified_review=dict(input_saving_target=.5,action_disagreement_excess_flag=.20,
            employment_difference_flag_pp=10,consumption_difference_flag_percent=10,
            meaning='Review flags only, not statistical equivalence tests. Compare compact/full disagreement with full/full disagreement. Any material flag blocks automatic formal launch.'),
        formal_experiment='not launched by this runner; pilot evidence must be reviewed',
        uncertainty='15 matched states, two fresh closed-loop cases and one sample per arm; not a model ranking or proof of equivalence')
    write(OUT/'design.json',design);verify(design)
    for case in cases:
        for policy in base['controls']:write(OUT/'controls'/case['id']/(policy+'.json'),experiment(case,policy))
        for rule in ADAPTIVE_CONTROLLERS:write(OUT/'controls'/case['id']/(rule+'.json'),experiment(case,rule,rule_responder(rule)))
    for owner in ['concentrated','broad']:
        case=dict(id='no_ai_'+owner,seed=601,future=asdict(TaskFuture('reference',0.,8.,owner)))
        write(OUT/'references'/(owner+'.json'),experiment(case,'T00_open'))
    write(OUT/'status.json',dict(status='prepared',completed=0,expected=len(jobs),at=now()))
    print('Prepared 45 matched-state calls, 72 closed-loop calls, 48 fixed and 16 adaptive controls.',flush=True)


def run_job(job_id):
    design=read(OUT/'design.json');verify(design)
    job=next(j for j in design['jobs'] if j['id']==job_id);folder=OUT/'runs'/job_id
    if (folder/'verification.json').exists():return
    model=job['model'];journal=CompactJournal(folder,model)
    if job['kind']=='state':
        original=load_snapshot(model,job['case'],job['q'])
        messages=compact_messages(original) if job['variant']=='compact' else original
        answer=journal(messages)
        current=compact_packet(original);active=current['previous_policy']
        try:policy,plain=parse_policy(answer);valid=True;error=None;active=list(asdict(policy).values())
        except (ValueError,TypeError,OverflowError) as exc:valid=plain=False;error=str(exc)
        result=dict(job=job,valid=valid,plain_json=plain,error=error,executed_policy=active,public_answer=answer,
            public_state_digest=__import__('hashlib').sha256(json.dumps(current,sort_keys=True).encode()).hexdigest())
        assert CompactJournal(folder,model,replay=True)(messages)==answer
    else:
        case=next(c for c in design['model_cases'] if c['id']==job['case'])
        def run(responder):
            return experiment(case,model,lambda messages:responder(compact_messages(messages) if job['variant']=='compact' else messages))
        result=run(journal);assert result==run(CompactJournal(folder,model,replay=True))
        control=read(OUT/'controls'/case['id']/'T00_open.json')
        assert result['opening']==control['opening'] and result['population_hash']==control['population_hash']
    write(folder/'result.json',result);verify(design)
    write(folder/'verification.json',dict(exact_replay=True,result_sha256=digest(folder/'result.json'),at=now()))


def run_all():
    design=read(OUT/'design.json');verify(design)
    limits={m:threading.Semaphore(2) for m in MODELS}
    def worker(job):
        folder=OUT/'runs'/job['id'];folder.mkdir(parents=True,exist_ok=True)
        with limits[job['model']],(folder/'worker.log').open('a') as log:
            proc=subprocess.run([sys.executable,'-B','-u',str(__file__),'--job',job['id']],cwd=ROOT,stdout=log,stderr=log)
        if proc.returncode:raise RuntimeError(f'Worker exited {proc.returncode}; inspect saved log')
        return job['id']
    done=[];errors=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures={pool.submit(worker,j):j['id'] for j in design['jobs']}
        for f in as_completed(futures):
            try:done.append(f.result())
            except Exception as exc:errors.append(dict(job=futures[f],error=str(exc)))
            status=dict(status='running',completed=len(done),expected=len(design['jobs']),errors=errors,at=now())
            write(OUT/'status.json',status);print(status,flush=True)
    verify(design)
    write(OUT/'status.json',dict(status='complete' if not errors else 'incomplete',completed=len(done),expected=len(design['jobs']),errors=errors,at=now()))
    if errors:raise RuntimeError('Unresolved pilot transport errors')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true');parser.add_argument('--job');args=parser.parse_args()
    if args.prepare:prepare()
    elif args.job:run_job(args.job)
    else:run_all()
