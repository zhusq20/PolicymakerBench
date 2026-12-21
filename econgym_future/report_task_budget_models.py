"""Six-model descriptive orderings, with every metric and control kept separate."""
import pandas as pd
from run_task_budget_models import OUT,BASE,verify,read,digest
from task_budget_client import MODELS
from report_task_models import table,future_name

NAMES={'gpt':'GPT-6.3 Astra','claude':'Claude Sonnet 5.5','gemini':'Gemini 3 Flash',
    'gpt6_sol':'GPT-6 Sol','gpt56_sol':'GPT-5.6 Sol','haiku55':'Claude Haiku 5.5'}


def label(name):
    if name in NAMES:return NAMES[name]
    return f'固定{int(name[1:3])}%税 / '+('不限速' if name.endswith('open') else '投资≤产出10%')


def display(g,endpoint=False):
    prefix='final' if endpoint else 'average'
    return pd.DataFrame({'控制者':g.controller.map(label),
        '全职当量就业%':(100*g[prefix+'_fte_employment']).map(lambda x:f'{x:.1f}'),
        '人均消费较无AI变化%':g[prefix+'_consumption_change'].map(lambda x:f'{x:+.2f}'),
        '收入后半数消费较无AI变化%':g[prefix+'_bottom_change'].map(lambda x:f'{x:+.2f}'),
        '收入基尼(0—1)':g[prefix+'_income_gini'].map(lambda x:f'{max(0.,x):.4f}')})


def main():
    design=read(OUT/'design.json');verify(design);rows=[];decisions=[]
    for case in design['cases']:
        ref=read(BASE/'references'/(case['future']['ownership']+'.json'))
        for controller in list(design['controls'])+list(NAMES):
            if controller in design['controls']:path=BASE/'controls'/case['id']/(controller+'.json')
            else:
                path=(OUT if controller in MODELS else BASE)/'runs'/controller/case['id']/'result.json'
                assert read(path.parent/'verification.json')['result_sha256']==digest(path)
            result=read(path)
            for h in [40,60]:
                s=result[f'summary{h}'];reference=ref[f'summary{h}']
                row=dict(case=case['id'],future=future_name(case['future']),cost=case['future']['final_equipment_cost'],
                    ownership=case['future']['ownership'],coverage_speed=case['future']['coverage_speed'],
                    controller=controller,horizon=h,invalid_decisions=result['invalid_decisions'],policy_switches=result['policy_switches'],**s)
                for prefix in ['average','final']:
                    row[prefix+'_consumption_change']=100*(s[prefix+'_consumption']/reference[prefix+'_consumption']-1)
                    row[prefix+'_bottom_change']=100*(s[prefix+'_bottom_half_consumption']/reference[prefix+'_bottom_half_consumption']-1)
                rows.append(row)
            for d in result['decisions']:
                decisions.append(dict(case=case['id'],future=future_name(case['future']),controller=controller,
                    first_period=d['first_period'],last_period=d['last_period'],valid=d['valid'],
                    ai_income_tax=d['active_policy']['ai_income_tax'],investment_limit_to_output=d['active_policy']['investment_limit_to_output']))
    df=pd.DataFrame(rows);choices=pd.DataFrame(decisions)
    df.to_csv(OUT/'all_outcomes.csv',index=False);choices.to_csv(OUT/'all_decisions.csv',index=False)
    aggregates=[]
    sections=['# 六模型分项结果与固定策略\n\n每项分别比较，没有总分。未来按8种等权平均；消费变化先对同所有权无AI参考计算，再跨未来平均。期末为最后5期均值。全程为第1期至所示观察期的均值。一个人口起点，各型号每情景一次采样。\n']
    for h in [60,40]:
        for subset,title in [('all','全部8种未来'),('low_equipment_cost','4种低设备成本未来')]:
            selected=df[df.horizon==h]
            if subset!='all':selected=selected[selected.cost==2]
            g=selected.groupby('controller',sort=False).mean(numeric_only=True).reset_index()
            g['horizon']=h;g['subset']=subset;aggregates.append(g)
            sections.append(f'## 第1—{h}期全程均值：{title}\n\n'+table(display(g)))
            sections.append(f'## 第{h}期末五期均值：{title}\n\n'+table(display(g,endpoint=True)))
    grouped=pd.concat(aggregates,ignore_index=True);grouped.to_csv(OUT/'aggregate_outcomes.csv',index=False)
    (OUT/'COMPARISON_zh.md').write_text('\n'.join(sections)+'\n')
    main=grouped[(grouped.horizon==60)&(grouped.subset=='all')&grouped.controller.isin(NAMES)].copy()
    metrics={'average_fte_employment':('就业比例',False),'average_consumption_change':('人均消费增幅',False),
        'average_bottom_change':('收入后半数消费增幅',False),'average_income_gini':('收入更均等（基尼低）',True)}
    ranking=[]
    for metric,(name,ascending) in metrics.items():
        ranks=main[metric].round(10).rank(method='min',ascending=ascending).astype(int)
        for (_,row),rank in zip(main.iterrows(),ranks):ranking.append(dict(metric=name,controller=row.controller,rank=int(rank),value=float(row[metric])))
    pd.DataFrame(ranking).to_csv(OUT/'separate_metric_orderings.csv',index=False)
    display(main).to_csv(OUT/'六模型全程分项结果.csv',index=False,encoding='utf-8-sig')
    seq=[]
    for (case,future,controller),g in choices[choices.controller.isin(NAMES)].groupby(['case','future','controller'],sort=False):
        row={'未来':future,'模型':label(controller)}
        for d in g.itertuples(index=False):row[f'第{d.first_period}—{d.last_period}期']=f'{d.ai_income_tax:.0%}税 / '+('不限速' if pd.isna(d.investment_limit_to_output) else '投资≤10%')
        seq.append(row)
    (OUT/'POLICIES_zh.md').write_text('# 六模型实际政策序列\n\n'+table(pd.DataFrame(seq)))
    individual=['# 全部模型逐情景末五期指标\n']
    for h in [40,60]:
        for case in design['cases']:
            g=df[(df.horizon==h)&(df.case==case['id'])]
            individual.append(f"## 第{h}期：{future_name(case['future'])}\n\n"+table(display(g,endpoint=True)))
    (OUT/'BY_CASE_zh.md').write_text('\n'.join(individual)+'\n')
    print(display(main).to_string(index=False))
    print('Saved 192 outcome rows, 576 decision blocks, and four separate six-model orderings.')


if __name__=='__main__':main()
