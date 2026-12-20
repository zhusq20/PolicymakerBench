"""Verify the dollar ledger for the single-quarter universal-transfer diagnostic."""
from copy import deepcopy
import json
from audit import SOURCE, read, write, formal, office, protocol
from mechanisms import run_variant

lock=read(SOURCE/'lock.json')
meta=next(t for t in lock['tasks'] if t['id']=='wage_6560100_low')
original=office.events.quarter_with
captured=[]
def wrapped(extra,elasticity):
    inner=original(extra,elasticity)
    def run(*args,**kwargs):
        result=inner(*args,**kwargs)
        if args[9]==15:
            captured.append(deepcopy(result))
        return result
    return run
office.events.quarter_with=wrapped
formal.replay(SOURCE/'gemini'/meta['id'],formal.original.case_for(meta),lock['models']['gemini'])
actual=captured[0]
captured.clear()
run_variant('gemini',meta,'person',only_quarter=15)
changed=captured[0]
office.events.quarter_with=original
rows=[]
for a,b in zip(actual['households'],changed['households'],strict=True):
    assert a['uid']==b['uid']
    assert a['transfer']-b['transfer']==52000
    assert b['rebate']-a['rebate']==52000
    assert all(a[k]==b[k] for k in ('resources','consumption','savings','wages','dividend','hours'))
    rows.append(dict(resident=a['uid'],actual_transfer_dollars=a['transfer']/100,
        diagnostic_transfer_dollars=b['transfer']/100,actual_rebate_dollars=a['rebate']/100,
        diagnostic_rebate_dollars=b['rebate']/100,resources_dollars=a['resources']/100,
        consumption_dollars=a['consumption']/100))
write('transfer_ledger.json',dict(model='gemini',task=meta['id'],quarter=15,
    note='Remove only the universal 40 dollars/week payment in quarter 15; retain every other saved decision.',
    quarterly_transfer_reduction_dollars=11440,quarterly_equal_refund_increase_dollars=11440,
    all_22_residents_resources_consumption_savings_and_work_identical=True,
    actual_budget=actual['budget'],diagnostic_budget=changed['budget'],residents=rows))
print('All 22 residents: transfer -$520, equal refund +$520, resources/consumption/savings/work unchanged.')
