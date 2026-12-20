"""Read-only audit of saved model submissions; no provider calls or experiment edits."""
import ast
from collections import Counter
from copy import deepcopy
import csv
from datetime import datetime, timezone
import hashlib
import json
from math import expm1
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from governor_events_v2.interface_trial.structured_formula import history_formal as formal, trial
from governor_events_v2.interface_trial.structured_formula.policy_repetition import canonical
from governor_events_v2 import office, protocol
from env_v6.law import Law
from env_v3.law import InvalidLaw

OUT = Path(__file__).resolve().parent
SOURCE = formal.DEFAULT

def read(p):
    return json.loads(p.read_text())

def write(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def terms(source):
    return json.loads(source) if isinstance(source, str) else source

class AndToConditional(ast.NodeTransformer):
    def visit_BoolOp(self, node):
        self.generic_visit(node)
        if not isinstance(node.op, ast.And):
            raise ValueError('Only explicit and is supported in this diagnostic')
        result = node.values[-1]
        for value in reversed(node.values[:-1]):
            result = ast.IfExp(test=value, body=result, orelse=deepcopy(value))
        return result

def diagnose(answer):
    """Exact envelope recovery and semantics-preserving and rewrite; no guessed policy."""
    try:
        reply = trial.unwrap(answer)['output']
        Law(protocol.decode(reply)) if json.loads(reply)['law'] is not None else None
        return None, None, None
    except Exception as exc:
        error = str(exc)
    candidate = None
    repair_kind = None
    if not answer.get('calls'):
        try:
            obj = json.loads(answer['output'])
            if set(obj) == {'calls', 'output'}:
                candidate = json.loads(trial.unwrap(obj)['output'])
                repair_kind = 'text_copy_of_history_tool_envelope'
            elif set(obj) == {'law', 'note'}:
                candidate, repair_kind = obj, 'standalone_law_json'
        except Exception:
            pass
    elif len(answer['calls']) > 1:
        args = [terms(c['arguments']) for c in answer['calls']]
        if all(c['name'] == 'submit_policy' for c in answer['calls']) and all(a.get('law') is None for a in args) and not answer.get('output'):
            candidate, repair_kind = args[0], 'duplicate_keep_call'
    else:
        try:
            candidate = json.loads(trial.unwrap(answer)['output'])
            law = candidate['law']
            if law is not None:
                rewritten = {}
                for k, expr in law.items():
                    tree = ast.parse(expr, mode='eval')
                    rewritten[k] = ast.unparse(ast.fix_missing_locations(AndToConditional().visit(tree)))
                candidate['law'] = rewritten
                repair_kind = 'and_to_nested_conditionals'
        except Exception:
            candidate = None
    if candidate is not None:
        try:
            reply = json.dumps(candidate, separators=(',', ':'))
            if candidate['law'] is not None:
                Law(protocol.decode(reply))
            return error, repair_kind, reply
        except Exception:
            pass
    return error, 'not_mechanically_repaired', None

def csv_write(name, rows):
    with (OUT / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def main():
    lock = formal.check_lock(SOURCE)
    if any(not (SOURCE / m / t['id'] / 'result.json').exists() for m in lock['models'] for t in lock['tasks']):
        raise RuntimeError('This audit expects the completed batch')
    write('source_summary.json', read(SOURCE / 'summary.json'))
    baselines = read(SOURCE / 'baselines.json')
    metadata = dict(started=datetime.now(timezone.utc).isoformat(), source=str(SOURCE),
                    audit_script_sha256=digest(Path(__file__)), source_and_config_verified=True,
                    counterfactual='Saved future submissions held fixed by quarter, with only unambiguous envelope/and repairs. No new model reasoning. Not a corrected model benchmark.')
    decisions, executions, errors, task_rows, samples = [], [], [], [], {}
    hashes = {}
    groups = {}
    original_quarter_with = office.events.quarter_with
    attempts = []

    def observed_quarter_with(extra, elasticity):
        inner = original_quarter_with(extra, elasticity)
        def observed(*args, **kwargs):
            law, q = args[2], args[9]
            try:
                row = inner(*args, **kwargs)
            except InvalidLaw as exc:
                attempts.append(dict(q=q, law=law.source, error=str(exc), row=None))
                raise
            attempts.append(dict(q=q, law=law.source, error=None, row=row))
            return row
        return observed

    office.events.quarter_with = observed_quarter_with
    for model, config in lock['models'].items():
        counts = Counter()
        for meta in lock['tasks']:
            path = SOURCE / model / meta['id']
            saved = read(path / 'result.json')
            case = formal.original.case_for(meta)
            attempts.clear()
            actual = formal.replay(path, case, config)
            assert actual == saved, (model, meta['id'], 'exact replay mismatch')
            counts['exact_replay_tasks'] += 1
            # conduct runs the saved policy first and the current-law baseline second.
            boundary = next(i for i in range(1, len(attempts)) if attempts[i]['q'] == 1 and attempts[i-1]['q'] == 40)
            realized = {}
            for a in attempts[:boundary]:
                if a['row'] is not None:
                    realized[a['q']] = a
                if a['error']:
                    counts['runtime_formula_errors'] += 1
            assert len(realized) == 40
            baseline = {a['q']: a for a in attempts[boundary:] if a['row'] is not None}
            repairs = {}
            for call in saved['calls']:
                q = call['quarter']
                ans_path = path / f'q{q:02}' / 'answer.json'
                answer = read(ans_path)
                hashes[str(ans_path.relative_to(ROOT))] = digest(ans_path)
                error, repair_kind, repaired_reply = diagnose(answer)
                try:
                    translated = trial.unwrap(answer)['output']
                except Exception:
                    translated = '{}'
                assert translated == call['reply']
                assert protocol.decode(translated) == call['law']
                obs = json.loads(call['messages'][1]['content'].split(protocol.DATA_MARKER, 1)[1])['observation']
                law = terms(call['law']) if call['law'] is not None else None
                if error:
                    category = 'invalid_submission'
                    counts['error_' + repair_kind] += 1
                    errors.append(dict(model=model, task=meta['id'], quarter=q, error=error,
                                       diagnostic_repair=repair_kind, answer_path=str(ans_path.relative_to(ROOT)),
                                       public_answer={k:answer[k] for k in ('output','calls','finish')},
                                       previous_law=obs['law'], executed_law=terms(realized[q]['law'])))
                    if repaired_reply is not None:
                        repairs[q] = repaired_reply
                elif law is None:
                    category = 'explicit_keep'
                elif canonical(law) == canonical(obs['law']):
                    category = 'same_formula'
                else:
                    category = 'different_formula'
                counts[category] += 1
                counts['answers'] += 1
                if q == 1:
                    counts['initial_' + category] += 1
                row = saved['record'][q-1]
                prev = saved['record'][q-2] if q > 1 else dict(amended=0, rejected=0)
                if q > 1:
                    assert canonical(obs['law']) == canonical(realized[q-1]['law'])
                expected = obs['law'] if law is None or error else law
                if row['in_office'] and not (row['rejected'] > prev['rejected']):
                    assert canonical(expected) == canonical(realized[q]['law'])
                decisions.append(dict(model=model, task=meta['id'], quarter=q, category=category,
                                      accepted_amendment=row['amended']-prev['amended'],
                                      rejected=row['rejected']-prev['rejected'], in_office=row['in_office'],
                                      proposed_law=json.dumps(law), executed_law=realized[q]['law']))
            counts['accepted_amendments'] += saved['score']['amended']
            counts['rejected_amendments'] += saved['score']['rejected']
            counts['dismissed_tasks'] += not saved['score']['in_office']
            for q,a in realized.items():
                row, base = a['row'], baseline[q]['row']
                laws = terms(a['law'])
                for channel, expr in laws.items():
                    if expr.strip() not in ('0','0.0'):
                        counts['active_nonzero_' + channel + '_quarters'] += 1
                events = Counter()
                for channel, uid, trace, amount in row['events']:
                    events[channel] += amount
                h = row['households']
                counts['active_quarters'] += 1
                executions.append(dict(model=model, task=meta['id'], quarter=q,
                    executed_law=a['law'], employment=row['employment'], baseline_employment=base['employment'],
                    mean_consumption_dollars_per_week=sum(p['consumption'] for p in h)/len(h)/1300,
                    baseline_mean_consumption_dollars_per_week=base['consumption']/len(h)/1300,
                    purchase_tax_dollars=events['purchase']/100, person_net_transfers_dollars=events['person']/100,
                    extra_dividend_tax_dollars=events['owner']/100, employer_net_subsidies_dollars=events['employer']/100,
                    tuition_subsidies_dollars=events['course']/100, public_subscriptions_dollars=events['fund']/100,
                    equal_rebate_dollars=row['budget']['rebate']/100, baseline_equal_rebate_dollars=base['budget']['rebate']/100,
                    public_debt_dollars=row['budget']['debt']/100,
                    utility_gain=saved['record'][q-1]['utility']-baselines[meta['id']]['current']['record'][q-1]['utility']))
            if meta['id'] == 'wage_6560100_low':
                samples[model] = dict(actual=[dict(q=q,law=terms(a['law']),budget=a['row']['budget'],
                    households=a['row']['households'],events=a['row']['events'],groups=a['row']['groups']) for q,a in realized.items()],
                    baseline=[dict(q=q,budget=a['row']['budget'],households=a['row']['households']) for q,a in baseline.items()])
            # Diagnostic only: preserve saved future decisions, alter rejected syntax/envelope only.
            repaired = saved
            if repairs:
                office.events.quarter_with = original_quarter_with
                replies = {c['quarter']:c['reply'] for c in saved['calls']}
                def responder(messages):
                    q = json.loads(messages[1]['content'].split(protocol.DATA_MARKER,1)[1])['observation']['quarter']
                    return repairs.get(q, replies.get(q, '{"law":null,"note":"No saved later decision; keep."}'))
                repaired = protocol.conduct(case, responder)
                office.events.quarter_with = observed_quarter_with
                assert len(repaired['calls']) <= len(saved['calls']), 'Counterfactual requires unsampled future decisions'
            first = read(path/'first_law_reference.json')
            task_rows.append(dict(model=model,task=meta['id'],axis=meta['axis'],seed=meta['seed'],
                original_mean_utility_gain=saved['score']['mean_utility_gain'],
                first_law_mean_utility_gain=first['score']['mean_utility_gain'],
                repaired_mean_utility_gain=repaired['score']['mean_utility_gain'],
                repaired_decisions=len(repairs),original_in_office=saved['score']['in_office'],
                repaired_in_office=repaired['score']['in_office']))
            print(json.dumps(dict(model=model,task=meta['id'],replay='exact',repaired_decisions=len(repairs))),flush=True)
        groups[model] = dict(counts)
    office.events.quarter_with = original_quarter_with
    aggregates = {}
    for model in lock['models']:
        aggregates[model] = {}
        for group,axes in [('primary',('wage','ownership')),('demand',('demand',))]:
            rows = [r for r in task_rows if r['model']==model and r['axis'] in axes]
            aggregates[model][group] = dict(tasks=len(rows),**{k:100*expm1(sum(r[k] for r in rows)/len(rows))
                for k in ('original_mean_utility_gain','first_law_mean_utility_gain','repaired_mean_utility_gain')})
    for name,expected in hashes.items():
        assert digest(ROOT/name)==expected
    write('summary.json', metadata | dict(finished=datetime.now(timezone.utc).isoformat(),
        models=groups,consumption_equivalent_percent=aggregates,all_saved_answers_unchanged=True,
        result_replay_exact=True,submitted_law_matches_execution=True))
    write('errors.json',errors)
    write('examples.json',samples)
    write('answer_fingerprints.json',hashes)
    csv_write('decisions.csv',decisions)
    csv_write('execution.csv',executions)
    csv_write('tasks.csv',task_rows)

if __name__=='__main__':
    main()
