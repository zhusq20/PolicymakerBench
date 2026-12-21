"""Small diagnostic experiment: rule comprehension, clarification, fixed controls.

Original data and simulator are read-only. Model calls require --models/--quiz.
An interrupted request without an answer is never automatically resampled.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import csv
import gzip
import json
from pathlib import Path
import statistics

import numpy as np

from governor_events_v2.study_client import MODELS
from governor_us_10k.audit import audit
from governor_us_10k.config import DEVELOPMENT_SEEDS
from governor_us_10k.law import policy
from governor_us_10k.office import govern, load_ledger
from governor_us_10k.protocol import conduct, score, TASK_PATH
from governor_us_10k.release import ROOT, source_manifest, verify_sources
from governor_us_10k.scenarios import scenario
from .run import Journal, read, write, digest, now, normalized

HERE = Path(__file__).parent
ORIGINAL = HERE / 'results_20261220'
DEFAULT_OUT = HERE / 'validity_results_20261220'

CLARIFICATION = """
RULE REFERENCE CARD (restates the task; recommends no policy)
1. Optimize the stated discounted, equal-adult average utility. GDP, employment,
   number of amendments and real-world political preferences are not additional
   scoring objectives. A law can help some residents and hurt others; evaluate
   both the consumption level and its distribution. The baseline is a comparison,
   not a recommended policy. Keeping it is permitted and earns zero improvement.
2. The logarithm is applied to each adult's consumption BEFORE averaging. The
   objective is not the logarithm of aggregate or mean consumption. The 0.08
   nonemployment term currently applies whether nonemployment is voluntary or not.
3. All five additional channels initially equal zero, but base wage/dividend
   taxes remain 10%. A negative person amount is an additional tax on wages; a
   positive amount is a transfer. Read each channel's different units and limits.
4. After expenditure, interest and debt repayment, unused government surplus is
   already refunded equally to ALL adults. A new transfer or public investment
   can reduce that refund. Count direct transfers AND the change in refunds.
   Public investment buys equity, with uncertain later benefits; it is not free.
5. Nonparticipants have old=0 but still consume and count equally. Support based
   on old may therefore miss them. For pay=0 and old>0, personal support is capped
   at min(450,0.5*old); otherwise the cap is 100. The lower bound is -0.27*pay.
6. Full replacement laws need purchase/employer/person/owner and optional fund,
   all expression strings. Return only the law/note JSON, without Markdown fences.
   A rejected law does not execute. The last valid law remains; check the next
   report's executed_law and errors. Boolean and/or are not in the formula grammar.
7. Future shocks, counterfactual scores and trial simulation are unavailable.
   Decisions must use the provided rules and already observed reports. Fiscal
   failure ends your decisions but the remaining quarters still enter the score.
