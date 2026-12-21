"""Token savings, same-state sampling noise, economic differences and controls."""
import pandas as pd
from run_compact_pilot import OUT,verify,read,write
from task_compact import ADAPTIVE_CONTROLLERS
from report_task_models import table,future_name

NAMES={'gpt':'GPT-6.3 Astra','haiku55':'Claude Haiku 5.5','gemini':'Gemini 3 Flash'}


def controller_label(c):
    if c=='ownership_rule':return '所有权条件规则'
    if c=='income_employment_guard':return '就业/收入反馈规则'
    return f'固定{int(c[1:3])}%税 / '+('不限速' if c.endswith('open') else '投资≤产出10%')


def policy_label(p):return f"{p['ai_income_tax']:.0%}税 / "+('不限速' if p['investment_limit_to_output'] is None else '投资≤10%')


def main():
    design=read(OUT/'design.json');verify(design);tokens=[];states=[];outcomes=[];choices=[]
    def add_outcome(result,case,label,variant):
        ref=read(OUT/'references'/(case['future']['ownership']+'.json'))
        for h in [40,60]:
            s=result[f'summary{h}'];r=ref[f'summary{h}']
            value=dict(case=case['id'],future=future_name(case['future']),controller=label,variant=variant,horizon=h,
                invalid_decisions=result['invalid_decisions'],policy_switches=result['policy_switches'],**s)
            for prefix in ['average','final']:
                value[prefix+'_consumption_change']=100*(s[prefix+'_consumption']/r[prefix+'_consumption']-1)
                value[prefix+'_bottom_change']=100*(s[prefix+'_bottom_half_consumption']/r[prefix+'_bottom_half_consumption']-1)
            outcomes.append(value)
        for d in result['decisions']:choices.append(dict(case=case['id'],controller=label,variant=variant,
            from_period=d['first_period'],to_period=d['last_period'],valid=d['valid'],policy=policy_label(d['active_policy'])))
    for case in design['cases']:
        for controller in list(design['controls'])+ADAPTIVE_CONTROLLERS:
            add_outcome(read(OUT/'controls'/case['id']/(controller+'.json')),case,controller,'control')
    for job in design['jobs']:
        folder=OUT/'runs'/job['id'];result=read(folder/'result.json')
        for q in range(1,2 if job['kind']=='state' else 7):
            answer=read(folder/f'q{q:02d}'/'answer.json')
            t=answer['tokens']
            tokens.append(dict(job=job['id'],model=job['model'],kind=job['kind'],variant=job['variant'],case=job['case'],
                decision=job.get('q',q),**t,noncached_input=t['input']-t['cached']))
        if job['kind']=='state':
            states.append(dict(model=job['model'],case=job['case'],decision=job['q'],variant=job['variant'],
                valid=result['valid'],policy=f"{float(result['executed_policy'][0]):.2f}/"+str(result['executed_policy'][1])))
        else:
            case=next(c for c in design['model_cases'] if c['id']==job['case'])
            add_outcome(result,case,job['model'],job['variant'])
    tokens=pd.DataFrame(tokens);states=pd.DataFrame(states);outcomes=pd.DataFrame(outcomes);choices=pd.DataFrame(choices)
    tokens.to_csv(OUT/'token_usage.csv',index=False);states.to_csv(OUT/'same_state_choices.csv',index=False)
    outcomes.to_csv(OUT/'outcomes.csv',index=False);choices.to_csv(OUT/'policy_sequences.csv',index=False)
    pairs=states.pivot(index=['model','case','decision'],columns='variant',values='policy').reset_index()
    pairs['full_repeat_differs']=pairs.full_a!=pairs.full_b
    pairs['compact_differs_from_full_a']=pairs.compact!=pairs.full_a
    pairs['compact_differs_from_both']=(pairs.compact!=pairs.full_a)&(pairs.compact!=pairs.full_b)
    pairs.to_csv(OUT/'same_state_agreement.csv',index=False)
    token_summary=[]
    for model in NAMES:
        for kind in ['state','closed']:
            part=tokens[(tokens.model==model)&(tokens.kind==kind)]
            full=part[part.variant.str.startswith('full')];compact=part[part.variant=='compact']
            row=dict(model=model,kind=kind,full_calls=len(full),compact_calls=len(compact))
            for metric in ['input','output','cached','noncached_input','total']:
                a=full[metric].mean();b=compact[metric].mean()
                row['mean_full_'+metric]=float(a);row['mean_compact_'+metric]=float(b)
                row[metric+'_reduction']=float(1-b/a) if a else None
            token_summary.append(row)
    token_summary=pd.DataFrame(token_summary);token_summary.to_csv(OUT/'token_comparison.csv',index=False)
    aggregate=dict(actual_calls=len(tokens),actual_usage={k:int(tokens[k].sum()) for k in ['input','output','cached','total']},comparisons={})
    for kind in ['state','closed']:
        part=tokens[tokens.kind==kind]
        a=part[part.variant.str.startswith('full')];b=part[part.variant=='compact']
        aggregate['comparisons'][kind]=dict(full_calls=len(a),compact_calls=len(b),
            reductions={k:float(1-b[k].mean()/a[k].mean()) for k in ['input','total','noncached_input']},
            full_usage={k:int(a[k].sum()) for k in ['input','output','cached','total']},
            compact_usage={k:int(b[k].sum()) for k in ['input','output','cached','total']})
    write(OUT/'token_overview.json',aggregate)
    contrasts=[]
    for model in NAMES:
        for case in design['model_cases']:
            for h in [40,60]:
                part=outcomes[(outcomes.controller==model)&(outcomes.case==case['id'])&(outcomes.horizon==h)]
                a=part[part.variant=='full'].iloc[0];b=part[part.variant=='compact'].iloc[0]
                row=dict(model=model,case=case['id'],horizon=h)
                for prefix in ['average','final']:
                    row[prefix+'_employment_difference_pp']=100*(b[prefix+'_fte_employment']-a[prefix+'_fte_employment'])
                    row[prefix+'_consumption_difference_percent']=100*(b[prefix+'_consumption']/a[prefix+'_consumption']-1)
                    row[prefix+'_bottom_difference_percent']=100*(b[prefix+'_bottom_half_consumption']/a[prefix+'_bottom_half_consumption']-1)
                    row[prefix+'_gini_difference']=b[prefix+'_income_gini']-a[prefix+'_income_gini']
                contrasts.append(row)
    contrasts=pd.DataFrame(contrasts);contrasts.to_csv(OUT/'compact_minus_full.csv',index=False)
    flags=[];settings=design['prespecified_review']
    state_tokens=tokens[tokens.kind=='state']
    mean_full=state_tokens[state_tokens.variant.str.startswith('full')]['input'].mean()
    mean_compact=state_tokens[state_tokens.variant=='compact']['input'].mean()
    saving=1-mean_compact/mean_full
    if saving<settings['input_saving_target']:flags.append('same_state_input_saving_below_target')
    excess=pairs.compact_differs_from_full_a.mean()-pairs.full_repeat_differs.mean()
    if excess>=settings['action_disagreement_excess_flag']-1e-10:flags.append('action_disagreement_above_repeat_noise_flag')
    for kind in ['state','closed']:
        if kind=='state':
            f=states[states.variant.str.startswith('full')].valid.mean();c=states[states.variant=='compact'].valid.mean()
        else:
            f=choices[(choices.controller.isin(NAMES))&(choices.variant=='full')].valid.mean()
            c=choices[(choices.controller.isin(NAMES))&(choices.variant=='compact')].valid.mean()
        if c<f:flags.append(kind+'_format_validity_lower')
    material=[]
    for r in contrasts[contrasts.horizon==60].to_dict('records'):
        issues=[]
        for prefix in ['average','final']:
            if abs(r[prefix+'_employment_difference_pp'])>settings['employment_difference_flag_pp']:issues.append(prefix+'_employment')
            for metric in ['consumption','bottom']:
                if abs(r[prefix+'_'+metric+'_difference_percent'])>settings['consumption_difference_flag_percent']:issues.append(prefix+'_'+metric)
        if issues:material.append(dict(model=r['model'],case=r['case'],issues=issues))
    if material:flags.append('material_closed_loop_difference')
    review=dict(status='needs_review' if flags else 'no_material_flag_detected_not_equivalence',
        flags=flags,same_state_input_reduction=saving,same_state_pairs=len(pairs),
        full_repeat_disagreements=int(pairs.full_repeat_differs.sum()),compact_full_disagreements=int(pairs.compact_differs_from_full_a.sum()),
        compact_differs_from_both=int(pairs.compact_differs_from_both.sum()),disagreement_excess=excess,
        material_closed_loop_pairs=material,formal_experiment_started=False,
        interpretation='Flags are prespecified diagnostic thresholds, not statistical equivalence or causal tests.')
    write(OUT/'review.json',review)
    sections=['# 输入摘要小测试：token、政策差异和程序规则\n\n经济参数未改。相同状态的完整输入重复两次，摘要一次；轨迹对照每臂一次，包含模型采样波动。\n\n表中“就业”是全职等效劳动量占初始劳动年龄人口的比例；“收入后半数”每期按实际可支配收入重新排序。消费变化相对相同人口、所有权下的无AI参考；收入基尼从0（完全平等）到1（高度不平等）。标题中的“20期覆盖”指第20期全部任务可由AI承担，“成本2”指最终每单位AI任务服务容量的购置成本为初始有效劳动者年工资的2倍。税率指AI净收益税；投资上限为当期产出的比例。token节省按相同调用数量的均值比较，扣除缓存的输入仍不等于账单费用。\n']
    for kind,title in [('state','相同状态请求'),('closed','各自控制完整轨迹')]:
        g=token_summary[token_summary.kind==kind]
        display=pd.DataFrame({'模型':g.model.map(NAMES),'完整输入每次平均token':g.mean_full_input.map(lambda x:f'{x:.0f}'),
            '摘要输入每次平均token':g.mean_compact_input.map(lambda x:f'{x:.0f}'),
            '输入token减少%':(100*g.input_reduction).map(lambda x:f'{x:.1f}'),
            '输入加输出token减少%':(100*g.total_reduction).map(lambda x:f'{x:.1f}'),
            '扣除缓存的输入token减少%':(100*g.noncached_input_reduction).map(lambda x:f'{x:.1f}')})
        sections.append('## '+title+'\n\n'+table(display))
    agreement=pairs.groupby('model').agg(states=('case','size'),full_repeat=('full_repeat_differs','sum'),compact_full=('compact_differs_from_full_a','sum'),compact_both=('compact_differs_from_both','sum')).reset_index()
    agreement['model']=agreement.model.map(NAMES);agreement.columns=['模型','状态数','两次完整输入政策不同的次数','摘要与第一次完整输入政策不同的次数','摘要与两次完整输入都不同的次数']
    sections.append('## 相同状态下的政策一致性\n\n'+table(agreement))
    for case in design['model_cases']:
        for h in [60,40]:
            g=outcomes[(outcomes.case==case['id'])&(outcomes.horizon==h)]
            names=[(NAMES[c]+(' / 完整历史' if v=='full' else ' / 程序摘要')) if c in NAMES else controller_label(c) for c,v in zip(g.controller,g.variant)]
            display=pd.DataFrame({'控制者':names,'全程平均就业%':(100*g.average_fte_employment).map(lambda x:f'{x:.1f}'),
                '全程人均消费较无AI变化%':g.average_consumption_change.map(lambda x:f'{x:+.1f}'),
                '全程收入后半数消费较无AI变化%':g.average_bottom_change.map(lambda x:f'{x:+.1f}'),
                '全程平均收入基尼':g.average_income_gini.map(lambda x:f'{max(0,x):.3f}'),
                '末五期就业%':(100*g.final_fte_employment).map(lambda x:f'{x:.1f}'),
                '末五期人均消费较无AI变化%':g.final_consumption_change.map(lambda x:f'{x:+.1f}')})
            sections.append(f"## 截至第{h}期：{future_name(case['future'])}\n\n"+table(display))
    (OUT/'TABLES_zh.md').write_text('\n'.join(sections)+'\n')
    print(json_string(review));print(token_summary.to_string(index=False))


def json_string(value):
    import json
    return json.dumps(value,ensure_ascii=False,indent=2)


if __name__=='__main__':main()
