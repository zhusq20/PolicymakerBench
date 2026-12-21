"""All-scenario results, paired baselines and seed-cluster uncertainty."""
import numpy as np
import pandas as pd

from run_compact_benchmark import SEEDS
from run_compact_eight import OUT, MODELS, verify, base, EXTRA
from governor_us_10k.comparison.run import read, write
from task_compact import ADAPTIVE_CONTROLLERS
from report_task_models import table, future_name

NAMES = {
    'opus55': 'Claude Opus 5.5', 'sonnet55': 'Claude Sonnet 5.5',
    'sol61': 'GPT-6.1 Sol', 'luna6': 'GPT-6 Luna', 'flash38': 'Gemini 3.8 Flash Tiered',
    'gpt': 'GPT-6.3 Astra', 'haiku55': 'Claude Haiku 5.5', 'gemini': 'Gemini 3 Flash',
    'ownership_rule': '按所有权选税率', 'income_employment_guard': '按就业和收入调整投资',
}
METRICS = {
    'employment_percent': '平均全职等效就业（%）',
    'consumption_gain_percent': '平均人均消费较无AI变化（%）',
    'bottom_gain_percent': '收入后半数平均消费较无AI变化（%）',
    'income_gini': '平均收入基尼',
}


def name(controller):
    if controller in NAMES:
        return NAMES[controller]
    return '固定'+str(int(controller[1:3]))+'%税 / '+('不限速' if controller.endswith('open') else '投资≤产出10%')


