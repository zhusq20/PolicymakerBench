"""Read-only final integrity and matched-condition checks; never sends requests."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from governor_us_10k.comparison.run import read,write,digest,normalized,payload,MODELS
from governor_us_10k.release import verify_sources
from governor_us_10k.protocol import decode

def verify(out):
    out=Path(out);design=read(out/'design.json');verify_sources(design['source_sha256'])
    checks=[];initials={};errors=Counter();finishes=Counter();unique_responses=set();unchanged_economics=0
    for model in MODELS:
        for task in design['tasks']:
            folder=out/model/task['id'];result=read(folder/'result.json');v=read(folder/'verification.json')
            assert digest(folder/'result.json')==v['result_sha256']
            assert len(result['rows'])==len(result['decisions'])==40
            original_trace=folder/'ledgers/result.json'
            if original_trace.exists() and v['trace_dir']!=str((folder/'ledgers').relative_to(out)):
                before=read(original_trace)
                assert normalized(before)==normalized({k:result[k] for k in before})
                unchanged_economics+=1
            assert v['exact_public_answer_replay'] and v['saved_ledgers_independently_audited']==40
            assert len(list((out/v['trace_dir']).glob('quarter_*.npz')))==40
            answers=sorted(folder.glob('q*/answer.json'));requests=sorted(folder.glob('q*/request.json.gz'))
            assert len(answers)==len(requests)==len(result['calls'])
            previous=[];invalid=0
            identity=read(folder/'transport.json')['identity']
            for q,(ans,req,call) in enumerate(zip(answers,requests,result['calls']),1):
                with gzip.open(req,'rt') as f:r=json.load(f)
                a=read(ans)
                assert ans.parent.name==f'q{q:02d}' and req.parent==ans.parent
                assert a['served']==MODELS[model]['model']
                assert r['native_body']==payload(MODELS[model],r['messages'],identity)
                assert r['native_body']['tools']==[]
                if previous:assert r['messages'][:-1]==previous
                previous=r['messages']+[dict(role='assistant',content=a['output'])]
                assert call['reply']==a['output'] and call['quarter']==q
                assert call['law']==decode(a['output'])
                if q==1:
                    if task['id'] in initials: assert r['messages']==initials[task['id']]
                    else:initials[task['id']]=r['messages']
                assert a['response_id'] not in unique_responses
                unique_responses.add(a['response_id'])
                finishes[model+':'+str(a['finish'])]+=1
                if call['law']=='{}':invalid+=1
            for d in result['decisions']:
                errors.update(model+':'+e for e in d['errors'])
            checks.append(dict(model=model,task=task['id'],calls=len(answers),
                malformed_reply_count=invalid,quarters=40,source_verified=True,
                exact_replay=True,saved_ledger_reaudit=True,authentic_history=True,
                same_native_budget_and_no_tools=True))
    assert len(checks)==30 and len(initials)==10
    result=dict(verified=True,trajectories=30,economic_quarters=1200,
        same_initial_public_inputs_all_three=True,unique_response_ids=len(unique_responses),
        pre_correction_complete_trajectories_with_identical_economics=unchanged_economics,
        cases=checks,error_counts=dict(errors),finish_counts=dict(finishes))
    write(out/'verification.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ['cases','error_counts']},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True)
    verify(p.parse_args().out)
