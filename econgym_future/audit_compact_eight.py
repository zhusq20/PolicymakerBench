"""Eight-model audit. Retain the original ledger identities and verify both batches together."""
import gzip
import json
import math

from run_compact_benchmark import SEEDS, run_compact
from run_compact_eight import OUT, MODELS, verify, init_worker, base
from compact_client import CompactJournal
from task_compact import ADAPTIVE_CONTROLLERS, rule_responder, compact_prompt
from task_model_protocol import experiment, parse_policy
from governor_us_10k.comparison.run import read, write, digest


def main():
    init_worker()
    design = read(OUT / 'design.json')
    verify(design)
    assert read(OUT / 'status.json')['status'] == 'complete'
    assert (OUT / 'POLICY_INTERFACE_en.md').read_text() == compact_prompt()
    for rel, expected in read(OUT / 'control_manifest.json').items():
        assert digest(OUT / rel) == expected
    steps, largest, calls, invalid = 0, 0., 0, 0
    populations, opening_by_case, usage = {}, {}, {}

    def reconcile(result, seed):
        nonlocal steps, largest
        populations.setdefault(seed, set()).add(result['population_hash'])
        rows = result['rows']
        previous_cap = previous_book = previous_total = 0.
        assert len(rows) == 60 and len(result['decisions']) == 6
        for t, row in enumerate(rows):
            def equal(a, b):
                nonlocal largest
                error = abs(a-b)/max(1., abs(a), abs(b))
                largest = max(largest, error)
                assert error < 1e-8, (result['case_id'], result['controller'], t, a, b)
            steps += 1
            assert all(math.isfinite(v) for v in row.values() if isinstance(v, (float, int)))
            policy = row['policy']
            assert policy == result['decisions'][t//10]['active_policy']
            equal(row['period'], t+1)
            equal(row['output'], row['wage_income']+row['ai_rent']+row['ordinary_rent'])
            equal(row['output'], row['consumption_per_household']*row['population']+row['investment'])
            equal(row['ai_income_tax'], policy['ai_income_tax']*max(row['ai_rent']-row['ai_depreciation'], 0.))
            equal(row['dividend']+row['investment']+row['ai_income_tax'], row['ai_rent']+row['ordinary_rent'])
            equal(row['ai_book']+row['pending_book'], previous_total+row['investment']-row['ai_depreciation'])
            equal(row['ai_depreciation'], .15*(previous_book+row['commissioned_book']))
            equal(row['ai_capacity'], .85*(previous_cap+row['commissioned_capacity']))
            equal(row['ai_book'], .85*(previous_book+row['commissioned_book']))
            equal(row['commissioned_book'], rows[t-2]['investment'] if t >= 2 else 0.)
            equal(row['commissioned_capacity'], rows[t-2]['investment']/rows[t-2]['equipment_cost'] if t >= 2 else 0.)
            equal(row['pending_book'], sum(r['investment'] for r in rows[max(0, t-1):t+1]))
            equal(row['pending_capacity'], sum(r['investment']/r['equipment_cost'] for r in rows[max(0, t-1):t+1]))
            funding = .5*(row['ai_rent']+row['ordinary_rent']-row['ai_income_tax'])
            if policy['investment_limit_to_output'] is not None:
                funding = min(funding, .1*row['output'])
            equal(row['funding_limit'], funding)
            assert 0 <= row['investment'] <= funding+1e-7
            previous_cap, previous_book = row['ai_capacity'], row['ai_book']
            previous_total = row['ai_book']+row['pending_book']

    for case in design['cases']:
        for controller in list(design['controls']) + ADAPTIVE_CONTROLLERS:
            result = read(OUT / 'controls' / case['id'] / (controller+'.json'))
            responder = rule_responder(controller) if controller in ADAPTIVE_CONTROLLERS else None
            assert result == experiment(case, controller, responder)
            opening_by_case.setdefault(case['id'], result['opening'])
            assert result['opening'] == opening_by_case[case['id']]
            reconcile(result, case['seed'])
    print('Replayed 320 fixed/adaptive trajectories.', flush=True)
    for seed in SEEDS:
        for owner in ['concentrated', 'broad']:
            reconcile(read(OUT / 'references' / f'no_ai_{owner}_s{seed}.json'), seed)
    cases = {case['id']: case for case in design['cases']}
    assert len(cases) == 40
    expected = len(design['jobs'])
    ids = set()
    for index, job in enumerate(design['jobs']):
        model, case_id = job['model'], job['case']
        folder = OUT / 'runs' / model / case_id
        result = read(folder / 'result.json')
        assert result['case_id'] == case_id and result['controller'] == model
        assert result['invalid_decisions'] == sum(not d['valid'] for d in result['decisions'])
        assert digest(folder / 'result.json') == read(folder / 'verification.json')['result_sha256']
        assert result == run_compact(cases[case_id], model, CompactJournal(folder, model, replay=True))
        assert result['opening'] == opening_by_case[case_id]
        reconcile(result, cases[case_id]['seed'])
        for q in range(1, 7):
            answer = read(folder / f'q{q:02d}' / 'answer.json')
            with gzip.open(folder / f'q{q:02d}' / 'request.json.gz', 'rt') as f:
                request = json.load(f)
            assert request['config'] == MODELS[model] and answer['served'] == MODELS[model]['model']
            assert answer['response_id'] and answer['response_id'] not in ids
            ids.add(answer['response_id'])
            assert len(request['messages']) == 2
            assert request['messages'][1]['content'].startswith(compact_prompt()+'\n\nCURRENT_STATE_AND_HISTORY_SUMMARY\n')
            try:
                parse_policy(answer['output'])
            except (ValueError, TypeError, OverflowError):
                invalid += 1
            calls += 1
            counters = usage.setdefault(model, dict(calls=0, input=0, output=0, cached=0, total=0))
            counters['calls'] += 1
            for key, value in answer['tokens'].items():
                counters[key] += value
        if (index+1) % 20 == 0:
            print(f'Replayed {index+1}/{expected} model trajectories.', flush=True)
    assert steps == (expected+330)*60 and calls == expected*6 == 1920
    assert all(usage[m]['calls'] == 240 for m in MODELS)
    assert all(usage[m] == u for m, u in read(base.OUT/'audit.json')['usage'].items())
    assert set(populations) == set(SEEDS) and all(len(v) == 1 for v in populations.values())
    assert len(set.union(*populations.values())) == 5
    verify(design)
    result = dict(status='pass', model_calls=calls, invalid_decisions=invalid,
                  exact_model_replays=expected, unique_response_ids=len(ids), exact_control_replays=320, reference_trajectories=10,
                  audited_periods=steps, max_independent_relative_error=largest,
                  matched_openings=True, distinct_population_seeds=5,
                  compact_interface_only=True, frozen_economy_unchanged=True,
                  usage=usage, transport_errors=len(list((OUT/'runs').glob('*/*/q*/transport_error.json'))),
                  interpretation='Compact observations define this benchmark; no full-history equivalence claim.')
    write(OUT / 'audit.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