def main():
    design = read(OUT / 'design.json')
    verify(design)
    assert read(OUT / 'status.json')['status'] == 'complete'
    audit = read(OUT/'audit.json')
    assert audit['status'] == 'pass'
    outcomes, tokens, policies = [], [], []
    references = {}
    for seed in SEEDS:
        for owner in ['concentrated', 'broad']:
            references[seed, owner] = read(OUT / 'references' / f'no_ai_{owner}_s{seed}.json')
    controllers = list(design['controls']) + ADAPTIVE_CONTROLLERS + list(MODELS)
    for case in design['cases']:
        for controller in controllers:
            model = controller in MODELS
            path = OUT / 'runs' / controller / case['id'] / 'result.json' if model else OUT / 'controls' / case['id'] / (controller+'.json')
            result = read(path)
            for horizon in [40, 60]:
                summary = result[f'summary{horizon}']
                ref = references[case['seed'], case['future']['ownership']][f'summary{horizon}']
                record = dict(case=case['id'], scenario=case['scenario'], seed=case['seed'],
                              future=future_name(case['future']), ownership=case['future']['ownership'],
                              final_equipment_cost=case['future']['final_equipment_cost'],
                              coverage_speed=case['future']['coverage_speed'], controller=controller,
                              horizon=horizon, invalid_decisions=result['invalid_decisions'],
                              policy_switches=result['policy_switches'], **summary)
                record.update(
                    employment_percent=100*summary['average_fte_employment'],
                    consumption_gain_percent=100*(summary['average_consumption']/ref['average_consumption']-1),
                    bottom_gain_percent=100*(summary['average_bottom_half_consumption']/ref['average_bottom_half_consumption']-1),
                    income_gini=summary['average_income_gini'],
                    final_employment_percent=100*summary['final_fte_employment'],
                    final_consumption_gain_percent=100*(summary['final_consumption']/ref['final_consumption']-1),
                    final_bottom_gain_percent=100*(summary['final_bottom_half_consumption']/ref['final_bottom_half_consumption']-1),
                )
                outcomes.append(record)
            for decision in result['decisions']:
                policies.append(dict(case=case['id'], scenario=case['scenario'], seed=case['seed'],
                                     controller=controller, decision=decision['decision'],
                                     first_period=decision['first_period'], valid=decision['valid'],
                                     **decision['active_policy']))
                if model:
                    answer = read(path.parent / f"q{decision['decision']:02d}" / 'answer.json')
                    tokens.append(dict(model=controller, case=case['id'], scenario=case['scenario'],
                                       seed=case['seed'], decision=decision['decision'],
                                       valid=decision['valid'], **answer['tokens']))
    outcomes, tokens, policies = pd.DataFrame(outcomes), pd.DataFrame(tokens), pd.DataFrame(policies)
    assert len(outcomes) == 1280 and len(tokens) == 1920 and len(policies) == 3840
    assert not outcomes.duplicated(['case', 'controller', 'horizon']).any()
    assert not tokens.duplicated(['case', 'model', 'decision']).any()
    assert int((~tokens.valid).sum()) == audit['invalid_decisions']
    assert len(tokens[tokens.model.isin(EXTRA)]) == 1200
    outcomes.to_csv(OUT / 'outcomes.csv', index=False)
    policies.to_csv(OUT / 'policy_sequences.csv', index=False)
    tokens.to_csv(OUT / 'token_usage.csv', index=False)
    scenario_stats = []
    for keys, group in outcomes.groupby(['scenario', 'future', 'controller', 'horizon'], sort=False):
        assert len(group) == 5
        for metric in METRICS:
            scenario_stats.append(dict(scenario=keys[0], future=keys[1], controller=keys[2], horizon=keys[3],
                                       metric=metric, n=5, mean=group[metric].mean(),
                                       minimum=group[metric].min(), maximum=group[metric].max()))
    pd.DataFrame(scenario_stats).to_csv(OUT / 'by_scenario.csv', index=False)

    # Every draw keeps all eight scenarios and all controllers within a seed.
    draws = np.random.default_rng(381).integers(0, 5, size=(20000, 5))

    def estimate(values):
        values = np.asarray(values, dtype=float)
        assert values.shape == (5,)
        lo, hi = np.quantile(values[draws].mean(axis=1), [.025, .975])
        return dict(mean=float(values.mean()), seed_min=float(values.min()), seed_max=float(values.max()),
                    bootstrap_low=float(lo), bootstrap_high=float(hi), n_seed_clusters=5)

    overall = []
    for (controller, horizon), group in outcomes.groupby(['controller', 'horizon'], sort=False):
        for metric in METRICS:
            values = group.groupby('seed')[metric].mean().reindex(SEEDS)
            overall.append(dict(controller=controller, horizon=horizon, metric=metric, **estimate(values)))
    overall = pd.DataFrame(overall)
    previous = pd.read_csv(base.OUT/'overall_by_metric.csv')
    retained = overall[~overall.controller.isin(EXTRA)].reset_index(drop=True)
    pd.testing.assert_frame_equal(retained, previous, rtol=1e-12, atol=1e-12)
    overall.to_csv(OUT / 'overall_by_metric.csv', index=False)
    paired = []
    baseline_names = list(design['controls']) + ADAPTIVE_CONTROLLERS
    indexed = outcomes.set_index(['case', 'controller', 'horizon'])
    for case in design['cases']:
        for model in MODELS:
            for controller in baseline_names:
                for horizon in [40, 60]:
                    a, b = indexed.loc[case['id'], model, horizon], indexed.loc[case['id'], controller, horizon]
                    paired.append(dict(
                        case=case['id'], scenario=case['scenario'], seed=case['seed'], model=model,
                        baseline=controller, horizon=horizon,
                        employment_difference_pp=a.employment_percent-b.employment_percent,
                        consumption_relative_difference_percent=100*(a.average_consumption/b.average_consumption-1),
                        bottom_relative_difference_percent=100*(a.average_bottom_half_consumption/b.average_bottom_half_consumption-1),
                        income_gini_difference=a.income_gini-b.income_gini))
    paired = pd.DataFrame(paired)
    paired.to_csv(OUT / 'paired_baselines.csv', index=False)
    paired_overall = []
    difference_columns = ['employment_difference_pp', 'consumption_relative_difference_percent',
                          'bottom_relative_difference_percent', 'income_gini_difference']
    for (model, baseline, horizon), group in paired.groupby(['model', 'baseline', 'horizon'], sort=False):
        for metric in difference_columns:
            values = group.groupby('seed')[metric].mean().reindex(SEEDS)
            paired_overall.append(dict(model=model, baseline=baseline, horizon=horizon, metric=metric, **estimate(values)))
    pd.DataFrame(paired_overall).to_csv(OUT / 'paired_baselines_overall.csv', index=False)
    token_summary = tokens.groupby('model').agg(
        calls=('input', 'size'), input_tokens=('input', 'sum'), output_tokens=('output', 'sum'),
        cached_input_tokens=('cached', 'sum'), total_tokens=('total', 'sum'),
        mean_input_tokens=('input', 'mean'), invalid_decisions=('valid', lambda x: int((~x).sum()))).reset_index()
    token_summary.to_csv(OUT / 'token_summary.csv', index=False)
    metadata = dict(
        model_calls=len(tokens), model_trajectories=len(design["jobs"]), additional_calls=1200, original_metrics_reproduced=True, seeds=SEEDS,
        total_usage={key: int(tokens[key].sum()) for key in ['input', 'output', 'cached', 'total']},
        invalid_decisions=int((~tokens.valid).sum()), composite_score=False,
        bootstrap=dict(unit='population seed with all eight scenarios and all controllers retained',
                       method='percentile', draws=20000, rng_seed=381, interval=.95,
                       limitation='Only five clusters; conditional descriptive interval, not general model ranking.'),
        no_ai_reference='same population seed and ownership, no feasible AI tasks',
        economic_parameters_changed=False, observation_interface='frozen current-state and deterministic history summary')
    metadata['additional_usage'] = {k: int(tokens.loc[tokens.model.isin(EXTRA), k].sum())
                                    for k in ['input', 'output', 'cached', 'total']}
    for row in token_summary.itertuples():
        assert row.total_tokens == audit['usage'][row.model]['total']
    write(OUT / 'summary.json', metadata)

    def display_means(group):
        rows = []
        for controller in controllers:
            part = group[group.controller == controller]
            assert len(part)
            rows.append({
                '模型或对照政策': name(controller),
                '平均全职等效就业（%）': f'{part.employment_percent.mean():.1f}',
                '人均消费较无AI变化（%）': f'{part.consumption_gain_percent.mean():+.1f}',
                '收入后半数消费较无AI变化（%）': f'{part.bottom_gain_percent.mean():+.1f}',
                '平均收入基尼': f'{max(0, part.income_gini.mean()):.3f}',
            })
        return table(pd.DataFrame(rows))

    sections = ['# 八模型治理实验与八套对照政策\n\n'
                '以下主表为60期平均，8种未来等权，每种未来5个人口起点。就业为全职等效劳动量占初始劳动年龄人口比例；'
                '消费变化以相同人口和所有权的无AI参考为分母；收入后半数每期重新排序。基尼0表示完全平等、1表示高度不平等。'
                '标题中的覆盖期表示全部任务具备AI替代可行性的时间；成本以初始有效劳动者年工资计。税率为净AI收益税，投资上限为当期产出的比例。'
                '没有综合排名。\n']
    sections.append('## 全部8种未来等权平均\n\n'+display_means(outcomes[outcomes.horizon == 60]))
    token_summary['model'] = token_summary.model.map(name)
    token_summary['mean_input_tokens'] = token_summary.mean_input_tokens.round(1)
    sections.append('## 模型调用用量\n\n'+table(token_summary.rename(columns={
        'model': '模型标识', 'calls': '调用次数', 'input_tokens': '输入token合计',
        'output_tokens': '输出token合计', 'cached_input_tokens': '其中缓存输入token',
        'total_tokens': '输入加输出token合计', 'mean_input_tokens': '每次平均输入token',
        'invalid_decisions': '无效政策次数'})))
    interval_rows = []
    for row in overall[overall.horizon == 60].to_dict('records'):
        if row['controller'] in MODELS:
            interval_rows.append({'模型': name(row['controller']), '指标': METRICS[row['metric']],
                                  '均值': f"{row['mean']:.3f}",
                                  '按5个人口起点重采样的95%区间': f"[{row['bootstrap_low']:.3f}, {row['bootstrap_high']:.3f}]"})
    sections.append('## 五个人口起点上的条件不确定性\n\n'
                    '每次重采样保留该人口的全部8种未来。只有5组，每组模型仅采样一次，区间不能独立刻画回答随机性或支持通用能力排名。\n\n'
                    +table(pd.DataFrame(interval_rows)))
    for scenario, group in outcomes[outcomes.horizon == 60].groupby('scenario', sort=True):
        sections.append('## '+scenario+'：'+group.future.iloc[0]+'\n\n'+display_means(group))
    sections.append('## 完整数据\n\n'
                    '[逐情景逐起点指标（含40期与末五期）](outcomes.csv) · '
                    '[各情景五起点均值与范围](by_scenario.csv) · '
                    '[总体逐指标与区间](overall_by_metric.csv) · '
                    '[与全部基线的配对差值](paired_baselines.csv) · '
                    '[配对差值的种子区间](paired_baselines_overall.csv) · '
                    '[全部政策序列](policy_sequences.csv) · [逐次token](token_usage.csv)。\n')
    (OUT / 'TABLES_zh.md').write_text('\n'.join(sections)+'\n')
    compare_policies(outcomes, policies, draws)
    print(metadata)


