"""Trace actual buyer choices, provider accounts, fiscal flows and welfare components."""
from collections import Counter
from copy import deepcopy
import hashlib
import math
from statistics import fmean
from support import *

lock=formal.check_lock(SOURCE)
original_factory=office.events.quarter_with
OriginalMarket=office.Market
instances=[];attempts=[]

class TraceExchange(OriginalMarket.Exchange):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.contracts=[];instances.append(self)
    def clear(self,outcomes,late=False):
        bids=dict(self.bids)
        super().clear(outcomes,late)
        for j,(_,alternative,desired) in bids.items():
            if j not in outcomes: continue
            actual=outcomes[j]
            if not actual.get('machine'):continue
            assert actual['margin']>alternative>=0
            self.contracts.append(dict(firm=j,rate=self.buyers[j][2],sales=actual['sales'],
                bill=actual['invoice'],tax=actual['levy'],margin=actual['margin'],
                alternative=alternative,weeks=actual['service_weeks']/40,late=late,mix=actual['mix']))

class TraceMarket(OriginalMarket):
    Exchange=TraceExchange

def factory(extra,elasticity):
    inner=original_factory(extra,elasticity)
    def run(*args,**kwargs):
        start=len(instances)
        row=inner(*args,**kwargs)
        assert len(instances)>start
        row['diagnostic_contracts']=deepcopy(instances[-1].contracts)
        row['diagnostic_firms']=deepcopy(args[5])
        row['diagnostic_law']=args[2].source
        attempts.append(row)
        instances.clear()
        return row
    return run

