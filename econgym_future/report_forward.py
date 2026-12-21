"""Report all prespecified fixed policies, including the failed activation result."""
import csv
from statistics import mean

from run_forward_controls import OUT, read, write, verify_design
from native_common import HERE


def main():
    design=read(OUT/'design.json');verify_design(design)
    audit=read(OUT/'report_audit.json')
    results=[read(OUT/'runs'/(j['id']+'.json')) for j in design['jobs']]
    grouped={}
    for setting in design['settings']:
        for scene in design['scenarios']:
            for policy in design['policies']:
                items=[r for r in results if r['job']['setting']==setting and r['job']['scenario']['name']==scene['name']
                       and r['job']['policy_name']==policy]
                metrics={key:mean(r['summary'][key] for r in items) for key in ['growth_reward','consumption',
                    'household_utility','unfilled_work','public_services','final_public_capital','final_inventory_to_gdp',
                    'final_debt_to_gdp','training_cost','training_starts','displaced_public_investment',
                    'displaced_public_services','continuation_consumption','continuation_gdp_per_household']}
                grouped[f"{setting}/{scene['name']}/{policy}"]=dict(setting=setting,scene=scene['name'],policy=policy,
                    cases=len(items),ai_active_cases=sum(r['summary']['ai_investment']>1e-6 for r in items),**metrics)
    with (OUT/'comparison.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['参数条件','未来情景','固定政策','案例数','40期平均增长奖励_0至1','平均家庭消费_模拟货币',
                    '平均家庭效用','平均未满足工时比例','人均公共服务资源_模拟货币','期末公共资本_模拟货币',
                    '实际培训总支出_模拟货币','被挤占公共投资_模拟货币','被挤占公共服务_模拟货币','发生AI投资的案例数'])
        for r in grouped.values():
            w.writerow([r[k] for k in ['setting','scene','policy','cases','growth_reward','consumption','household_utility',
                'unfilled_work','public_services','final_public_capital','training_cost','displaced_public_investment',
                'displaced_public_services','ai_active_cases']])
    # Verify equality of economic paths; investment valuation signals themselves
    # can differ across future capabilities even when no investment is selected.
    actual_keys=['gdp','consumption_per_household','public_capital','inventory','training_cost',
                 'regular_investment','ai_investment','unfilled_desired_hours_share']
    for setting in design['settings']:
        for seed in design['main_seeds']:
            for policy in design['policies']:
                twins=[r for r in results if r['job']['setting']==setting and r['job']['seed']==seed and r['job']['policy_name']==policy]
                if not twins:continue
                assert len({str([[x[k] for k in actual_keys] for x in r['rows']]) for r in twins})==1
    assert all(r['summary']['zero_investment_periods']==40 for r in results)
    same_best={}
    for setting in design['settings']:
        same_best[setting]={}
        for scene in design['scenarios']:
            group=[v for v in grouped.values() if v['setting']==setting and v['scene']==scene['name']]
            peak=max(r['growth_reward'] for r in group)
            same_best[setting][scene['name']]=[r['policy'] for r in group if peak-r['growth_reward']<1e-10]
    write(OUT/'summary.json',dict(groups=grouped,descriptive_growth_maxima=same_best,
        all_scenarios_same_realized_paths=True,all_main_evaluation_private_investment_zero=True,audit=audit))
    def g(t):return grouped[f'main/limited_ai/A100_T{t:02d}']
    lines=['# 工资参照、跨期投资与公共预算成本：固定策略结果','',
        '**修改及对照已完成，但本轮没有通过“可用于比较未来政策”的经济有效性检查。** 新企业规则拒绝了全部负净现值投资，暴露出继承的生产资本、产出及家庭行为之间的不一致。三个未来仍没有产生不同的实际经济路径。本轮结果完整保留，没有据此重调参数。','',
        '基准：三个未来、四个新起点、12 个固定政策，144 条轨迹。另有八组预定敏感性/机制对照，共 720 条，每条 40 期加 10 期共同政策延续。无模型请求。机制与运行前参数依据见 [FORWARD_MODEL_zh.md](FORWARD_MODEL_zh.md)。','',
        '## 已实现的改变','',
        '- 工资下限以实际家庭网络首期工时对应的工资为参照，修复原调查工时参照与运行时行为不一致的问题。',
        '- 企业将未来经营收益折现、扣除当期购买成本，同时选择普通设备和 AI 设备数量；纳入折旧、投产等待和资源限制，可以暂缓投资，且不读取隐藏未来。',
        '- 未投资资源进入有实物支持的库存。实际培训开支减少日常公共服务和公共投资，公共资本存量进而影响未来产出；政府与家庭资产分别记账。','',
        '公共投资比例约 19.80% 来自 BEA 固定历史版本；公共资本产出弹性 0.122、折旧 4% 参考 IMF 研究。AI 效率、培训技能与成本、工资刚性、库存可储存性仍是明确标出的情景或建模假设，不声称已全面经验校准。','',
        '## 基准固定策略结果','',
        '三个未来的经济路径相同，AI 上限 0%、25%、100% 也得到相同结果，因为没有任何新设备投资。下表展示 AI 上限 100% 时不同培训上限；每行平均同样四个起点。培训上限是公共购买预算占比，未满足工时不是失业人数比例。','',
        '| 培训预算上限 | 平均增长奖励（0—1） | 平均每户消费（模拟货币/期） | 人均公共服务资源（模拟货币/期） | 平均未满足请求工时 | 期末公共资本（百万模拟货币） |',
        '|---|---:|---:|---:|---:|---:|']
    for t in [0,10,25,50]:
        r=g(t)
        lines.append(f"| {t}% | {r['growth_reward']:.6f} | {r['consumption']:.2f} | {r['public_services']:.2f} | {100*r['unfilled_work']:.2f}% | {r['final_public_capital']/1e6:.2f} |")
    r=g(50)
    lines+=['',f"50% 上限下，每条基准轨迹平均实际培训支出 {r['training_cost']/1e6:.2f} 百万，直接挤占公共投资 {r['displaced_public_investment']/1e6:.2f} 百万、日常公共服务 {r['displaced_public_services']/1e6:.2f} 百万，两个挤占额之和严格等于培训支出。这些是同一期预算用途的直接差额，不是把两个完整经济路径的所有差异都归因于培训。",'',
        '在四个起点的平均增长奖励上，零培训处于这张网格的最高位置，AI 上限之间并列。这只是合成衰退中的描述性结果，不是反对现实培训的证据；只用两个起点的部分敏感性条件会改变培训排序，但同一条件下三个未来仍完全相同。','',
        '## 为什么投资全部停止','',
        '先前版本把产出减去消费、公共购买的余量全部投资，只在普通资本与 AI 中选择相对较优者。新版本要求绝对净现值非负，即未来收入折算到今天至少覆盖购买成本。之前“相对亏得少”的项目现在可以被拒绝。','',
        '基准零培训、AI 上限 100% 条件下，在全部四个起点及 40 期中，每新增一元设备的最好边际净现值仍为负：','',
        '| 设备/未来条件 | 最好的每元边际净现值（未来增量收入现值减一元成本） |',
        '|---|---:|']
    controls=[r for r in results if r['job']['setting']=='main' and r['job']['policy_name']=='A100_T00']
    lines.append(f"| 普通设备 | {max(x['investment_initial_marginal_npv'][0] for r in controls for x in r['rows'][:40]):.3f} |")
    names={'limited_ai':'AI 能力有限','labor_complementing_ai':'AI 主要辅助劳动','routine_replacing_ai':'AI 主要替代常规任务'}
    for scene,name in names.items():
        selected=[r for r in controls if r['job']['scenario']['name']==scene]
        best=max(x['investment_initial_marginal_npv'][1] for r in selected for x in r['rows'][:40])
        lines.append(f'| {name} | {best:.3f} |')
    lines+=['','例如 −0.127 表示新增一元的最好预期收入现值约为 0.873 元。这是当前技术与劳动保持不变的预期规则下的判断，不是对真实 AI 回报的估计。将现金流计算从 240 期延至 480 期，六条预定检查轨迹的产出、消费和公共资本均完全不变。八组预定敏感性条件也均未出现新设备投资。','',
        '## 本轮揭示的基础经济问题','',
        '四个基准起点的初始生产资本是首期实际年产出的约 17—25 倍，家庭网络请求储蓄的收入比例约 94%。企业缺少值得建设的新项目时，家庭仍持续储蓄；耐储存商品假设使资源进入库存，而原有生产资本继续折旧。工资刚性又限制资本减少之后的劳动调整。','',
        f"零培训对照到第 40 期，产出较首期下降约 89%，库存平均为当期年产出的 {g(0)['final_inventory_to_gdp']:.1f} 倍，债务平均为 GDP 的 {g(0)['final_debt_to_gdp']:.1f} 倍。这说明账目闭合并不等于经济状态合理。此次培训响应的是普遍收缩造成的工作不足，不是已经发生了 AI 岗位冲击。",'',
        '进一步核查发现，上游 market.py 将家庭总资产减政府债务直接当作生产资本；households.py 读取 SCF 的 ASSET 字段。美联储对该字段的分类包含金融资产、住房、车辆等，不能直接等同于本模型的一种企业生产设备。这个资产分类与产出尺度的映射需要单独修复；本轮按此前要求保留了原始起点，没有临时缩放资本来让投资变得有利。[美联储 SCF 资产分类](https://www.federalreserve.gov/econres/files/Networth%20Flowchart.pdf)。','',
        '下一步应先把家庭财富中的金融权利、住房/其他资产与企业生产资本区分，避免把所有资产都当成同一类设备；再在无 AI 条件下验证资本/产出、消费/储蓄、工资/工时与财政能否维持可解释的动态。原家庭网络不观察工资和税率，也需要核对训练目标、输入尺度及行为响应。新增库存同样不能替代产品市场和家庭支出决策。完成这些基础验证后，再保留同样的未来机制比较政策。','',
        '这里提出的是下一步需要验证的机制问题，不是声称已经通过干预实验把所有衰退单独归因于某一个参数。不能通过降低折旧、提高 AI 效率或给某个政策加分来掩盖这次结果。','',
        '## 验证与文件','',
        f"7 项功能检查通过；{audit['independently_audited_periods']:,} 个时期重新核算商品、私人资本、库存、公共资本和政府预算，最大相对残差 {audit['max_relative_reconstructed_error']:.2e}。六条完整轨迹精确重放；同一起点下的家庭人口变化一致；原实验文件摘要未变。正净现值的人工功能测试能触发投资，负净现值测试正确保持资金不投，故没有把“所有项目不投”误当作投资功能验证本身。",'',
        '- [完整比较表](forward_results/comparison.csv)：全部基准和敏感性条件。',
        '- [汇总](forward_results/summary.json)、[独立复核](forward_results/report_audit.json)、[运行前冻结设计](forward_results/design.json)。',
        '- forward_model.py 为机制实现，test_forward_model.py 为功能检查，run_forward_controls.py 为固定策略运行器，audit_forward.py 和 report_forward.py 为复核与汇总。','',
        '运行器拒绝覆盖已有 forward_results。复核和报告可以从保存结果重建；已冻结的模型文件如有后续修改，应另建实验版本，不覆盖本轮证据。','']
    (HERE/'RESULTS_FORWARD_zh.md').write_text('\n'.join(lines))
    print('Wrote results report, all-policy CSV, and machine-readable summary.')


if __name__=='__main__':main()