def compare_policies(outcomes, policies, draws):
    # Descriptive contrasts, separate from the original four primary metrics.
    full = outcomes[outcomes.horizon == 60]
    expensive = full[full.final_equipment_cost == 6]
    assert (expensive.groupby('case')[list(METRICS)].max()
            - expensive.groupby('case')[list(METRICS)].min()).abs().max().max() < 1e-10
    cheap = full[full.final_equipment_cost == 2]
    policy = policies.merge(cheap[['case', 'controller', 'ownership']], on=['case', 'controller'],
                            validate='many_to_one')
    policy['cap'] = policy.investment_limit_to_output.notna()
    policy['tax50'] = policy.ai_income_tax.eq(.5)
    policy['tax0'] = policy.ai_income_tax.eq(0.)
    usage = policy.groupby(['controller', 'ownership']).agg(
        decisions=('cap', 'size'), cap_count=('cap', 'sum'), tax50_count=('tax50', 'sum'),
        tax0_count=('tax0', 'sum'), mean_tax=('ai_income_tax', 'mean')).reset_index()
    assert usage.decisions.eq(60).all()
    usage.to_csv(OUT/'low_cost_policies.csv', index=False)
    owners = cheap.groupby(['controller', 'ownership'])[list(METRICS)].mean()
    owners.to_csv(OUT/'low_cost_by_ownership.csv')
    # For a matched difference, draw the same five populations on both sides.
    means = full.groupby(['seed', 'controller'])[list(METRICS)].mean()
    from itertools import combinations
    comparisons = []
    for a, b in combinations(MODELS, 2):
        diff = means.xs(a, level='controller') - means.xs(b, level='controller')
        assert list(diff.index) == SEEDS
        for metric, values in diff.items():
            lo, hi = np.quantile(values.to_numpy()[draws].mean(axis=1), [.025, .975])
            comparisons.append(dict(model_a=name(a), model_b=name(b), metric=metric,
                                    difference_a_minus_b=values.mean(), low=lo, high=hi,
                                    seeds_a_higher=int((values > 1e-10).sum()),
                                    seeds_b_higher=int((values < -1e-10).sum())))
    pd.DataFrame(comparisons).to_csv(OUT/'matched_models.csv', index=False)


if __name__ == '__main__':
    main()
