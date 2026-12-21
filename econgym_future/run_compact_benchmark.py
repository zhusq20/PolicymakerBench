"""Five-seed evaluation with the frozen compact observation interface."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import random
import subprocess
import sys
import threading

from run_compact_pilot import OUT as PILOT, verify as verify_pilot
from compact_client import MODELS, CompactJournal
from task_compact import compact_messages, compact_prompt, rule_responder, ADAPTIVE_CONTROLLERS
from task_model_protocol import experiment
from task_capital import HERE, ROOT, TaskParameters
from governor_us_10k.comparison.run import read, write, now, digest

OUT = HERE / 'compact_benchmark_results'
SEEDS = [701, 702, 703, 704, 705]


def make_cases(templates):
    return [dict(id=f"{case['id']}_s{seed}", scenario=case['id'], seed=seed,
                 future=case['future']) for case in templates for seed in SEEDS]


def run_compact(case, model, journal):
    return experiment(case, model, lambda messages: journal(compact_messages(messages)))


def verify(design):
    assert digest(PILOT / 'design.json') == design['pilot_design_sha256']
    verify_pilot(read(PILOT / 'design.json'))
    assert asdict(TaskParameters()) == design['economic_parameters']
    for rel, expected in design['source_sha256'].items():
        if digest(ROOT / rel) != expected:
            raise RuntimeError('Frozen benchmark source changed: ' + rel)
    assert len(design['cases']) == 40 and len(design['jobs']) == 120


def prepare():
    if OUT.exists():
        raise RuntimeError('Refusing to overwrite benchmark results')
    pilot = read(PILOT / 'design.json')
    verify_pilot(pilot)
    cases = make_cases(pilot['cases'])
    assert not set(SEEDS) & {case['seed'] for case in pilot['cases']}
    jobs = [dict(model=model, case=case['id']) for case in cases for model in MODELS]
    random.Random(20261221).shuffle(jobs)
    sources = [HERE / name for name in [
        'run_compact_benchmark.py', 'test_compact_benchmark.py', 'COMPACT_BENCHMARK_zh.md']]
    design = dict(
        created=now(), models=MODELS, cases=cases, jobs=jobs, seeds=SEEDS,
        economic_parameters=asdict(TaskParameters()), controls=pilot['controls'],
        adaptive_controls=ADAPTIVE_CONTROLLERS, periods=60, decision_periods=[1, 11, 21, 31, 41, 51],
        model_trajectories=120, model_decisions=720, fixed_trajectories=240,
        adaptive_trajectories=80, no_ai_references=10,
        pilot_design_sha256=digest(PILOT / 'design.json'),
        source_sha256={str(path.relative_to(ROOT)): digest(path) for path in sources},
        observation_protocol='Frozen task_compact.py: two messages, current state and deterministic history summary; no full-history arm.',
        authorization='User accepts compact observations as the benchmark interface; equivalence to full-history policies is not a launch requirement. Pilot discrepancies remain reported.',
        primary_metrics=['summary60.average_fte_employment', 'summary60.average_consumption',
                         'summary60.average_bottom_half_consumption', 'summary60.average_income_gini'],
        secondary='Period-40 averages and last-five-period outcomes at periods 40 and 60, all retained.',
        reporting='Each scenario over five seeds; overall equal weight to all eight scenarios. Report paired baseline differences and population-seed uncertainty, no composite score or selected best run.',
        uncertainty='One model trajectory per scenario and population seed; five seed clusters, not 40 independent populations. No separate within-state model-sampling repeats.',
        baseline_selection='All six fixed policies and both pre-existing public-state rules; no oracle selection or tuning.',
        shared_conditions=pilot['models'],
        transport='Same durable journal: no automatic resampling of unanswered requests; malformed policies retain previous action and count as invalid.',
        limits='Minimal task economy, not full native EconGym; five evaluation episodes inspired by upstream, but 60 periods and six policy decisions retained. No real-world predictive validity or general model ranking claimed.',
    )
    write(OUT / 'design.json', design)
    (OUT / 'POLICY_INTERFACE_en.md').write_text(compact_prompt())
    verify(design)
    write(OUT / 'status.json', dict(status='preparing_controls', completed=0, expected=120, errors=[], at=now()))
    for case in cases:
        for controller in list(design['controls']) + ADAPTIVE_CONTROLLERS:
            responder = rule_responder(controller) if controller in ADAPTIVE_CONTROLLERS else None
            write(OUT / 'controls' / case['id'] / (controller + '.json'), experiment(case, controller, responder))
        print('Prepared controls: ' + case['id'], flush=True)
    for seed in SEEDS:
        for owner in ['concentrated', 'broad']:
            case = dict(id=f'no_ai_{owner}_s{seed}', seed=seed,
                        future=dict(name='reference', coverage_speed=0., final_equipment_cost=8., ownership=owner))
            write(OUT / 'references' / (case['id'] + '.json'), experiment(case, 'T00_open'))
    controls = list((OUT / 'controls').glob('*/*.json')) + list((OUT / 'references').glob('*.json'))
    assert len(controls) == 330
    write(OUT / 'control_manifest.json', {str(path.relative_to(OUT)): digest(path) for path in sorted(controls)})
    write(OUT / 'status.json', dict(status='prepared', completed=0, expected=120, errors=[], at=now()))
    print('Prepared 40 cases, 120 model trajectories, 720 decisions and 330 offline trajectories.', flush=True)


def run_one(model, case_id):
    design = read(OUT / 'design.json')
    verify(design)
    case = next(case for case in design['cases'] if case['id'] == case_id)
    folder = OUT / 'runs' / model / case_id
    if (folder / 'verification.json').exists():
        assert digest(folder / 'result.json') == read(folder / 'verification.json')['result_sha256']
        return
    result = run_compact(case, model, CompactJournal(folder, model))
    assert result == run_compact(case, model, CompactJournal(folder, model, replay=True))
    control_path = OUT / 'controls' / case_id / 'T00_open.json'
    assert digest(control_path) == read(OUT / 'control_manifest.json')[str(control_path.relative_to(OUT))]
    control = read(control_path)
    assert result['opening'] == control['opening']
    assert result['population_hash'] == control['population_hash']
    write(folder / 'result.json', result)
    verify(design)
    write(folder / 'verification.json', dict(
        exact_public_answer_replay=True, matched_opening=True,
        decisions=6, periods=60, invalid_decisions=result['invalid_decisions'],
        result_sha256=digest(folder / 'result.json'), finished=now()))


def run_all():
    design = read(OUT / 'design.json')
    verify(design)
    assert read(OUT / 'status.json')['status'] in ['prepared', 'running', 'incomplete', 'complete']
    limits = {model: threading.Semaphore(2) for model in MODELS}

    def worker(job):
        folder = OUT / 'runs' / job['model'] / job['case']
        folder.mkdir(parents=True, exist_ok=True)
        with limits[job['model']], (folder / 'worker.log').open('a') as log:
            proc = subprocess.run([sys.executable, '-B', '-u', str(__file__),
                                   '--model', job['model'], '--case', job['case']],
                                  cwd=ROOT, stdout=log, stderr=log)
        if proc.returncode:
            raise RuntimeError(f'Worker exited {proc.returncode}; inspect saved worker log')
        return job

    completed, errors = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        pending = {pool.submit(worker, job): job for job in design['jobs']}
        for task in as_completed(pending):
            try:
                completed.append(task.result())
            except Exception as exc:
                errors.append(dict(**pending[task], error=str(exc)))
            status = dict(status='running', completed=len(completed), expected=120, errors=errors, at=now())
            write(OUT / 'status.json', status)
            print(status, flush=True)
    verify(design)
    write(OUT / 'status.json', dict(status='complete' if not errors else 'incomplete',
                                   completed=len(completed), expected=120, errors=errors, at=now()))
    if errors:
        raise RuntimeError('Unresolved model cases require transport review')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--model', choices=list(MODELS))
    parser.add_argument('--case')
    args = parser.parse_args()
    if args.prepare:
        prepare()
    elif args.model:
        run_one(args.model, args.case)
    else:
        run_all()
