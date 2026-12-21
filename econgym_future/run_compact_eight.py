"""Add five models to the frozen compact benchmark without querying the original three."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from collections import Counter
import fcntl
import multiprocessing
from pathlib import Path
import random
import traceback

import run_compact_benchmark as base
import compact_client
from governor_events_v2 import cli_proxy_client
from governor_us_10k.comparison.run import read, write, now, digest

OUT = base.HERE / 'compact_eight_results'
EXTRA = {
    'opus55': ('claude', 'claude-opus-5-5'),
    'sonnet55': ('claude', 'claude-sonnet-5-5'),
    'sol61': ('codex', 'gpt-6.1-sol'),
    'luna6': ('codex', 'gpt-6-luna'),
    'flash38': ('antigravity', 'gemini-3.8-flash-tiered'),
}
MODELS = {**base.MODELS, **{k: dict(provider=p, model=m, effort='medium', max_tokens=4096)
                           for k, (p, m) in EXTRA.items()}}
ROUTES = cli_proxy_client.ROUTES


def verify(design):
    for rel, expected in design['source_sha256'].items():
        if digest(base.ROOT / rel) != expected:
            raise RuntimeError('Frozen file changed: ' + rel)
    original = read(base.OUT / 'design.json')
    base.verify(original)
    for key in ['cases', 'seeds', 'controls', 'adaptive_controls', 'economic_parameters',
                'periods', 'decision_periods', 'primary_metrics', 'reporting', 'transport']:
        assert design[key] == original[key]
    assert design['models'] == MODELS and original['models'] == base.MODELS
    assert len(design['jobs']) == 320 and design['jobs'][:120] == original['jobs']
    assert {(j['model'], j['case']) for j in design['jobs']} == {
        (m, c['id']) for m in MODELS for c in original['cases']}
    assert (OUT / 'POLICY_INTERFACE_en.md').read_text() == base.compact_prompt()
    assert digest(OUT / 'control_manifest.json') == digest(base.OUT / 'control_manifest.json')


def prepare():
    original = read(base.OUT / 'design.json')
    base.verify(original)
    assert read(base.OUT / 'audit.json')['status'] == 'pass'
    assert read(base.OUT / 'status.json')['status'] == 'complete'
    assert original['models'] == base.MODELS and len(EXTRA) == 5
    for rel, expected in read(base.OUT / 'control_manifest.json').items():
        assert digest(base.OUT / rel) == expected
    for job in original['jobs']:
        folder = base.OUT / 'runs' / job['model'] / job['case']
        assert digest(folder/'result.json') == read(folder/'verification.json')['result_sha256']
    routes = read(ROUTES)
    gemini = routes['routes']['antigravity']
    assert gemini['endpoint'] == '/v1beta/models/gemini-3-flash:generateContent'
    gemini.update(model=EXTRA['flash38'][1], endpoint='/v1beta/models/gemini-3.8-flash-tiered:generateContent')
    routes['scope'] = 'Only for the five additional models. No direct CLI fallback.'
    OUT.mkdir()
    (OUT/'runs').mkdir()
    for rel in ['controls', 'references'] + ['runs/'+m for m in base.MODELS]:
        (OUT/rel).symlink_to(Path('..', *(['..'] if rel.startswith('runs/') else []), base.OUT.name, rel),
                             target_is_directory=True)
    for filename in ['control_manifest.json', 'POLICY_INTERFACE_en.md']:
        (OUT/filename).write_bytes((base.OUT/filename).read_bytes())
    write(OUT/'routes.json', routes)
    added = [dict(model=model, case=c['id']) for c in original['cases'] for model in EXTRA]
    random.Random(20261221).shuffle(added)
    frozen = [Path(__file__).resolve(), OUT/'routes.json', ROUTES, base.OUT/'design.json',
              base.OUT/'audit.json', base.OUT/'control_manifest.json', base.OUT/'overall_by_metric.csv',
              base.HERE/'report_compact_benchmark.py', base.HERE/'audit_compact_benchmark.py']
    design = {k: v for k, v in original.items() if k not in ('shared_conditions','authorization')}
    design.update(created=now(), models=MODELS, jobs=original['jobs']+added,
                  source_sha256={str(f.relative_to(base.ROOT)): digest(f) for f in frozen},
                  model_trajectories=320, model_decisions=1920, additional_trajectories=200,
                  additional_calls=1200, reused_models=list(base.MODELS), added_models=list(EXTRA),
                  scheduling='Shuffle new jobs with seed 20261221, max 2 per model and 6 total.',
                  shared_conditions=read(base.HERE/'task_model_results/design.json')['shared_conditions'] |
                  dict(population_seeds=base.SEEDS, concurrency_per_provider=None, concurrency_per_model=2,
                       observations=original['observation_protocol']),
                  authorization='Five requested P0 additions only, original 120 trajectories reused unchanged.')
    write(OUT/'design.json', design)
    verify(design)
    write(OUT/'status.json',dict(status='prepared',completed=0,expected=200,errors=[],at=now()))
    print('Verified original run and 330 controls/references. Prepared 200 new trajectories.')


def init_worker():
    # Process-local overrides keep frozen client code and the previous routing file intact.
    compact_client.MODELS = MODELS
    cli_proxy_client.ROUTES = OUT/'routes.json'


def run_one(job):
    model, case_id = job['model'], job['case']
    assert model in EXTRA
    design = read(OUT/'design.json')
    case = next(c for c in design['cases'] if c['id'] == case_id)
    folder = OUT/'runs'/model/case_id
    folder.mkdir(exist_ok=True, parents=True)
    try:
        if (folder/'verification.json').exists():
            assert digest(folder/'result.json') == read(folder/'verification.json')['result_sha256']
            return
        control = OUT/'controls'/case_id/'T00_open.json'
        assert digest(control) == read(OUT/'control_manifest.json')[str(control.relative_to(OUT))]
        result = base.run_compact(case, model, compact_client.CompactJournal(folder, model))
        assert result == base.run_compact(case, model, compact_client.CompactJournal(folder, model, replay=True))
        ref = read(control)
        assert result['opening'] == ref['opening'] and result['population_hash'] == ref['population_hash']
        write(folder/'result.json', result)
        write(folder/'verification.json', dict(exact_public_answer_replay=True, matched_opening=True,
              decisions=6, periods=60, invalid_decisions=result['invalid_decisions'],
              result_sha256=digest(folder/'result.json'), finished=now()))
    except Exception:
        (folder/'worker.log').write_text(traceback.format_exc())
        raise


def run():
    design = read(OUT/'design.json')
    verify(design)
    pending = design['jobs'][120:]
    active, completed, errors, stopped = {}, Counter(), [], set()

    def status(state):
        current = dict(status=state, completed=sum(completed.values()), expected=200,
                       by_model=dict(completed), errors=errors, at=now())
        write(OUT/'status.json',current)
        print(current, flush=True)

    status('running')
    with ProcessPoolExecutor(6, mp_context=multiprocessing.get_context('spawn'),
                             initializer=init_worker) as pool:
        while active or pending:
            busy = Counter(j['model'] for j in active.values())
            while len(active) < 6:
                job = next((j for j in pending if busy[j['model']] < 2 and j['model'] not in stopped), None)
                if job is None:
                    break
                pending.remove(job)
                active[pool.submit(run_one, job)] = job
                busy[job['model']] += 1
            if not active:
                break
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                job = active.pop(future)
                try:
                    future.result()
                    completed[job['model']] += 1
                except Exception as exc:
                    errors.append(dict(**job, error=type(exc).__name__))
                    stopped.add(job['model'])
                status('running')
    verify(design)
    status('complete' if not errors and not pending else 'incomplete')
    if errors or pending:
        raise RuntimeError('Unfinished models require review')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare',action='store_true')
    args = parser.parse_args()
    if args.prepare:
        prepare()
    else:
        with (OUT/'run.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            run()
