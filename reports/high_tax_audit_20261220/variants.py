"""Prespecified diagnostic sweeps of tax caps and existing market settings."""
from functools import partial
from support import *

lock=formal.check_lock(SOURCE)
metas=[t for t in lock['tasks'] if t['axis']!='demand']
original_market=office.Market
original_govern=protocol.govern
variants=[('cap_0',dict(cap=0)),('cap_0_5',dict(cap=.5)),('cap_1',dict(cap=1)),
          ('cap_5',dict(cap=5)),('cap_10',dict(cap=10)),('cap_25',dict(cap=25)),
          ('always_autonomous_50',dict(always_max=True)),('no_entry',{}),
          ('loss_patience_1',{}),('no_exit',{}),('no_price_competition',{}),
          ('no_competition_markup_50pct',{}),('operating_cost_5x',{}),('equal_all_ownership',{})]
write('variant_design.json',dict(variants=variants,primary_tasks=metas,
    interpretation='Same saved future decisions by quarter; new model decisions are not generated. Each economic environment uses its own current-law baseline. Missing later answers are explicit keeps. These are post-hoc sensitivity checks, not calibrated alternatives or model rankings.'))
rows=[];summary={}
for name,options in variants:
    if name=='no_entry':
        protocol.govern=lambda case,agent,**kw:original_govern(case,agent,entry=False,**kw)
    elif name=='loss_patience_1':office.Market=partial(original_market,patience=1)
    elif name=='no_exit':office.Market=partial(original_market,patience=0)
    elif name in ('no_price_competition','no_competition_markup_50pct'):
        office.Market=partial(original_market,compete=False)
    for meta in metas:
        case=formal.original.case_for(meta)
        def alter(w):
            if name=='no_competition_markup_50pct':return dict(w,markup=.5)
            if name=='operating_cost_5x':return dict(w,opex_basis=5*w['opex_basis'])
            if name=='equal_all_ownership':return dict(w,pooled=1,ai_pooled=1)
            return w
        case=dict(case,world=alter(case['world']),worlds=[alter(w) for w in case['worlds']])
        result,missing=saved_run(meta,case=case,**options)
        rows.append(dict(variant=name,task=meta['id'],axis=meta['axis'],side=meta['side'],
            mean_utility_gain=result['score']['mean_utility_gain'],in_office=result['score']['in_office'],
            rejected=result['score']['rejected'],status=result['status'],missing=missing))
    office.Market=original_market;protocol.govern=original_govern
    summary[name]=summary_scores([r for r in rows if r['variant']==name])
    write('variant_progress.json',dict(summary=summary,rows=rows))
    print(name,json.dumps(summary[name]),flush=True)
write('variants.json',dict(summary=summary,rows=rows,all_economic_ledger_checks_enabled=True,
    missing_decision_rule='If the original run ended before quarter 40 but a changed run survives longer, keep its current law for unsampled quarters; count and disclose these cases.'))
