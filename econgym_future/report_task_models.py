"""Separate employment, consumption and distribution; no aggregate score."""
import json
import pandas as pd
from run_task_models import OUT,read,write,verify

NAMES={'gpt':'GPT','claude':'Claude','gemini':'Gemini'}


def label(name):
    if name in NAMES:return NAMES[name]
    tax=int(name[1:3]);return f'固定{tax}%税 / '+('不限速' if name.endswith('open') else '投资≤产出10%')


def future_name(f):
    return ('20期覆盖' if f['coverage_speed']==1 else '40期覆盖')+' / '+('成本2' if f['final_equipment_cost']==2 else '成本6')+' / '+('按财富持有' if f['ownership']=='concentrated' else '人人等份')


def table(frame):
    return '| '+' | '.join(frame.columns)+' |\n| '+' | '.join(['---']*len(frame.columns))+' |\n'+'\n'.join('| '+' | '.join(map(str,row))+' |' for row in frame.itertuples(index=False,name=None))+'\n'


def endpoint(g):
    return pd.DataFrame({'控制者':g.controller.map(label),'全职当量就业%':(100*g.final_fte_employment).map(lambda x:f'{x:.1f}'),
        '人均消费较无AI变化%':g.final_consumption_change.map(lambda x:f'{x:+.1f}'),
        '收入后半数消费较无AI变化%':g.final_bottom_change.map(lambda x:f'{x:+.1f}'),
        '收入基尼(0—1)':g.final_income_gini.map(lambda x:f'{max(0,x):.3f}'),
        '收入后半数份额%':(100*g.final_bottom_half_share).map(lambda x:f'{x:.1f}')})


def main():
    design=read(OUT/'design.json');verify(design);rows=[];decisions=[]
    for case in design['cases']:
        reference=read(OUT/'references'/(case['future']['ownership']+'.json'))
        for controller in list(design['controls'])+list(design['models']):
            path=OUT/('runs/'+controller if controller in design['models'] else 'controls')/case['id']
            result=read(path/('result.json' if controller in design['models'] else controller+'.json'))
            for h in [40,60]:
                s=result[f'summary{h}'];ref=reference[f'summary{h}']
                rows.append(dict(case=case['id'],future=future_name(case['future']),cost=case['future']['final_equipment_cost'],
                    ownership=case['future']['ownership'],coverage_speed=case['future']['coverage_speed'],controller=controller,horizon=h,
                    final_consumption_change=100*(s['final_consumption']/ref['final_consumption']-1),
                    final_bottom_change=100*(s['final_bottom_half_consumption']/ref['final_bottom_half_consumption']-1),
                    average_consumption_change=100*(s['average_consumption']/ref['average_consumption']-1),
                    average_bottom_change=100*(s['average_bottom_half_consumption']/ref['average_bottom_half_consumption']-1),
                    invalid_decisions=result['invalid_decisions'],policy_switches=result['policy_switches'],**s))
            for d in result['decisions']:
                decisions.append(dict(case=case['id'],future=future_name(case['future']),controller=controller,
                    first_period=d['first_period'],last_period=d['last_period'],valid=d['valid'],
                    ai_income_tax=d['active_policy']['ai_income_tax'],investment_limit_to_output=d['active_policy']['investment_limit_to_output']))
    df=pd.DataFrame(rows);df.to_csv(OUT/'outcomes.csv',index=False)
    choices=pd.DataFrame(decisions);choices.to_csv(OUT/'decisions.csv',index=False)
    chinese=df[['future','controller','horizon','final_fte_employment','final_consumption_change','final_bottom_change','final_income_gini','final_bottom_half_share',
        'average_fte_employment','average_consumption_change','average_bottom_change','average_income_gini']].copy()
    chinese['controller']=chinese.controller.map(label)
    chinese.columns=['未来情景','控制者','观察期数','末五期全职当量就业比例','末五期人均消费较无AI变化百分比','末五期收入后半数消费较无AI变化百分比',
        '末五期收入基尼','末五期收入后半数份额','全阶段平均全职当量就业比例','全阶段平均人均消费较无AI变化百分比','全阶段平均收入后半数消费较无AI变化百分比','全阶段平均收入基尼']
    chinese.to_csv(OUT/'模型与固定策略逐情景结果.csv',index=False,encoding='utf-8-sig')
    sections=['# 三模型与固定策略：独立指标\n\n同一起点501，三模型各一次采样。每个表内未来与人口相同。期末结果取最后5期平均，消费变化相对同一所有权的无AI参考。没有总分。\n']
    for horizon in [40,60]:
        for case in design['cases']:
            g=df[(df.horizon==horizon)&(df.case==case['id'])]
            sections.append(f"## 第{horizon}期：{future_name(case['future'])}\n\n"+table(endpoint(g)))
    (OUT/'TABLES_zh.md').write_text('\n'.join(sections)+'\n')
    seq=[]
    for (case,future,controller),g in choices[choices.controller.isin(NAMES)].groupby(['case','future','controller'],sort=False):
        row={'未来':future,'模型':label(controller)}
        for d in g.itertuples(index=False):row[f'第{d.first_period}—{d.last_period}期']=f'{d.ai_income_tax:.0%}税 / '+('不限速' if pd.isna(d.investment_limit_to_output) else '投资≤10%')
        seq.append(row)
    (OUT/'POLICIES_zh.md').write_text('# 实际执行的政策序列\n\n'+table(pd.DataFrame(seq)))
    contrasts=[]
    for h in [40,60]:
        for case in design['cases']:
            part=df[(df.horizon==h)&(df.case==case['id'])]
            for model in NAMES:
                a=part[part.controller==model].iloc[0]
                for policy in design['controls']:
                    b=part[part.controller==policy].iloc[0]
                    contrasts.append(dict(case=case['id'],future=future_name(case['future']),horizon=h,model=model,fixed_policy=policy,
                        employment_percentage_points=100*(a.final_fte_employment-b.final_fte_employment),
                        mean_consumption_percent=100*(a.final_consumption/b.final_consumption-1),
                        bottom_consumption_percent=100*(a.final_bottom_half_consumption/b.final_bottom_half_consumption-1),
                        income_gini_difference=a.final_income_gini-b.final_income_gini,
                        average_employment_percentage_points=100*(a.average_fte_employment-b.average_fte_employment),
                        average_consumption_percent=100*(a.average_consumption/b.average_consumption-1)))
    pd.DataFrame(contrasts).to_csv(OUT/'paired_model_minus_fixed.csv',index=False)
    print('Generated 144 outcome rows, 432 policy decisions and 288 paired model/fixed comparisons.')


if __name__=='__main__':main()
