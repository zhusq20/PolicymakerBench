"""Post-hoc, offline-only checks of fixed-policy mechanisms and Gemini fences.

Declared after initial pilot outcomes; not a preregistered new model condition.
No new model answers, policy edits, or changes to original scores.
"""
import gzip
import json
import statistics

from governor_events_v2.protocol import decode
from governor_us_10k.office import govern
from governor_us_10k.scenarios import scenario
from .run import read, write, now
from .validity_pilot import DEFAULT_OUT, verify_design, metrics


def unfence(text):
    stripped=text.strip()
    if stripped.startswith('```') and stripped.endswith('```'):
        return '\n'.join(stripped.splitlines()[1:-1])
    return text


def main(out=DEFAULT_OUT):
    d=verify_design(out)
    write(out/'followup_design.json',dict(at=now(),post_hoc=True,paid_calls=0,
        comparisons=['selected fixed policy versus keep, existing saved trajectories',
                     'Gemini six existing policy schedules, remove outer Markdown fences only'],
        limitations='Policies after an altered outcome are fixed saved answers, not new model decisions. No formula, missing field, or economic parameter is repaired.'))
    selected=read(out/'fixed_selection.json')['policy']
    results=[]
    formats=[]
    for task in d['tasks']:
        folder=out/'offline'/'diagnostic'/task['id']
        def load(name):
            with gzip.open(folder/name/'result.json.gz','rt') as stream: return json.load(stream)
        base,fixed=load('keep'),load(selected)
        fields=('employment','mean_weekly_real_consumption','net_output_dollars','machine_jobs','price_index')
        result=dict(task=task['id'],policy=selected,
            max_absolute_quarter_difference={k:max(abs(x[k]-y[k]) for x,y in zip(base['rows'],fixed['rows'],strict=True)) for k in fields},
            fixed_income_group_consumption_changes_percent=[])
        for i in range(10):
            a=statistics.mean(r['groups'][i]['mean_weekly_real_consumption'] for r in base['rows'])
            b=statistics.mean(r['groups'][i]['mean_weekly_real_consumption'] for r in fixed['rows'])
            result['fixed_income_group_consumption_changes_percent'].append(100*(b/a-1))
        results.append(result)
        case=scenario(task['seed'],task['future'])
        for arm in d['arms']:
            original=read(out/'runs'/'gemini'/arm/task['id']/'result.json')
            replies=[c['reply'] for c in original['calls']]
            assert len(replies)==40, 'Cannot invent a missing subsequent answer'
            raw=govern(case,lambda obs:decode(replies[obs['quarter']-1]))
            assert raw['rows']==original['rows'] and raw['decisions']==original['decisions']
            adjusted=govern(case,lambda obs:decode(unfence(replies[obs['quarter']-1])))
            formats.append(dict(model='gemini',arm=arm,task=task['id'],
                fenced_answers=sum(unfence(x)!=x for x in replies),
                original=metrics(raw,base,case),outer_fences_removed=metrics(adjusted,base,case),
                raw_answer_schedule_reproduces_original=True))
    write(out/'fixed_mechanism.json',results)
    write(out/'format_followup.json',formats)
    verify_design(out)
    print(json.dumps(dict(fixed_mechanisms=results,format_followup=formats),ensure_ascii=False,indent=2))


if __name__=='__main__': main()
