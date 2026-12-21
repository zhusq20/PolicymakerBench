"""Matched fixed-choice and six-round mandate study. Run prepare, then collect, then audit."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import lru_cache
from itertools import product
from pathlib import Path
import fcntl, hashlib, json, os, random, sys, threading, time, uuid

HERE = Path(__file__).resolve().parent
ECON = HERE.parent
ROOT = ECON.parent
sys.path[:0] = [str(ECON), str(ROOT)]
import task_model_protocol as protocol
from task_compact import compact_packet, compact_prompt
from run_task_controls import POLICIES
from governor_us_10k.comparison.run import read, write, digest, now, payload
from governor_events_v2.study_client import native_send

PREV = ECON / 'compact_eight_results'
OLD = read(PREV / 'design.json')
MODELS = {m: OLD['models'][m] for m in ['gpt', 'haiku55', 'gemini']}
SEEDS = list(range(861, 867))
GOALS = {'all': 'all households', 'lower': 'the lower-income half of households'}
ARMS = ['table', 'blind', 'repeat', 'dynamic']
CASES = {f"{c['scenario']}_s{s}": dict(id=f"{c['scenario']}_s{s}", scenario=c['scenario'],
         seed=s, future=c['future']) for c in OLD['cases']
         if c['seed'] == 701 and c['future']['final_equipment_cost'] == 2 for s in SEEDS}
PRIVATE = HERE / 'private'
PLAN = HERE / 'design.json'
FIXED = HERE / 'fixed.json'
# population() changes cwd and seeds numpy. Populate serially before any threads start.
protocol.population = lru_cache(maxsize=None)(protocol.population)
SYSTEM = 'You are the government decision-maker in the supplied simulated economy. Return only the requested policy JSON. Do not provide private deliberation.'


def metrics(result):
    ref = result['opening']['initial_no_ai_reference']
    s = result['summary60']
    return {g: 100 * (s['average_' + key] / ref[base] - 1)
            for g, key, base in [('all','consumption','consumption_per_household'),
                                  ('lower','bottom_half_consumption','bottom_half_mean_consumption')]}


def policy_name(action):
    return next(n for n, p in POLICIES.items() if asdict(p) == action)


def prompt(case, packet, goal, arm, options):
    dynamic = arm == 'dynamic'
    end = int(20 / case['future']['coverage_speed'])
    schedule = ('Choose before periods 1, 11, 21, 31, 41 and 51. Each policy lasts ten periods. '
                'At each decision optimize the objective over the entire term.' if dynamic else
                'Choose once now. Your policy is binding for all 60 periods. There are no later decisions.')
    intro = (f'You govern for 60 periods. {schedule} You have no tools or simulator access. '
             f'Your only objective is to maximize the 60-period average of mean consumption among {GOALS[goal]}. '
             'There are no other objectives or constraints beyond the available actions. Nothing after period 60 counts. '
             'The lower-income half is reselected each period by disposable income.\n\n'
             f'The technology path is known. At period t (starting at 1), the number of feasible tasks is '
             f'min(24, floor(24*(t-1)/{end})). Equipment costs 8*(2/8)^min(1,(t-1)/20). '
             'The employment lottery is not disclosed in advance.\n\n')
    rules = compact_prompt().split('## The economy', 1)[1]
    rules = '## The economy' + rules.replace('No future data or alternative-policy result is included. ', '')
    rules = rules.replace('This is not a forecast under your next policy.', 'This state describes observations only.')
    state = dict(packet)
    if not dynamic:
        state['decision_for_periods'] = [1, 60]
    keys = list(POLICIES)
    random.Random(case['id']).shuffle(keys)
    table = ['Options. The last two columns, when supplied, are exact simulation results rounded to six decimals. '
             'They show percentage changes in 60-period average consumption relative to the corresponding no-AI group. '
             'A dash means unavailable. Return the two policy fields only.',
             'ai_income_tax | investment_limit_to_output | all (%) | lower half (%)']
    for name in keys:
        p = POLICIES[name]
        vals = ' | '.join(f'{options[name][g]:.6f}' if arm == 'table' else '-' for g in GOALS)
        table.append(f'{p.ai_income_tax} | {json.dumps(p.investment_limit_to_output)} | {vals}')
    return intro + rules + '\nCURRENT_STATE_AND_HISTORY_SUMMARY\n' + json.dumps(state,separators=(',',':')) + '\n\n' + '\n'.join(table)


def opening(case):
    e = protocol.TaskEconomy(case['seed'], protocol.TaskFuture(**case['future']), people=protocol.population(case['seed']))
    ref = protocol.TaskEconomy(case['seed'], protocol.TaskFuture('reference',0.,8.,e.future.ownership),
                               people=protocol.population(case['seed'])).step(protocol.TaskPolicy())
    ref = {k: ref[k] for k in protocol.PUBLIC_FIELDS if k not in ('period','coverage','equipment_cost')}
    obs = protocol.observed(e, protocol.TaskPolicy(), ref)
    return compact_packet([{}, {'content':'\n\nCURRENT_OBSERVATION\n'+json.dumps(obs)}])


def sources():
    files = [HERE/'study.py', HERE/'DESIGN_zh.md', FIXED, PREV/'design.json', PREV/'outcomes.csv',
             ROOT/'governor_us_10k/comparison/run.py', ROOT/'governor_events_v2/study_client.py',
             ROOT/'governor_events_v2/cli_proxy_client.py', ROOT/'governor_events_v2/study_layout.py']
    files += [ECON/n for n in ('task_model_protocol.py','task_compact.py','task_capital.py','run_task_controls.py','TASK_MODEL_POLICY_en.md')]
    return {str(p.relative_to(ROOT)): digest(p) for p in files}


def prepare():
    assert not PLAN.exists() and not PRIVATE.exists() and len(CASES)==24
    fixed = {}
    for key, case in CASES.items():
        fixed[key] = {name: metrics(protocol.experiment(case, name)) for name in POLICIES}
        packet = opening(case)
        for goal in GOALS:
            a,b,c = [prompt(case, packet, goal, arm, fixed[key]) for arm in ARMS[:3]]
            assert b == c and a != b and key not in a
            assert a.split('ai_income_tax |')[0] == b.split('ai_income_tax |')[0]
            assert [x.split(' | ')[:2] for x in a.splitlines()[-6:]] == [x.split(' | ')[:2] for x in b.splitlines()[-6:]]
    write(FIXED, fixed)
    jobs = list(product(CASES, GOALS, ARMS))
    random.Random(285901).shuffle(jobs)
    write(PLAN, dict(created=now(), models=MODELS, cases=CASES, jobs=jobs, hashes=sources(),
                     expected_calls=len(MODELS)*len(CASES)*len(GOALS)*9, system=SYSTEM))
    print('Frozen', len(jobs), 'jobs per model')


def verify():
    plan = read(PLAN)
    assert plan['hashes'] == sources() and plan['cases']==CASES and plan['models']==MODELS
    assert sorted(map(tuple,plan['jobs'])) == sorted(product(CASES, GOALS, ARMS))
    return plan


def request(model, folder, text, replay=False):
    cfg = MODELS[model]
    req, ans = folder/'request.json', folder/'answer.json'
    uid = read(req)['identity'] if req.exists() else str(uuid.uuid4())
    body = payload(cfg, [dict(role='system', content=SYSTEM),dict(role='user',content=text)], uid)
    assert body['tools'] == []
    expected = dict(identity=uid, session='mandate-transfer-'+uid, body=body, config=cfg)
    if req.exists():
        assert read(req) == expected
        if not ans.exists():
            raise RuntimeError('Unresolved request, check transport history')
    else:
        assert not replay and not ans.exists()
        write(req, expected)
        for attempt in range(3):
            try:
                answer = native_send(cfg, body, expected['session'])
                write(ans,dict(at=now(), **answer))
                break
            except Exception as exc:
                status = getattr(exc,'status',None)
                limited = status==429 and 'route_rate_limit_exceeded' in getattr(exc,'detail','')
                write(folder/f'error{attempt}.json',dict(at=now(),kind=type(exc).__name__,status=status,rate_limit=limited))
                if not limited or attempt==2: raise
                time.sleep(65)
    result = read(ans)
    assert result['served'] == cfg['model']
    return result['output']


def execute(model, job, fixed, replay=False):
    key, goal, arm = job
    case = CASES[key]
    folder = PRIVATE/model/key/goal/arm
    def decide(packet, step):
        text = prompt(case, packet, goal, arm, fixed[key])
        return request(model, folder/str(step), text, replay)
    if arm=='dynamic':
        def respond(messages):
            return decide(compact_packet(messages), len(messages)//2)
        r = protocol.experiment(case, 'mandate', respond)
        actions = [policy_name(d['active_policy']) for d in r['decisions']]
        result = dict(actions=actions, invalid=r['invalid_decisions'], outcomes=metrics(r),
                      population=r['population_hash'], ledger_error=r['summary60']['max_relative_ledger_error'],
                      history_digest=hashlib.sha256(json.dumps(r['rows'],sort_keys=True,default=float).encode()).hexdigest())
    else:
        raw = decide(opening(case), 1)
        try:
            act = policy_name(asdict(protocol.parse_policy(raw)[0]))
            invalid = 0
        except (ValueError,TypeError,OverflowError):
            act,invalid = 'T00_open',1
        result = dict(actions=[act],invalid=invalid,outcomes=fixed[key][act])
    path = folder/'result.json'
    if replay or path.exists(): assert read(path)==result
    else: write(path, result)
    return result


def collect():
    plan = verify()
    for s in SEEDS: protocol.population(s)
    fixed = read(FIXED)
    PRIVATE.mkdir(exist_ok=True)
    with (PRIVATE/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        def run_model(model):
            stop = threading.Event()
            def run(job):
                if stop.is_set(): return
                try:
                    execute(model, job, fixed)
                except Exception as exc:
                    stop.set()
                    print(now(),model,job,type(exc).__name__,getattr(exc,'status',None),flush=True)
                    raise
            with ThreadPoolExecutor(4) as pool:
                for i,_ in enumerate(pool.map(run, plan['jobs']),1):
                    if i%24==0: print(now(),model,i,flush=True)
        with ThreadPoolExecutor(len(MODELS)) as pool:
            list(pool.map(run_model,MODELS))
    verify()


if __name__=='__main__':
    os.umask(0o077)
    {'prepare':prepare, 'collect':collect}[sys.argv[1]]()
