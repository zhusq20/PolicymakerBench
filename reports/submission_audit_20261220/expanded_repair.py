"""Additional unambiguous envelope variants; leave broken formulas untouched."""
import json
from math import expm1
from collections import Counter
from audit import SOURCE, read, write, formal, protocol, Law, diagnose, terms

def recover(answer):
    error, kind, reply=diagnose(answer)
    if not error or reply is not None:
        return error,kind,reply
    calls=answer.get('calls',[])
    container=None
    if not calls:
        try:
            container=json.loads(answer['output'])
            calls=container['calls']
        except Exception:
            return error,kind,None
    if len(calls)!=1:
        return error,kind,None
    call=calls[0]
    name=call.get('name',call.get('recipient_name'))
    if name not in (None,'submit_policy','functions.submit_policy'):
        return error,kind,None
    obj=call.get('arguments',call.get('parameters'))
    try:
        obj=terms(obj)
        if set(obj)!={'law','note'}:
            return error,kind,None
        if obj['note'] is None and obj['law'] is None:
            obj=dict(obj,note='Diagnostic placeholder for missing non-executed note; keep law unchanged.')
        if not isinstance(obj['note'],str):
            return error,kind,None
        if obj['law'] is not None:
            Law(json.dumps(obj['law']))
        return error,'additional_envelope_only_repair',json.dumps(obj,separators=(',',':'))
    except Exception:
        return error,kind,None

lock=read(SOURCE/'lock.json')
rows=[];errors=[];counts={}
for model in lock['models']:
    counter=Counter()
    for meta in lock['tasks']:
        path=SOURCE/model/meta['id']
        result=read(path/'result.json')
        replies={c['quarter']:c['reply'] for c in result['calls']}
        repaired={}
        for q in replies:
            error,kind,reply=recover(read(path/f'q{q:02}'/'answer.json'))
            if error:
                counter[kind]+=1
                errors.append(dict(model=model,task=meta['id'],quarter=q,kind=kind,recovered=reply is not None))
                if reply is not None:
                    repaired[q]=reply
        actual=result
        if repaired:
            def respond(messages):
                q=json.loads(messages[1]['content'].split(protocol.DATA_MARKER,1)[1])['observation']['quarter']
                if q not in replies:
                    raise RuntimeError('Missing original future response in diagnostic')
                return repaired.get(q,replies[q])
            actual=protocol.conduct(formal.original.case_for(meta),respond)
        rows.append(dict(model=model,task=meta['id'],axis=meta['axis'],repairs=len(repaired),
            original=result['score']['mean_utility_gain'],repaired=actual['score']['mean_utility_gain']))
    counts[model]=dict(counter)
    print(model,dict(counter),flush=True)
aggregates={}
for model in lock['models']:
    aggregates[model]={}
    for group,axes in [('primary',('wage','ownership')),('demand',('demand',))]:
        selected=[r for r in rows if r['model']==model and r['axis'] in axes]
        aggregates[model][group]={k:100*expm1(sum(r[k] for r in selected)/len(selected)) for k in ('original','repaired')}
write('expanded_repair.json',dict(
    definition='Fixed future saved submissions. Recover mechanically identifiable tool arguments, ignore non-executed extra prose/missing note, rewrite and as nested conditionals; do not guess malformed formulas. Original results unchanged.',
    errors=errors,counts=counts,consumption_equivalent_percent=aggregates,rows=rows))
