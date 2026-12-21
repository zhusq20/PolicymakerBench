"""Build paired, separately labelled outcomes without a composite score."""
import json
import pandas as pd
from task_capital import HERE

OUT=HERE/'task_results'
OWN={'concentrated':'按财富持有','broad':'人人等份'}
SETTINGS={'main':'基准假设','retention_25pct':'投资留存上限降至25%','depreciation_25pct':'设备折旧升至25%','flexible_wages':'工资可自由下降'}


def future_name(f):
    if f['coverage_speed']==0:return '无AI / '+OWN[f['ownership']]
    return ('20期覆盖' if f['coverage_speed']==1 else '40期覆盖')+' / '+('成本2' if f['final_equipment_cost']==2 else '成本6')+' / '+OWN[f['ownership']]


def policy_name(j):
    return f"收益税{j['policy']['ai_income_tax']:.0%} / "+('不限速' if j['policy']['investment_limit_to_output'] is None else '投资≤产出10%')


def table(frame):
    header='| '+' | '.join(frame.columns)+' |\n| '+' | '.join(['---']*len(frame.columns))+' |\n'
    return header+'\n'.join('| '+' | '.join(map(str,row))+' |' for row in frame.itertuples(index=False,name=None))+'\n'


def display(g,first):
    return pd.DataFrame({first:g[first],
        '产出/无AI产出':g.final_output_index.map(lambda x:f'{x:.2f}'),
        '劳动者全职当量就业%':(g.final_fte_employment*100).map(lambda x:f'{x:.1f}'),
        '工资占产出%':(g.final_labor_income_share*100).map(lambda x:f'{x:.1f}'),
        '家庭收入基尼(0—1)':g.final_income_gini.map(lambda x:f'{max(0.,x):.3f}'),
        '收入后50%消费较自身无AI对照%':g.bottom_change_pct.map(lambda x:f'{x:+.1f}'),
        '全体人均消费较无AI对照%':g.consumption_change_pct.map(lambda x:f'{x:+.1f}')})


def main():
    design=json.loads((OUT/'design.json').read_text());rows=[]
    for job in design['jobs']:
        result=json.loads((OUT/'runs'/(job['id']+'.json')).read_text())
        for horizon in [40,60]:
            s=result[f'summary{horizon}'];tail=result['rows'][horizon-5:horizon]
            rows.append(dict(id=job['id'],setting=job['setting'],seed=job['seed'],horizon=horizon,
                future=job['future']['name'],future_label=future_name(job['future']),ownership=job['future']['ownership'],
                coverage_speed=job['future']['coverage_speed'],cost=job['future']['final_equipment_cost'],
                policy=job['policy_name'],policy_label=policy_name(job),
                final_wage=sum(r['wage_per_effective_worker'] for r in tail)/5,
                final_ai_gross_income_share=sum(r['ai_gross_income_share'] for r in tail)/5,
                final_headcount_employment=sum(r['headcount_employment_share'] for r in tail)/5,**s))
    df=pd.DataFrame(rows)
    keys=['setting','seed','horizon','ownership','policy']
    controls=df[df.coverage_speed==0][keys+['final_bottom_half_consumption','final_consumption','final_income_gini']].rename(columns={
        'final_bottom_half_consumption':'control_bottom_consumption','final_consumption':'control_consumption','final_income_gini':'control_gini'})
    df=df.merge(controls,on=keys,validate='many_to_one')
    df['bottom_change_pct']=100*(df.final_bottom_half_consumption/df.control_bottom_consumption-1)
    df['consumption_change_pct']=100*(df.final_consumption/df.control_consumption-1)
    df['gini_change']=df.final_income_gini-df.control_gini
    df.to_csv(OUT/'paired_outcomes.csv',index=False)
    selected=df[(df.setting=='main')&(df.policy=='T00_open')]
    sections=['# 固定政策对照：可复算数表\n\n每行是配对起点的平均。产出取该期值；就业、收入、消费取截至该期的最后五期平均。消费增幅先在同一起点、同一所有权与同一政策的无AI对照内计算，再跨起点平均。基准4个起点，敏感性2个共同起点。\n']
    for horizon in [40,60]:
        g=selected[selected.horizon==horizon].groupby('future_label',sort=False).mean(numeric_only=True).reset_index().rename(columns={'future_label':'未来（0%税、不限速）'})
        sections.append(f'## 第{horizon}期：所有未来\n\n'+table(display(g,'未来（0%税、不限速）')))
    for owner in ['concentrated','broad']:
        g=df[(df.setting=='main')&(df.horizon==60)&(df.future=='fast_affordable_'+owner)].groupby('policy_label',sort=False).mean(numeric_only=True).reset_index().rename(columns={'policy_label':'固定政策'})
        sections.append(f'## 第60期：20期覆盖、成本2、{OWN[owner]}\n\n'+table(display(g,'固定政策')))
    for owner in ['concentrated','broad']:
        g=df[(df.seed.isin([401,402]))&(df.horizon==60)&(df.future=='fast_affordable_'+owner)&(df.policy=='T00_open')].groupby('setting',sort=False).mean(numeric_only=True).reset_index()
        g['假设']=g.setting.map(SETTINGS)
        sections.append(f'## 第60期敏感性：20期覆盖、成本2、{OWN[owner]}，0%税、不限速\n\n'+table(display(g,'假设')))
    (OUT/'TABLES_zh.md').write_text('\n'.join(sections)+'\n')
    chinese=df[['setting','seed','horizon','future_label','policy_label','final_output_index','final_fte_employment','final_labor_income_share','final_income_gini','bottom_change_pct','consumption_change_pct']].copy()
    chinese['setting']=chinese.setting.map(SETTINGS)
    chinese.columns=['模型假设','人口抽样编号','观察期数','未来情景','固定政策','该期产出除以初始无AI产出','末五期全职当量就业比例','末五期工资占产出比例','末五期家庭可消费收入基尼','收入后半数消费较配对无AI对照变化百分比','全体人均消费较配对无AI对照变化百分比']
    chinese.to_csv(OUT/'固定政策逐起点结果.csv',index=False,encoding='utf-8-sig')
    print('\n'.join(sections))


if __name__=='__main__':main()
