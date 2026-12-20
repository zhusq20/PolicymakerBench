"""Aggregate already completed traces; no simulations or model calls."""
from collections import Counter
from support import *

quarters=list(csv.DictReader((OUT/'quarters.csv').open()))
contracts=list(csv.DictReader((OUT/'contracts.csv').open()))
providers=list(csv.DictReader((OUT/'providers.csv').open()))
verification=read(OUT/'verification.json')
variants=read(OUT/'variants.json')
assert len(variants['rows'])==14*32
primary=[r for r in quarters if r['axis']!='demand']
fields=['net_output_dollars','consumption_dollars','settlement_dollars','employment',
        'purchase_tax_dollars','rebate_dollars','private_entry_cash_dollars','exits']
totals={a:{k:sum(float(r[k]) for r in primary if r['arm']==a) for k in fields} for a in ['gpt','current']}
totals['percent_change']={k:100*(totals['gpt'][k]/totals['current'][k]-1)
    for k in ['net_output_dollars','consumption_dollars','settlement_dollars','employment']}
high=[r for r in contracts if r['axis']!='demand' and r['arm']=='gpt' and float(r['statutory_rate'])==50]
components=verification['primary_utility_components']
write('summary.json',dict(
    primary_tasks=32,quarters_per_task=40,main_policy_cev_percent=100*math.expm1(components['mean_utility_gain']),
    undiscounted_primary_totals=totals,
    actual_5000_percent_contracts=dict(count=len(high),tasks=len({r['task'] for r in high}),
        task_quarters=len({(r['task'],r['quarter']) for r in high}),
        tax_as_fraction_of_combined_sales=sum(float(r['tax_dollars']) for r in high)/sum(float(r['sales_dollars']) for r in high),
        minimum_positive_after_tax_trade_margin_dollars=min(float(r['after_tax_margin_dollars']) for r in high)),
    worker_consumption_equivalent_percent=100*math.expm1(components['worker_mean_utility_gain']),
    nonworking_resident_consumption_equivalent_percent=100*math.expm1(components['owner_mean_utility_gain']),
    final_quarter_fraction_of_net_utility_gain=components['final_quarter']/components['mean_utility_gain'],
    financial_verification=verification,variants=variants['summary']))
print('Verified and summarized 48 original paired paths and 448 diagnostic pairs.')
