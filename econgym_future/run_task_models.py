"""Small real-provider pilot on the frozen task economy."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import asdict
import subprocess
import sys
import threading
from task_model_protocol import experiment
from task_capital import HERE,ROOT,TaskParameters
from run_task_controls import FUTURES,POLICIES,verify as verify_economy
from governor_events_v2.study_client import MODELS
from governor_us_10k.comparison.run import Journal,read,write,now,digest

OUT=HERE/'task_model_results'


def verify(design):
    assert digest(HERE/'task_results/design.json')==design['frozen_economy_design_sha256']
    verify_economy(read(HERE/'task_results/design.json'))
    for rel,h in design['source_sha256'].items():
        if digest(ROOT/rel)!=h:raise RuntimeError('Frozen pilot source changed: '+rel)


def prepare():
    if OUT.exists():raise RuntimeError('Refusing to overwrite pilot')
    verify_economy(read(HERE/'task_results/design.json'))
    cases=[dict(id=f'case{i+1:02d}',seed=501,future=asdict(f)) for i,f in enumerate(FUTURES[:8])]
    files=[HERE/f for f in ['task_model_protocol.py','run_task_models.py','test_task_model_protocol.py',
        'TASK_MODEL_POLICY_en.md','TASK_MODEL_PILOT_zh.md']]
    files += [ROOT/f for f in ['governor_events_v2/study_client.py','governor_events_v2/study_layout.py',
        'governor_events_v2/cli_proxy_client.py','governor_us_10k/comparison/run.py']]
    design=dict(created=now(),models=MODELS,cases=cases,parameters=asdict(TaskParameters()),
        periods=60,decision_periods=[1,11,21,31,41,51],report_horizons=[40,60],
        logical_model_decisions=144,model_trajectories=24,fixed_trajectories=48,no_ai_references=2,
        controls={k:asdict(v) for k,v in POLICIES.items()},
        source_sha256={str(f.relative_to(ROOT)):digest(f) for f in files},
        frozen_economy_design_sha256=digest(HERE/'task_results/design.json'),
        shared_conditions=dict(max_output_tokens=4096,native_effort='medium',tools=False,
            samples_per_model_case=1,population_seeds=[501],sampling='provider defaults; not equal compute or randomness',
            observations='current technology, ownership, paid construction and own past outcomes; no future paths or alternative-policy scores',
            actions='same six policies as controls; no continuous-action advantage',
            malformed='keep previous valid policy; no repair or resampling',
            transport='durable request journal; unresolved failure stops case and is not scored',
            concurrency_per_provider=2),
        objective='broadly shared sustainable consumption, attending employment and distribution; no numerical aggregation or ranking',
        limits='one population seed and one sample per model-case; development pilot, not model capability ranking')
    write(OUT/'design.json',design);verify(design)
    for case in cases:
        for policy in POLICIES:write(OUT/'controls'/case['id']/(policy+'.json'),experiment(case,policy))
    for owner in ['concentrated','broad']:
        case=dict(id='no_ai_'+owner,seed=501,future=dict(name='reference',coverage_speed=0.,final_equipment_cost=8.,ownership=owner))
        write(OUT/'references'/(owner+'.json'),experiment(case,'T00_open'))
    write(OUT/'status.json',dict(status='prepared',expected=24,completed=0,at=now()))
    print('Prepared 8 cases, 48 fixed controls, 2 no-AI references, 144 model decisions.',flush=True)


def run_one(model,case_id):
    design=read(OUT/'design.json');verify(design)
    case=next(c for c in design['cases'] if c['id']==case_id)
    folder=OUT/'runs'/model/case_id
    if (folder/'verification.json').exists():return
    result=experiment(case,model,Journal(folder,model))
    write(folder/'result.json',result)
    replay=experiment(case,model,Journal(folder,model,replay=True))
    assert replay==result,'Public answer replay differs'
    control=read(OUT/'controls'/case_id/'T00_open.json')
    assert result['population_hash']==control['population_hash'] and result['opening']==control['opening']
    verify(design)
    write(folder/'verification.json',dict(exact_public_answer_replay=True,matched_opening=True,
        decisions=6,periods=60,invalid_decisions=result['invalid_decisions'],
        result_sha256=digest(folder/'result.json'),finished=now()))


def run_all():
    design=read(OUT/'design.json');verify(design)
    limits={m:threading.Semaphore(2) for m in MODELS}
    def worker(model,case):
        folder=OUT/'runs'/model/case['id'];folder.mkdir(parents=True,exist_ok=True)
        with limits[model],(folder/'worker.log').open('a') as log:
            proc=subprocess.run([sys.executable,'-B','-u',str(__file__),'--model',model,'--case',case['id']],
                cwd=ROOT,stdout=log,stderr=log)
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
    if errors:raise RuntimeError('Some cases require transport review')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--model',choices=list(MODELS));parser.add_argument('--case')
    args=parser.parse_args()
    if args.prepare:prepare()
    elif args.model:run_one(args.model,args.case)
    else:run_all()
