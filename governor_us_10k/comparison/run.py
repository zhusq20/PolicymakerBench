"""Matched ten-case experiment with durable public-answer journals and ledger replay."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import threading
import time
import uuid

from governor_events_v2.study_client import MODELS, native_send
from governor_events_v2.study_layout import claude_fragment, antigravity_fragment
from governor_us_10k.accounting import serializable
from governor_us_10k.protocol import conduct
from governor_us_10k.release import ROOT, verify_sources
from governor_us_10k.scenarios import scenario
from governor_us_10k.office import govern, load_ledger
from governor_us_10k.audit import audit

HERE = Path(__file__).parent
LIMITS = {key: threading.Semaphore(3) for key in MODELS}

def now():
    return datetime.now(timezone.utc).isoformat()

def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(serializable(value), ensure_ascii=False, indent=2))
    temp.replace(path)

def read(path):
    return json.loads(Path(path).read_text())

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def payload(config, messages, identity):
    provider = config['provider']
    if provider == 'codex':
        return dict(model=config['model'], instructions=messages[0]['content'],
            input=[dict(role=m['role'], content=[dict(type='output_text' if m['role']=='assistant' else 'input_text', text=m['content'])]) for m in messages[1:]],
            reasoning={'effort':'medium'}, max_output_tokens=4096, tools=[], store=False,
            stream=False, prompt_cache_key=identity)
    if provider == 'claude':
        body = claude_fragment(messages)
        body.update(model=config['model'], max_tokens=4096, tools=[], stream=False,
                    thinking={'type':'adaptive'}, output_config={'effort':'medium'},
                    prompt_cache_options={'mode':'explicit'})
        return body
    body = antigravity_fragment(messages)
    body.update(tools=[], generationConfig=dict(maxOutputTokens=4096,
        thinkingConfig=dict(includeThoughts=False, thinkingLevel='MEDIUM')))
    return body

class Journal:
    def __init__(self, folder, model, replay=False):
        self.folder, self.model, self.replay = Path(folder), model, replay
        self.config, self.q = MODELS[model], 0
        p = self.folder / 'transport.json'
        if not p.exists():
            if replay: raise ValueError('Missing transport')
            write(p, dict(identity=str(uuid.uuid4()), config=self.config))
        saved = read(p)
        if saved['config'] != self.config: raise ValueError('Config changed')
        self.identity = saved['identity']

    def __call__(self, messages):
        self.q += 1
        folder = self.folder / f'q{self.q:02d}'
        body = payload(self.config, messages, self.identity)
        expected = dict(config=self.config, messages=messages, native_body=body,
                        session='us10k-' + self.identity)
        inp, ans = folder / 'request.json.gz', folder / 'answer.json'
        if inp.exists():
            with gzip.open(inp, 'rt') as f: previous = json.load(f)
            if previous != expected: raise ValueError('Saved request changed')
        if ans.exists():
            if not inp.exists(): raise ValueError('Answer without request')
            answer = read(ans)
        elif self.replay or inp.exists():
            raise ValueError(f'Unanswered request at q{self.q}; requires transport review')
        else:
            folder.mkdir(parents=True, exist_ok=True)
            with gzip.open(inp, 'wt') as f: json.dump(expected, f, ensure_ascii=False)
            write(folder / 'started.json', dict(at=now()))
            try:
                with LIMITS[self.model]:
                    answer = native_send(self.config, body, expected['session'])
                write(ans, answer)
            except Exception as exc:
                write(folder / 'transport_error.json', dict(at=now(), type=type(exc).__name__, detail=str(exc)[:1000]))
                raise
        if answer['served'] != self.config['model']: raise ValueError('Served model changed')
        if not self.replay:
            write(self.folder / 'progress.json', dict(quarter=self.q, at=now(), finish=answer['finish']))
            print(json.dumps(dict(model=self.model, task=self.folder.name, quarter=self.q, finish=answer['finish'])), flush=True)
        return answer['output']

def normalized(result):
    return {k: v for k,v in serializable(result).items() if k != 'elapsed_seconds'}

def run_one(out, model, task, design):
    verify_sources(design['source_sha256'])
    folder = out / model / task['id']
    if (folder/'verification.json').exists(): return read(folder/'verification.json')
    case = scenario(task['seed'], task['future'])
    journal = Journal(folder, model)
    # A new trace directory is used if interrupted collection left partial ledgers.
    traces = folder / ('ledgers' if not (folder/'ledgers').exists() else 'ledgers_resume_' + uuid.uuid4().hex[:8])
    result = conduct(case, journal, trace_dir=traces,
        fixed_reference_law=json.dumps(design['fixed_reference']['law']))
    write(folder/'result.json', result)
    replay = conduct(case, Journal(folder, model, replay=True),
        fixed_reference_law=json.dumps(design['fixed_reference']['law']))
    if normalized(replay) != normalized(result): raise ValueError('Saved-answer replay mismatch')
    for row in result['rows']:
        audit(case, row, load_ledger(traces/f"quarter_{row['q']:02d}.npz"))
    verify_sources(design['source_sha256'])
    verification = dict(model=model, task=task['id'], completed=now(), exact_public_answer_replay=True,
        saved_ledgers_independently_audited=40, decisions=len(result['calls']),
        score=result['score'], trace_dir=str(traces.relative_to(out)),
        result_sha256=digest(folder/'result.json'))
    write(folder/'verification.json', verification)
    return verification

def initialize(out):
    out.mkdir(parents=True, exist_ok=False)
    release = read(HERE.parent/'formal_design.json')
    verify_sources(release['source_sha256'])
    tasks = [dict(id=f"case{i+1:02d}_{future}", seed=6581100+i, future=future)
             for i,future in enumerate(['limited','moderate','rapid']*3+['moderate'])]
    sources = dict(release['source_sha256'])
    for p in [Path(__file__), ROOT/'governor_events_v2/study_client.py', ROOT/'governor_events_v2/study_layout.py', ROOT/'governor_events_v2/cli_proxy_client.py']:
        sources[str(p.relative_to(ROOT))] = digest(p)
    design = dict(created=now(), source_sha256=sources, environment_release=release,
        models=MODELS, tasks=tasks, fixed_reference=read(HERE.parent/'fixed_reference.json'),
        common_conditions=dict(adults=10000, ordinary_firms=500, ai_providers=3,
            quarters=40, max_output_tokens=4096, tools='disabled',
            history='actual own public responses and past reports; independent conversation per case',
            sampling='temperature and top_p omitted for all providers; native defaults, not equal distributions',
            reasoning='medium native effort for each provider; not equal compute',
            interface='same text-only JSON law/note; no schema repair, tool calls, or simulations',
            rejection='all malformed/truncated/out-of-bounds sampled replies count; no resampling',
            failures='transport failure stops that case; never scored as policy failure',
            concurrency_per_provider=3, replicate_count=1),
        selection='First ten reserved seeds, rotating limited/moderate/rapid, with final moderate. Fixed before model calls; public development holdout, not secret test.',
        max_paid_calls=1200)
    write(out/'design.json', design)
    for task in tasks:
        case = scenario(task['seed'], task['future'])
        for name, law in [('standing',None),('fixed',json.dumps(design['fixed_reference']['law']))]:
            result = govern(case, lambda _, law=law: law)
            if not result['in_office'] or result['status']!='FEASIBLE': raise ValueError('Infeasible reference')
            write(out/'references'/task['id']/(name+'.json'), result)
    return design

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--prepare', action='store_true')
    args=parser.parse_args()
    design = read(args.out/'design.json') if (args.out/'design.json').exists() else initialize(args.out)
    verify_sources(design['source_sha256'])
    if args.prepare:
        print('Prepared',args.out,flush=True)
        return
    write(args.out/'status.json',dict(started=now(),status='running'))
    done, errors = [], []
    with ThreadPoolExecutor(max_workers=30) as pool:
        futures = {pool.submit(run_one,args.out,model,task,design):(model,task['id']) for task in design['tasks'] for model in MODELS}
        for future in as_completed(futures):
            model,task=futures[future]
            try: done.append(future.result())
            except Exception as exc:
                errors.append(dict(model=model,task=task,error=str(exc)[:1000]))
                print(json.dumps(errors[-1]),flush=True)
            write(args.out/'status.json',dict(updated=now(),status='running',completed=len(done),errors=errors))
    write(args.out/'status.json',dict(updated=now(),status='complete' if not errors else 'incomplete',completed=len(done),errors=errors))

if __name__=='__main__': main()
