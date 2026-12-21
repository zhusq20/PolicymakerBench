"""Distinguish the wage-tax and grant halves of personal transfers, and investment combinations."""
import argparse,json
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
from governor_us_10k.scenarios import scenario
from governor_us_10k.office import govern
from governor_us_10k.protocol import score
from governor_us_10k.comparison.run import read,write
from governor_us_10k.comparison.analyze import csvfile
from governor_us_10k.release import verify_sources

VARIANTS={'gpt':['no_extra_wage_tax','no_person_grants'],'claude':['no_fund_or_extra_dividend_tax'],'gemini':['no_fund_or_employer_support']}

def task_run(out,task):
    d=read(out/'design.json');verify_sources(d['source_sha256'])
    case=scenario(task['seed'],task['future']);base=read(out/'references'/task['id']/'standing.json')
    rows=[]
    for model,variants in VARIANTS.items():
        original=read(out/model/task['id']/'result.json')
        for variant in variants:
            laws=[]
            for decision in original['decisions']:
                law=json.loads(decision['executed_law'])
                if variant=='no_extra_wage_tax':law['person']='max(0,('+law['person']+'))'
                if variant=='no_person_grants':law['person']='min(0,('+law['person']+'))'
                if variant=='no_fund_or_extra_dividend_tax':law.update(fund='0',owner='0')
                if variant=='no_fund_or_employer_support':law.update(fund='0',employer='0')
                laws.append(json.dumps(law))
            result=govern(case,lambda obs:laws[obs['quarter']-1])
            value=score(result,base,case['config'])['consumption_equivalent_percent']
            rows.append(dict(model=model,task=task['id'],variant=variant,welfare_percent=value,
                change_from_original_pp=value-original['score']['consumption_equivalent_percent'],
                rejected=result['rejected'],in_office=result['in_office']))
    return rows

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    d=read(args.out/'design.json');rows=[]
    with ProcessPoolExecutor(max_workers=5) as pool:
        for f in as_completed([pool.submit(task_run,args.out,t) for t in d['tasks']]):rows.extend(f.result())
    dest=args.out/'welfare_review';csvfile(dest/'followup.csv',rows)
    summary={}
    for model,variants in VARIANTS.items():
        summary[model]={v:dict(mean_welfare_percent=sum(r['welfare_percent'] for r in rows if r['model']==model and r['variant']==v)/10,
            total_rejections=sum(r['rejected'] for r in rows if r['model']==model and r['variant']==v),
            fiscal_dismissals=sum(not r['in_office'] for r in rows if r['model']==model and r['variant']==v)) for v in variants}
    write(dest/'followup_summary.json',summary);print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
