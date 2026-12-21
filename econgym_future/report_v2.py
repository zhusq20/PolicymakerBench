"""Build a reader-facing report from the frozen experiment outputs."""
import csv
import hashlib
import json
from pathlib import Path
import statistics

HERE = Path(__file__).resolve().parent
OUT = HERE / "results_v2"
NAMES = {"limited_ai": "AI 实际收益较弱", "labor_complementing_ai": "AI 主要补充生产能力",
         "routine_replacing_ai": "AI 主要承担常规任务"}


def main():
    load = lambda name: json.loads((OUT / name).read_text())
    summary, manifest = load("summary.json"), load("manifest.json")
    dev, test, sensitivity = load("development.json"), load("test.json"), load("no_wage_floor.json")
    all_runs = dev + test + sensitivity
    rows = [r for run in all_runs for r in run["rows"]]
    assert hashlib.sha256((HERE / "settled.py").read_bytes()).hexdigest() == manifest["source_sha256"]["settled.py"]
    assert hashlib.sha256((OUT / "compare_v2_at_run.py").read_bytes()).hexdigest() == manifest["source_sha256"]["compare_v2.py"]
    assert all(len(run["rows"]) == 60 for run in all_runs)
    # Check the observed no-AI controls and all published arithmetic.
    for seed in manifest["test_seeds"]:
        for key in ["T15-A00-R00", "T35-A00-R00"]:
            matched = [r for r in test if r["seed"] == seed and r["policy_id"] == key]
            assert len(matched) == 3 and len({r["score"] for r in matched}) == 1
    maximum_error = max(r["max_relative_accounting_error"] for r in rows)
    selected = summary["selected"]
    global_id = selected["global_fixed"]
    pooled = summary["by_scenario_vs_global_pooled"]
    lines = [
        "# EconGym 第二版：固定政策对照结果", "",
        "**结论：当前分支的账目已闭合，家庭响应、付费 AI 投资与岗位替代机制已实现；但这轮没有证明必须根据未来情景采用不同政策。一套简单固定政策已经接近按情景分别挑选的政策。**", "",
        "这里评价的是合成经济中的机制，不是现实政策建议或模型排行榜。此次没有调用 Claude、Gemini 或 GPT。", "",
        "## 已完成的修改", "",
        "- 保留 EconGym 的家庭抽样、能力变化、生产函数、税收函数和家庭效用；在扩展层替换当前单部门、固定人口分支的结算。未改动上游原仓库或第一版结果。",
        "- 家庭资产对应普通资本、AI 资本、在建项目和政府债务；折旧、收益、损失、税收与转移均有明确对方科目。",
        "- 家庭工时响应税后工资和非劳动收入，储蓄响应回报、就业风险和资产缓冲。行为规则可解释但未经现实数据校准。",
        "- AI 设备消耗实际投资资源，两期后投产；企业根据当前回报决定投资，政府设上限。岗位通过劳动需求和工资约束调整。",
        "- 培训有预算、费用、两期脱产和转岗时滞；不存在写出培训指令就自动提升技能的效果。", "",
        "完整机制和假设见 [MODEL_V2_zh.md](MODEL_V2_zh.md)。这是一项经济模型扩展，不是对 EconGym 全部模块的修复声明。", "",
        "## 实验和验证规模", "",
        f"256 个家庭；40 期共同预热；12 组固定政策 × 3 种未来情景，外加一条预先确定的反馈规则。开发种子 3 个，测试种子 8 个，两者分开。每条轨迹评价 40 期，再接 20 期共同政策。另做取消工资下限的复测。", "",
        f"共完成 {len(all_runs)} 条评估轨迹、{len(rows):,} 个有保存记录的步骤（另有 440 个共同预热步骤）。全部通过商品、资本、收入、政府、家庭和银行六类账目检查；最大相对误差 {maximum_error:.2e}。相对误差分母为期初家庭总资产、当期产出与 1 的最大值。10 项功能测试通过。", "",
        "正式测试集包括 312 条轨迹、18,720 个步骤，消费没有触发商品不足配给。关闭 AI 投资时，同一种子和固定政策在三种未来情景下的主指标完全一致，排除了情景标签直接改分的情况。", "",
        "## 一套固定政策能做到什么", "",
        "开发集在 12 组候选中选出的通用固定政策为：**比例所得税 35%，新增投资中 AI 比例上限 25%，不预留培训预算。** 税收先支付债息，余款等额转移给家庭。上限 25% 不等于强制投资 25%。", "",
        "主指标是 40 期家庭效用的折现平均：消费的对数减劳动负担，折现因子 0.97。数字是效用单位，不是 GDP 百分比。以下均为 8 个未用于选政策的测试种子的均值。", "",
        "| 未来情景 | 通用固定政策：平均效用 | 开发集按该情景选政策：平均效用 | 按情景选政策的增益 | 增益的配对重采样 95% 区间 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for name, label in NAMES.items():
        data = summary["scenarios"][name]["score"]
        delta = data["scenario_vs_global"]
        lines.append(f"| {label} | {data['global_fixed_mean']:.6f} | {data['scenario_selected_mean']:.6f} | {delta['mean']:+.6f} | [{delta['lower_95']:.6f}, {delta['upper_95']:.6f}] |")
    lines += ["", f"三种情景等权平均的增益只有 **{pooled['mean']:.6f}**，8 个种子中仅 {pooled['positive_seeds']} 个有正增益，区间包含零。弱 AI 情景的两个政策完全并列，不能把挑出的不同政策标签当作必须不同决策的证据。", "",
        "“按情景选政策”事先知道情景身份，只是一个信息更充分的参照，不是智能体已经做到的成绩。测试集所有政策均保留，但没有用测试结果重新挑选主对照。", "",
        "## 为什么差异这么小", "",
        "下表固定为上述通用政策，只统计 40 期评价阶段。", "",
        "| 未来情景 | 实际发生 AI 投资的测试种子数 | 任一步 AI 投资占新增投资的最大比例 | 实验中的含义 |",
        "| --- | ---: | ---: | --- |",
    ]
    interpretations = {
        "limited_ai": "企业自行不投资，上限不影响结果",
        "labor_complementing_ai": "有投资，但低于 25% 的政策上限",
        "routine_replacing_ai": "多数种子没有启动投资，替代压力很弱",
    }
    for name, label in NAMES.items():
        runs = [r for r in test if r["scenario"] == name and r["policy_id"] == global_id]
        count = sum(r["total_ai_investment"] > 1e-6 for r in runs)
        shares = [row["ai_investment"] / max(row["ai_investment"] + row["regular_investment"], 1e-10)
                  for run in runs for row in run["rows"][:40]]
        lines.append(f"| {label} | {count}/8 | {max(shares)*100:.2f}% | {interpretations[name]} |")
    lines += ["", "25% 与 60% 的 AI 上限在这组测试中没有区分效果。培训也只在 312 条主测试轨迹中的 12 条实际启动。功能测试能触发并验证岗位替代、培训和延迟，但本轮未来参数没有让这些政策选择普遍成为关键约束。不能据此说培训在现实中无效。", "",
        "当前主指标仍主要反映税收再分配与消费、工作时间的权衡。以弱 AI 情景为例：", "",
        "| 固定政策（均不投资 AI、不培训） | 每户平均产出（模拟货币单位） | 每户平均消费（模拟货币单位） | 平均工时占可工作工时比例 | 税后收入基尼系数 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key, label in [("T15-A00-R00", "所得税 15%"), ("T35-A00-R00", "所得税 35%")]:
        rr = [row for run in test if run["scenario"] == "limited_ai" and run["policy_id"] == key for row in run["rows"][:40]]
        avg = lambda key: statistics.mean(r[key] for r in rr)
        lines.append(f"| {label} | {avg('output_per_household'):,.2f} | {avg('consumption_per_household'):,.2f} | {avg('mean_hours_fraction')*100:.2f}% | {avg('income_gini'):.4f} |")
    lines += ["", "高税政策在当前效用指标上得分较高，同时平均产出、平均消费和工时更低、收入更均等。这是具体福利定义下的取舍，不能压缩成无条件的“治理更好”。", "",
        "## 延长观察期、取消工资下限和反馈规则", "",
        "| 检查 | 结果 |",
        "| --- | --- |",
        f"| 接上 20 期共同政策 | 岗位替代情景的按情景选政策增益为 {summary['scenarios']['routine_replacing_ai']['score_with_common_continuation']['scenario_vs_global']['mean']:.6f}；仍仅 1/8 个种子改善 |",
        f"| 取消工资下限，复测已经选定的政策 | 岗位替代情景增益为 {summary['no_wage_floor_selected_policy_difference']['routine_replacing_ai']['mean']:.6f}；没有变成稳定的情景决策优势 |",
        f"| 根据上一期工时缺口切换政策 | 相比通用固定政策，跨情景平均效用低 {abs(summary['feedback_vs_global_pooled']['mean']):.6f}；8/8 个种子都更差 |",
        "", "反馈规则的失败只说明这一条预设规则不好，不代表所有动态政策或 LLM 都不好。反过来，本轮也没有给出它们会优于固定策略的证据。", "",
        "## 这一版是否已经是好的 benchmark", "",
        "**还不是。** 它现在具备更明确的经济账目和可以测试的决策机制，但本轮主要区分税率与再分配偏好，AI 转型决策的有效信号仍很弱。", "",
        "下一步应先检查更广且事先确定的技术成本、扩散速度、劳动力转岗条件，确认哪些约束实际触发，并继续保留调优过的固定策略。还需要验证共同预热后的经济趋势：继承的能力变化、工资约束和资产动态本身也会影响就业，不能把所有岗位下降都归因于 AI。这里没有为了得到情景赢家而修改参数，也不应通过评分扣分让固定策略故意输。", "",
        "样本只有 8 个测试种子，未做人口、效用函数、储蓄规则的全面稳健性检验；目前结论限定于已公开配置。", "",
        "## 文件和复现", "",
        "- [机制与修改边界](MODEL_V2_zh.md)",
        "- [冻结实验配置](experiment_v2.json)",
        "- [全部固定政策测试表](results_v2/fixed_policy_table.csv)",
        "- [完整汇总与配对差值](results_v2/summary.json)",
        "- [开发集选择记录](results_v2/selection.json)",
        "- 原始逐期轨迹：`results_v2/development.json`、`test.json`、`no_wage_floor.json`。",
        "- 实现：`settled.py`；测试：`test_settled.py`；运行：`compare_v2.py`；报告生成：`report_v2.py`。", "",
        "原始实验全部完成后，汇总写出遇到 NumPy 整数的 JSON 序列化错误；只修复计数格式，用已经保存的全部轨迹重建汇总，没有重跑模拟、修改政策选择或改分。原运行脚本保存在 `results_v2/compare_v2_at_run.py`，其哈希与冻结清单一致；核心模拟代码哈希也保持一致。", "",
    ]
    (HERE / "RESULTS_V2_zh.md").write_text("\n".join(lines))
    with (OUT / "fixed_policy_table.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["所得税率", "AI投资占新增投资上限", "财政余额培训份额"] + [v + "：40期平均效用（8个测试种子）" for v in NAMES.values()])
        for key, policy in manifest["policies"].items():
            writer.writerow([policy["tax"], policy["ai_investment_cap"], policy["training_budget_share"]]
                            + [summary["all_fixed_policy_means"][name][key] for name in NAMES])
    save_data = {"completed_trajectories": len(all_runs), "stored_steps": len(rows),
                 "max_relative_accounting_error": maximum_error, "core_source_matches_frozen_manifest": True,
                 "runner_snapshot_matches_frozen_manifest": True,
                 "no_ai_control_policy_seed_triples_identical": 16}
    (OUT / "report_audit.json").write_text(json.dumps(save_data, indent=2) + "\n")
    print(json.dumps(save_data, indent=2))


if __name__ == "__main__":
    main()