office.Market=TraceMarket;office.events.quarter_with=factory
quarter_rows=[];contract_rows=[];provider_rows=[];task_rows=[];sample={}
checks=Counter()
for meta in lock['tasks']:
    attempts.clear()
    result,missing=saved_run(meta)
    assert result==read(SOURCE/'gpt'/meta['id']/'result.json')
    assert not missing
    split=next(i for i in range(1,len(attempts)) if attempts[i]['q']==1 and attempts[i-1]['q']==40)
    by_arm={'gpt':{r['q']:r for r in attempts[:split]},'current':{r['q']:r for r in attempts[split:]}}
    case=formal.original.case_for(meta)
    for arm,rows in by_arm.items():
        assert len(rows)==40
        for q,row in rows.items():
            firms=row['diagnostic_firms'];ai=row['ai'];budget=row['budget'];h=row['households']
            assert sum(f['levy'] for f in firms)==sum(e[3] for e in row['events'] if e[0]=='purchase')
            assert sum(f['invoice'] for f in firms if f['machine'])==ai['revenue']
            assert sum(x['rebate'] for x in h)==budget['rebate']
            assert budget['surplus']==budget['rebate']+budget['subscription']
            for f in firms:
                invoice=f['invoice'] if f['machine'] else 0
                assert f['margin']==f['sales']+f['subsidy']-f['imports']-f['wages']-f['levy']-invoice
            for c in row['diagnostic_contracts']:
                assert c['tax']==round(c['rate']*c['bill'])
                assert c['margin']==c['sales']-c['bill']-c['tax']
                checks['buyer_tax_and_alternative_checks']+=1
                contract_rows.append(dict(task=meta['id'],axis=meta['axis'],arm=arm,quarter=q,firm=c['firm'],
                    statutory_rate=c['rate'],sales_dollars=c['sales']/100,service_invoice_dollars=c['bill']/100,
                    tax_dollars=c['tax']/100,after_tax_margin_dollars=c['margin']/100,
                    alternative_margin_dollars=c['alternative']/100,service_weeks=c['weeks'],late=c['late']))
            entry_cash=0
            for a in ai['providers']:
                opening=a['opening'];closing=a['closing']
                assert min(closing[k] for k in ('cash','stock','public','private'))>=0
                if a['closed']:assert a['used']==a['revenue']==a['cost']==0
                if q>1:
                    prev=rows[q-1]['ai']['providers'][a['id']]['closing']
                    injected=opening['cash']-prev['cash']
                    assert injected==opening['private']-prev['private']
                    if injected:
                        assert q==case['arrival'] and prev['closed'] and injected>0
                    entry_cash+=injected
                checks['provider_balance_and_closed_delivery_checks']+=1
                provider_rows.append(dict(task=meta['id'],axis=meta['axis'],arm=arm,quarter=q,provider=a['id'],
                    price_dollars_per_week=a['fee']/100,operating_cost_dollars_per_week=a['operating']/100,
                    service_weeks=a['used']/40,potential_weeks=a['potential']/40,
                    revenue_dollars=a['revenue']/100,cost_dollars=a['cost']/100,
                    depreciation_dollars=a['depreciation']/100,profit_dollars=a['profit']/100,
                    investment_dollars=a['investment']/100,opening_cash_dollars=opening['cash']/100,
                    closing_cash_dollars=closing['cash']/100,loss_streak=a['losses'],exit=a['exit'],
                    closed=closing['closed'],writeoff_dollars=a['writeoff']/100))
            checks['fiscal_and_firm_balance_checks']+=1
            quarter_rows.append(dict(task=meta['id'],axis=meta['axis'],side=meta['side'],arm=arm,quarter=q,
                arrival=case['arrival'],employment=row['employment'],machines=row['machines'],
                downstream_sales_dollars=sum(f['sales'] for f in firms)/100,
                downstream_profit_dollars=sum(f['profit'] for f in firms)/100,
                machine_invoice_dollars=ai['revenue']/100,
                purchase_tax_dollars=sum(f['levy'] for f in firms)/100,
                rebate_dollars=budget['rebate']/100,public_subscription_dollars=budget['subscription']/100,
                net_output_dollars=row['net_output']/100,consumption_dollars=row['consumption']/100,
                settlement_dollars=sum(x['settlement'] for x in h)/100,
                private_entry_cash_dollars=entry_cash/100,exits=sum(a['exit'] for a in ai['providers']),
                providers_closed=sum(a['closing']['closed'] for a in ai['providers']),
                service_weeks=ai['used']/40,capacity_weeks=ai['capacity']/40))
    parts=Counter();scale=sum(.99**q for q in range(40))
    workers=owners=0
    for q in range(1,41):
        a,b=by_arm['gpt'][q],by_arm['current'][q];weight=.99**(q-1)/scale
        for x,y in zip(a['households'],b['households'],strict=True):
            lc=math.log(max(1,(x['consumption']+x['settlement'])/1300))-math.log(max(1,(y['consumption']+y['settlement'])/1300))
            leisure=.08*(y['hours']-x['hours'])/40
            switch=-.06*(x['switched']-y['switched'])
            parts['log_consumption']+=weight*lc/22
            parts['leisure']+=weight*leisure/22
            parts['switching']+=weight*switch/22
            if q==40:parts['final_quarter']+=weight*(lc+leisure+switch)/22
            if x['uid']<20:workers+=weight*(lc+leisure+switch)/20
            else:owners+=weight*(lc+leisure+switch)/2
    assert abs(parts['log_consumption']+parts['leisure']+parts['switching']-result['score']['mean_utility_gain'])<1e-10
    task_rows.append(dict(task=meta['id'],axis=meta['axis'],side=meta['side'],
        mean_utility_gain=result['score']['mean_utility_gain'],worker_mean_utility_gain=workers,
        owner_mean_utility_gain=owners,**parts))
    if meta['id']=='wage_6560100_low':
        sample={arm:{str(q):rows[q] for q in (1,20,21,30,34,39,40)} for arm,rows in by_arm.items()}
    print(meta['id'],'exact replay and accounts passed',flush=True)

office.Market=OriginalMarket;office.events.quarter_with=original_factory
csv_write('quarters.csv',quarter_rows);csv_write('contracts.csv',contract_rows)
csv_write('providers.csv',provider_rows);csv_write('tasks.csv',task_rows)
write('example.json',sample)
primary=[r for r in task_rows if r['axis']!='demand']
aggregates={k:fmean(r[k] for r in primary) for k in ('mean_utility_gain','log_consumption','leisure','switching','final_quarter','worker_mean_utility_gain','owner_mean_utility_gain')}
write('verification.json',dict(exact_replayed_tasks=48,checks=dict(checks),
    primary_utility_components=aggregates,source_and_config_verified=True,
    script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
