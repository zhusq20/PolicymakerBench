"""Offline channel removal diagnostics using fixed saved future submissions."""
from audit import SOURCE, OUT, read, write, terms, protocol, formal, Law, Counter, expm1
from long_horizon.office import CARETAKER

def run_variant(model,meta,channel,only_quarter=None):
    saved=read(SOURCE/model/meta['id']/'result.json')
    by_q={c['quarter']:c for c in saved['calls']}
    counts=Counter()
    base=terms(CARETAKER)
    def responder(messages):
        q=read_observation(messages)['quarter']
        if q not in by_q:
            counts['unsampled_later_keep']+=1
            return '{"law":null,"note":"No saved later decision; keep diagnostic law."}'
        call=by_q[q]
        reply=call['reply']
        if only_quarter is not None and q!=only_quarter:
            return reply
        source=call['law']
        if source is None:
            if only_quarter is None:
                return reply
            source=read_observation(messages)['law']
        try:
            Law(source)
        except Exception:
            return reply  # Do not incidentally repair invalid proposals.
        law=terms(source)
        law[channel]=base[channel]
        import json
        obj=__import__('json').loads(reply)
        obj['law']=law
        return json.dumps(obj,separators=(',',':'))
    r=protocol.conduct(formal.original.case_for(meta),responder)
    return dict(model=model,task=meta['id'],channel=channel,only_quarter=only_quarter,
        original_mean_utility_gain=saved['score']['mean_utility_gain'],
        altered_mean_utility_gain=r['score']['mean_utility_gain'],
        identical_economic_record=saved['record']==r['record'],
        original_in_office=saved['score']['in_office'],altered_in_office=r['score']['in_office'],
        unsampled_later_keep=counts['unsampled_later_keep'])

def read_observation(messages):
    import json
    return json.loads(messages[1]['content'].split(protocol.DATA_MARKER,1)[1])['observation']

def main():
    lock=read(SOURCE/'lock.json')
    metas=[t for t in lock['tasks'] if t['axis'] in ('wage','ownership')]
    rows=[]
    for channel in ['purchase','person','employer','owner','fund']:
        for meta in metas:
            rows.append(run_variant('gpt',meta,channel))
        selected=[r for r in rows if r['channel']==channel]
        print(channel,100*expm1(sum(r['altered_mean_utility_gain'] for r in selected)/len(selected)),flush=True)
    example=next(t for t in metas if t['id']=='wage_6560100_low')
    neutral=run_variant('gemini',example,'person',only_quarter=15)
    write('mechanism_checks.json',dict(
        design='Post-hoc fixed saved policy schedules. Replace exactly one channel with current-law setting on each valid submitted law. Subsequent model responses are not regenerated. Effects are not additive and are not an estimate of how a model would adapt.',
        gpt_primary_tasks=32,
        original_consumption_equivalent_percent=100*expm1(sum(r['original_mean_utility_gain'] for r in rows[:32])/32),
        changed_consumption_equivalent_percent={c:100*expm1(sum(r['altered_mean_utility_gain'] for r in rows if r['channel']==c)/32) for c in ['purchase','person','employer','owner','fund']},
        gemini_q15_transfer_removal=neutral,rows=rows))

if __name__=='__main__':
    main()