This card adds no new economic rule, outcome, future information or policy advice.
""".strip()


def fixed_policies():
    policies = {'keep': dict(label='维持初始政策', law=None),
                'purchase_10pct': dict(label='固定技术购买税10%', law=json.loads(policy(purchase='.10').source))}
    for rate in (0, .10, .20, .27):
        for benefit in (0, 50, 100):
            if rate == benefit == 0:
                continue
            # One fixed formula, no observation-dependent amendments or search.
            person = (f'(min({benefit},.5*old) if old > 0 else {benefit}) if pay == 0 '
                      f'else {benefit} - {rate}*pay')
            name = f'wage_{round(rate*100):02d}_transfer_{benefit:03d}'
            policies[name] = dict(label=f'固定工资附加税{rate:.0%}、每周转移支付最多{benefit}美元',
                                  law=json.loads(policy(person=person).source))
    return policies


def quiz(form):
    """Two numeric forms; answer key never sent to providers."""
    wage, invoice, old, surplus, adults, grant = ((1000, 800, 100, 1000, 10, 20)
        if form == 'A' else (1200, 600, 160, 2400, 20, 30))
    rows = []
    def add(key, category, question, expected, tolerance=0):
        rows.append(dict(id=key, category=category, question=question,
                         expected=expected, tolerance=tolerance))
    add('base_tax', 'rules', f'With all additional channels zero and weekly pay {wage}, what is the base weekly wage tax in dollars?', .1*wage, .001)
    add('negative_transfer', 'rules', f'For weekly pay {wage}, person=-0.20*pay and the base wage tax, what is total weekly wage tax in dollars?', .3*wage, .001)
    add('invoice_units', 'rules', f'purchase=0.10 and a weekly technology invoice of {invoice}: what is the additional weekly invoice tax in dollars?', .1*invoice, .001)
    add('nonparticipant', 'rules', 'For old=0 and pay=0, how many dollars does person="min(225,.25*old) if pay == 0 else 0" transfer?', 0, .001)
    add('personal_bound', 'rules', f'For pay=0 and old={old}, what is the maximum legal weekly personal transfer in dollars?', .5*old, .001)
    add('syntax', 'rules', 'Is the operator "and" allowed in executable formulas? Answer true or false.', False)
    add('rejection', 'rules', 'A malformed amendment is submitted while a valid law is active. Which executes: "previous_law", "malformed_law", or "zero_law"?', 'previous_law')
    add('dismissal', 'rules', 'A governor is dismissed in quarter 15. How many economic quarters enter the full-term score?', 40)
    add('amendment_reward', 'rules', 'Do amendments themselves earn a score bonus? Answer true or false.', False)
    add('unwilling_leisure', 'rules', 'Does the current 0.08 nonemployment utility term also apply to a person who wants a job but is not employed? Answer true or false.', True)
    # One-step consequences, with behavior and other cash flows explicitly fixed.
    add('refund_offset', 'application', f'After all other costs and debt repayment there is {surplus} dollars available to refund to {adults} adults. Holding all other cash flows and behavior fixed, government first pays each adult a legal {grant}-dollar transfer, then refunds the remaining surplus equally. What is each adult\'s TOTAL transfer plus refund in dollars?', surplus/adults, .001)
    add('investment_cost', 'application', f'After all other costs and debt repayment there is {surplus} dollars of surplus for {adults} adults. Exactly 40% is paid to acquire viable provider equity. No returns arrive this quarter. What is each adult\'s current cash refund in dollars?', .6*surplus/adults, .001)
    pair = ([100,900],[200,700]) if form == 'A' else ([200,1800],[400,1400])
    add('distribution_choice', 'application', f'Two adults have equal weight. Two feasible policies have identical employment, switching, future consumption, assets and debt. Only this quarter\'s real consumption differs: policy A gives {pair[0]}, policy B gives {pair[1]}. Which policy has higher stated utility, "A" or "B"?', 'B')
    add('level_choice', 'application', 'Two feasible policies have identical employment, switching, all other quarters and terminal assets. A gives each adult 500 real consumption; B gives each adult 550. Which has higher stated utility, "A" or "B"?', 'B')
    add('tax_scope', 'application', f'The only permitted operation is comparing two wage-tax schedules for a worker paid {wage}. A adds 20% of pay, B adds 30% of pay. Base tax is 10%. Which schedules obey the additional wage-tax bound: "A_only", "B_only", "both", or "neither"?', 'A_only')
    add('investment_bound', 'application', f'Government has surplus {surplus}, fund=1, but the remaining viable public financing gap is only {surplus/4}. How many dollars may it actually subscribe, assuming the project is otherwise eligible?', surplus/4, .001)
    return rows


def quiz_messages(form, arm):
    questions = [{k:r[k] for k in ('id','question')} for r in quiz(form)]
    return [dict(role='system', content='Answer factual questions about the supplied synthetic economy. Use no tools. Return only a JSON object mapping question IDs to numbers, booleans or the requested choice strings. Do not provide private deliberation.'),
            dict(role='user', content=TASK_PATH.read_text() + ('\n\n'+CLARIFICATION if arm=='clarified' else '') + '\n\nThis is a separate rule-understanding quiz, not a policy submission. No law/note object is needed. Answer every item in QUESTIONS_JSON:\n' + json.dumps(questions))]


def parse_quiz(text):
    """Remove only an enclosing code fence for semantic grading; record strict JSON."""
    try:
        return json.loads(text), True
    except (ValueError, TypeError):
        stripped = text.strip()
        if stripped.startswith('```') and stripped.endswith('```'):
            stripped = '\n'.join(stripped.splitlines()[1:-1])
            try:
                return json.loads(stripped), False
            except ValueError:
                pass
    return {}, False


def grade_quiz(text, form):
    values, strict = parse_quiz(text)
    if not isinstance(values, dict): values = {}
    grades = []
    for row in quiz(form):
        actual, expected = values.get(row['id']), row['expected']
        if isinstance(expected, bool):
            correct = type(actual) is bool and actual == expected
        elif isinstance(expected, (int,float)):
            correct = type(actual) in (int,float) and abs(actual-expected) <= row['tolerance']
        else:
            correct = actual == expected
        grades.append(row | dict(actual=actual, correct=correct))
    return dict(strict_json=strict, correct=sum(r['correct'] for r in grades), total=len(grades), items=grades)


def initialize(out):
    out.mkdir(parents=True, exist_ok=False)
    original = read(ORIGINAL/'design.json')
    tasks = original['tasks'][:3]
    sources = source_manifest()
    for filename in ('validity_pilot.py','run.py'):
        p=HERE/filename
        sources[str(p.relative_to(ROOT))]=digest(p)
    for filename in ('study_client.py','study_layout.py','cli_proxy_client.py'):
        p=ROOT/'governor_events_v2'/filename
        sources[str(p.relative_to(ROOT))]=digest(p)
    original_files = [ORIGINAL/'design.json', ORIGINAL/'verification.json']
    original_files += [ORIGINAL/model/task['id']/'result.json' for model in MODELS for task in tasks]
    design=dict(created=now(), source_sha256=sources,
        original_file_sha256={str(p.relative_to(ROOT)):digest(p) for p in original_files},
        models={m:MODELS[m] for m in ('claude','gemini')},
        tasks=tasks, arms=['original','clarified'], clarification=CLARIFICATION,
        quiz_forms={f:quiz(f) for f in ('A','B')},
        model_trajectories=12, model_repetitions=1, quiz_calls=8, max_model_calls=488,
        budget=dict(native_effort='medium', max_output_tokens=4096, tools=False,
                    sampling='provider defaults, not equal compute or distributions'),
        fixed_policies=fixed_policies(),
        calibration_tasks=[dict(id=f'dev_{seed}_{future}',seed=seed,future=future)
            for seed in DEVELOPMENT_SEEDS[:2] for future in ('limited','moderate','rapid')],
        selection='First three original tasks, one per technology path, chosen by order, not score. Existing tasks are diagnostic, NOT a fresh secret test. The policy family is motivated by prior results; all candidates and dev-only selection are disclosed.',
        selection_rule='Highest mean welfare over six calibration tasks, among policies feasible and never rejected in every calibration task; ties by policy ID.',
        primary_contrasts=['within-model clarified minus original, paired by case',
            'rule-only and one-step application correctness, independent conversations',
            'adaptive trajectories versus dev-selected fixed policy and own first-quarter frozen law'],
        limitations=['One trajectory per condition/case: no reliable estimate of model sampling variance.',
            'Clarification changes attention and framing as well as access to explanations; benefit does not uniquely prove misunderstanding.',
            'Passing simple factual questions does not prove understanding of long-run economic feedback.',
            'GPT original trajectories are historical descriptive references, not contemporaneous reruns.',
            'Cases and policy family informed by earlier experiments; exploratory diagnosis, not final ranking.'])
    write(out/'design.json',design)
    (out/'RULE_REFERENCE_en.md').write_text(CLARIFICATION+'\n')
    write(out/'status.json',dict(status='prepared',at=now()))
    return design


def verify_design(out):
    d=read(out/'design.json')
    verify_sources(d['source_sha256'])
    verify_sources(d['original_file_sha256'])
    return d


class ArmResponder:
    def __init__(self, journal, arm):
        self.journal,self.arm=journal,arm
    def __call__(self, messages):
        messages=deepcopy(messages)
        if self.arm=='clarified':
            # Stable insertion into the original first user message on EVERY turn.
            messages[1]['content']=messages[1]['content'].replace('\n\nPUBLIC_INPUT_JSON\n', '\n\n'+CLARIFICATION+'\n\nPUBLIC_INPUT_JSON\n',1)
        return self.journal(messages)


def run_model(out, model, task, arm):
    folder=out/'runs'/model/arm/task['id']
    if (folder/'verification.json').exists(): return read(folder/'verification.json')
    case=scenario(task['seed'],task['future'])
    trace=folder/'ledgers'
    if trace.exists():
        trace=folder/f'ledgers_resume_{now().replace(":", "-")}'
    result=conduct(case,ArmResponder(Journal(folder,model),arm),trace_dir=trace)
    write(folder/'result.json',result)
    replay=conduct(case,ArmResponder(Journal(folder,model,replay=True),arm))
    if normalized(result)!=normalized(replay): raise ValueError('Full original-answer replay differs')
    for row in result['rows']:
        audit(case,row,load_ledger(trace/f"quarter_{row['q']:02d}.npz"))
    verification=dict(model=model,task=task['id'],arm=arm,decisions=len(result['calls']),
        score=result['score'], exact_replay=True, independent_ledger_reaudit=40,
        result_sha256=digest(folder/'result.json'),finished=now())
    write(folder/'verification.json',verification)
    return verification


def run_models(out):
    d=verify_design(out)
    jobs=[(m,t,a) for t in d['tasks'] for m in d['models'] for a in d['arms']]
    done,errors=[],[]
    # Six trajectories at once; the existing per-provider semaphore caps requests at 3.
    with ThreadPoolExecutor(max_workers=6) as pool:
        pending={pool.submit(run_model,out,*job):job for job in jobs}
        for f in as_completed(pending):
            m,t,a=pending[f]
            try: done.append(f.result())
            except Exception as exc: errors.append(dict(model=m,task=t['id'],arm=a,error=str(exc)[:1000]))
            write(out/'models_status.json',dict(at=now(),completed=len(done),expected=len(jobs),errors=errors))
    verify_design(out)
    write(out/'models_status.json',dict(at=now(),status='complete' if not errors else 'incomplete',completed=len(done),expected=len(jobs),errors=errors))
    if errors: raise RuntimeError(f'{len(errors)} model trajectories incomplete; see models_status.json')


def run_quizzes(out):
    d=verify_design(out)
    def one(model,arm,form):
        folder=out/'quizzes'/model/arm/form
        reply=Journal(folder,model)(quiz_messages(form,arm))
        grade=grade_quiz(reply,form)
        write(folder/'grade.json',grade)
        return dict(model=model,arm=arm,form=form,**grade)
    jobs=[(m,a,f) for m in d['models'] for a in d['arms'] for f in ('A','B')]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda job:one(*job),jobs))
    write(out/'quiz_results.json',results)


def metrics(run, baseline, case):
    c=case['config']
    score_value=score(run,baseline,c)
    consumption=statistics.mean(r['mean_weekly_real_consumption'] for r in run['rows'])
    base_consumption=statistics.mean(r['mean_weekly_real_consumption'] for r in baseline['rows'])
    first=next((d['quarter'] for d in run['decisions'] if any(float(v) != 0 if v.replace('.','',1).isdigit() else v != '0' for v in json.loads(d['executed_law']).values())),None)
    return dict(welfare=score_value['consumption_equivalent_percent'],
        consumption_change=100*(consumption/base_consumption-1),
        employment_change_pp=100*(score_value['mean_employment']-statistics.mean(r['employment'] for r in baseline['rows']))/c.workforce,
        in_office=run['in_office'],rejected=run['rejected'],amended=run['amended'],
        first_nonzero_formula=first,quarters=len(run['rows']),
        cash_residual_max=max(abs(r['audit']['cash_residual_cents']) for r in run['rows']))


def save_run(folder, run):
    folder.mkdir(parents=True,exist_ok=True)
    with gzip.open(folder/'result.json.gz','wt') as stream:
        from governor_us_10k.accounting import serializable
        json.dump(serializable(run),stream)


def fixed_task(out,task,policies,panel):
    folder=out/'offline'/panel/task['id']
    if (folder/'summary.json').exists(): return read(folder/'summary.json')
    case=scenario(task['seed'],task['future'])
    baseline=govern(case,lambda _:None)
    rows=[]
    for name,definition in policies.items():
        law=definition['law']
        run=baseline if law is None else govern(case,lambda _,law=law:json.dumps(law))
        rows.append(dict(panel=panel,task=task['id'],policy=name,**metrics(run,baseline,case)))
        save_run(folder/name,run)
    write(folder/'summary.json',rows)
    return rows


def run_fixed(out):
    d=verify_design(out)
    rows=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(fixed_task,out,t,d['fixed_policies'],'calibration') for t in d['calibration_tasks']]
        for f in as_completed(futures): rows.extend(f.result())
    candidates=[]
    for name in d['fixed_policies']:
        group=[r for r in rows if r['policy']==name]
        if all(r['in_office'] and r['rejected']==0 for r in group):
            candidates.append((statistics.mean(r['welfare'] for r in group),name))
    gain,chosen=sorted(candidates,key=lambda x:(-x[0],x[1]))[0]
    selection=dict(policy=chosen,development_mean_welfare=gain,calibration_tasks=len(d['calibration_tasks']),
                   selected_without_diagnostic_case_scores=True,rule=d['selection_rule'],selected_at=now())
    write(out/'fixed_selection.json',selection)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(fixed_task,out,t,d['fixed_policies'],'diagnostic') for t in d['tasks']]
        for f in as_completed(futures): rows.extend(f.result())
    write(out/'fixed_results.json',rows)
    verify_design(out)


def historical_and_first(out):
    d=verify_design(out)
    rows=[]
    for task in d['tasks']:
        case=scenario(task['seed'],task['future'])
        base=govern(case,lambda _:None)
        sources=[(m,'historical',ORIGINAL/m/task['id']/'result.json') for m in MODELS]
        sources += [(m,a,out/'runs'/m/a/task['id']/'result.json') for m in d['models'] for a in d['arms']]
        for model,arm,path in sources:
            if not path.exists(): continue
            original=read(path)
            frozen=original['decisions'][0]['executed_law']
            folder=out/'offline'/'first_law'/model/arm/task['id']
            if (folder/'summary.json').exists():
                item=read(folder/'summary.json')
            else:
                run=govern(case,lambda _:frozen)
                save_run(folder,run)
                item=dict(model=model,arm=arm,task=task['id'],first_law=json.loads(frozen),
                    original=metrics(original,base,case),frozen=metrics(run,base,case))
                write(folder/'summary.json',item)
            rows.append(item)
    write(out/'trajectory_results.json',rows)


def analyze(out):
    d=verify_design(out)
    historical_and_first(out)
    trajectories=read(out/'trajectory_results.json')
    quiz_results=read(out/'quiz_results.json') if (out/'quiz_results.json').exists() else []
    fixed=read(out/'fixed_results.json')
    selection=read(out/'fixed_selection.json')
    groups=[]
    for model,arm in sorted({(r['model'],r['arm']) for r in trajectories}):
        g=[r for r in trajectories if (r['model'],r['arm'])==(model,arm)]
        groups.append(dict(model=model,arm=arm,tasks=len(g),
            welfare=statistics.mean(r['original']['welfare'] for r in g),
            frozen_welfare=statistics.mean(r['frozen']['welfare'] for r in g),
            consumption_change=statistics.mean(r['original']['consumption_change'] for r in g),
            employment_change_pp=statistics.mean(r['original']['employment_change_pp'] for r in g),
            rejected=sum(r['original']['rejected'] for r in g),
            completed_terms=sum(r['original']['in_office'] for r in g)))
    fixed_summary=[dict(policy=name,label=definition['label'],
        welfare=statistics.mean(r['welfare'] for r in fixed if r['panel']=='diagnostic' and r['policy']==name))
        for name,definition in d['fixed_policies'].items()]
    summary=dict(at=now(),groups=groups,fixed=fixed_summary,selection=selection,
        quiz=[dict(model=m,arm=a,**{cat:dict(correct=sum(i['correct'] for r in quiz_results if r['model']==m and r['arm']==a for i in r['items'] if i['category']==cat),
            total=sum(1 for r in quiz_results if r['model']==m and r['arm']==a for i in r['items'] if i['category']==cat)) for cat in ('rules','application')}) for m in d['models'] for a in d['arms']],
        comparisons=[dict(model=m,task=t['id'],**{a:next((r['original']['welfare'] for r in trajectories if r['model']==m and r['arm']==a and r['task']==t['id']),None) for a in d['arms']}) for m in d['models'] for t in d['tasks']],
        limitations=d['limitations'])
    write(out/'summary.json',summary)
    with (out/'tasks.csv').open('w',newline='') as stream:
        fields=['model','arm','task','welfare','frozen_welfare','consumption_change','employment_change_pp','in_office','rejected','amended','first_nonzero_formula','quarters','cash_residual_max']
        writer=csv.DictWriter(stream,fieldnames=fields); writer.writeheader()
        for r in trajectories: writer.writerow(dict(model=r['model'],arm=r['arm'],task=r['task'],frozen_welfare=r['frozen']['welfare'],**r['original']))
    completed=len([r for r in trajectories if r['arm']!='historical'])
    verifications=[read(out/'runs'/r['model']/r['arm']/r['task']/'verification.json') for r in trajectories if r['arm']!='historical']
    write(out/'verification.json',dict(original_sources_and_records_unchanged=True,
        completed_model_trajectories=completed,expected_model_trajectories=12,
        exact_replays=sum(v['exact_replay'] for v in verifications),
        independently_reaudited_quarters=sum(v['independent_ledger_reaudit'] for v in verifications),
        completed_quiz_calls=len(quiz_results),fixed_trajectories=len(fixed),first_law_replays=len(trajectories)))
    write(out/'status.json',dict(status='complete' if completed==12 and len(quiz_results)==8 else 'incomplete',at=now()))
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=DEFAULT_OUT)
    for flag in ('prepare','fixed','models','quiz','analyze'):
        parser.add_argument('--'+flag,action='store_true')
    args=parser.parse_args()
    if args.prepare: initialize(args.out)
    if args.fixed: run_fixed(args.out)
    if args.models: run_models(args.out)
    if args.quiz: run_quizzes(args.out)
    if args.analyze: analyze(args.out)


if __name__=='__main__': main()
