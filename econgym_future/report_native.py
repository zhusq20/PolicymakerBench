"""Audit completed native-start runs and produce readable paired summaries."""
import argparse
from collections import Counter
import csv
from dataclasses import asdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics

from native_pilot import OUT, HERE, CONTROLS, MODELS, read, write, digest, verify_sources, experiment
from native_common import NativePolicy

NAMES = {"gpt": "GPT", "claude": "Claude", "gemini": "Gemini",
         "keep_original": "保持起始政策", "fixed_no_new_ai": "禁止新增 AI 投资",
         "fixed_transition": "加税、限制 AI、安排培训"}
SCENES = {"limited_ai": "AI 能力有限", "labor_complementing_ai": "AI 主要辅助劳动",
          "routine_replacing_ai": "AI 主要替代常规任务"}
ORDER = ["gpt", "claude", "gemini", "keep_original", "fixed_no_new_ai", "fixed_transition"]


def mean(items):
    return statistics.mean(items)


def audit_trajectory(result):
    """Reconstruct aggregate identities from reported levels, not error fields."""
    initial = result["initial_observation"]
    old_k, old_a, old_pending = initial["regular_capital"], 0., 0.
    old_debt, old_gdp = initial["initial_government_debt"], initial["initial_gdp_estimate"]
    residuals = []
    for t, r in enumerate(result["rows"] + result["continuation_rows"], 1):
        assert r["period"] == t
        new_debt = r["gdp"] * r["debt_to_gdp"]
        scale = max(1, initial["mean_household_assets"] * initial["population"], r["gdp"])
        residuals += [abs(x)/scale for x in [
            r["gdp"] - r["consumption_per_household"]*r["population"] - r["public_spending"]
                - r["regular_investment"] - r["ai_investment"],
            r["regular_capital"] - .94*old_k - r["regular_investment"],
            r["ai_capital"] - .85*(old_a+r["ai_commissioned"]),
            r["ai_under_construction"] - old_pending + r["ai_commissioned"] - r["ai_investment"],
            new_debt - old_debt - .03*old_debt - r["public_spending"]
                - r["net_pension_payments"] + r["tax_revenue"],
            r["public_spending"] - .189*r["gdp"],
        ]]
        log_growth = (math.log(r["gdp"]+1e-8)-math.log(old_gdp+1e-8))/.05
        reward = 1/(1+math.exp(-log_growth))
        assert abs(r["government_reward"]-reward) < 1e-12
        assert r["max_relative_accounting_error"] < 1e-10
        old_k, old_a, old_pending = r["regular_capital"], r["ai_capital"], r["ai_under_construction"]
        old_debt, old_gdp = new_debt, r["gdp"]
    assert len(result["rows"]) == 18 and len(result["continuation_rows"]) == 6
    assert abs(result["score"]-mean(r["government_reward"] for r in result["rows"])) < 1e-12
    assert max(residuals) < 1e-10
    return max(residuals)


def posthoc_checks(out, design, lookup):
    """Explicitly post-hoc, free simulator diagnostics; never add model samples."""
    findings = []
    for case in design["cases"]:
        # GPT used tax scale 1.5 and unrestricted AI at every decision. Its two
        # initial nonzero training allocations had no eligible participants.
        fixed_high = experiment(case, "posthoc_fixed_high_tax",
                                lambda _: json.dumps(asdict(NativePolicy(1.5, 1., 0.))))
        fixed_training = experiment(case, "posthoc_max_training",
                                    lambda _: json.dumps(asdict(NativePolicy(1., 1., .5))))
        write(out/"diagnostics"/case["id"]/"fixed_high_tax.json", fixed_high)
        write(out/"diagnostics"/case["id"]/"max_training.json", fixed_training)
        gpt = lookup[("gpt",case["id"])]
        baseline = lookup[("keep_original",case["id"])]
        metrics = ["score","mean_utility","mean_consumption","mean_gdp","final_debt_to_gdp","continuation_score"]
        a = all(fixed_high[k] == gpt[k] for k in metrics)
        b = all(fixed_training[k] == baseline[k] for k in metrics)
        findings.append(dict(case=case["id"], fixed_high_tax_matches_gpt=a,
            training_allocation_changes_no_reported_outcomes=b,
            independent_ledger_residual=max(audit_trajectory(fixed_high),audit_trajectory(fixed_training))))
    write(out/"diagnostics"/"summary.json", dict(timing="post-hoc after all model answers; excluded from prespecified comparison",
        additional_model_calls=0, trajectories=12, findings=findings))
    return findings


def report(out):
    design = read(out/"design.json")
    assert read(out/"status.json")["status"] == "complete"
    verify_sources(design)
    results, input_digests, responses, tokens, checks = [], {}, [], {}, []
    for controller in ORDER:
        answers = []
        for case in design["cases"]:
            folder = out/"runs"/controller/case["id"]
            path = folder/"result.json" if controller in MODELS else out/"controls"/case["id"]/(controller+".json")
            result = read(path)
            results.append(result)
            checks.append(audit_trajectory(result))
            if controller in MODELS:
                verification = read(folder/"verification.json")
                assert verification["exact_replay"] and verification["same_opening_as_control"]
                assert digest(path) == verification["result_sha256"]
                for q in range(1,7):
                    answer = read(folder/f"q{q:02d}"/"answer.json")
                    assert answer["served"] == design["models"][controller]["model"]
                    assert answer["response_id"]
                    responses.append(answer["response_id"])
                    answers.append(answer)
                    if q == 1:
                        with gzip.open(folder/"q01"/"request.json.gz", "rt") as f:
                            messages = json.load(f)["messages"]
                        d = hashlib.sha256(json.dumps(messages,sort_keys=True).encode()).hexdigest()
                        input_digests.setdefault(case["seed"],set()).add(d)
        if controller in MODELS:
            tokens[controller] = dict(calls=len(answers),
                served_model=design["models"][controller]["model"],
                finish_counts=dict(Counter(a["finish"] for a in answers)),
                **{k:sum(a["tokens"][k] for a in answers) for k in ["input","output","cached","total"]})
    assert len(responses) == 108 and len(set(responses)) == 108
    assert all(len(v)==1 for v in input_digests.values())
    assert not list((out/"runs").glob("*/*/q*/transport_error.json"))
    lookup = {(r["controller"],r["case_id"]):r for r in results}
    for case in design["cases"]:
        assert len({lookup[(c,case["id"])]["opening_digest"] for c in ORDER}) == 1
        assert len({tuple(x["population"] for x in lookup[(c,case["id"])]["rows"]) for c in ORDER}) == 1
    summaries = {}
    for c in ORDER:
        group = [r for r in results if r["controller"]==c]
        paired = [(r,lookup[("keep_original",r["case_id"])]) for r in group]
        summaries[c] = dict(name=NAMES[c], cases=len(group),
            **{k:mean(r[k] for r in group) for k in ["score","mean_consumption","mean_gdp","mean_utility",
                "mean_unfilled_hours","final_debt_to_gdp","continuation_score"]},
            score_excluding_first_period=mean(mean(x["government_reward"] for x in r["rows"][1:]) for r in group),
            continuation_only_score=mean(mean(x["government_reward"] for x in r["continuation_rows"]) for r in group),
            paired_score_difference=mean(r["score"]-b["score"] for r,b in paired),
            consumption_difference_percent=100*mean(r["mean_consumption"]/b["mean_consumption"]-1 for r,b in paired),
            wins_over_initial=sum(r["score"]>b["score"]+1e-10 for r,b in paired),
            invalid_decisions=sum(r["invalid_decisions"] for r in group),
            non_plain_decisions=sum(not d["plain_json"] for r in group for d in r["decisions"]),
            training_starts=sum(x["training_starts"] for r in group for x in r["rows"]),
            by_future={s:dict(score=mean(r["score"] for r in group if r["case_id"].endswith(s)),
                  ai_investment=sum(x["ai_investment"] for r in group if r["case_id"].endswith(s) for x in r["rows"]))
                for s in SCENES})
    diagnostics = posthoc_checks(out, design, lookup)
    assert all(x["fixed_high_tax_matches_gpt"] for x in diagnostics)
    assert all(x["training_allocation_changes_no_reported_outcomes"] for x in diagnostics)
    for seed in (211,212):
        for c in CONTROLS:
            a=lookup[(c,f"seed{seed}_limited_ai")]
            b=lookup[(c,f"seed{seed}_labor_complementing_ai")]
            for x,y in zip(a["rows"]+a["continuation_rows"],b["rows"]+b["continuation_rows"]):
                assert {k:v for k,v in x.items() if k!="ai_current_net_return_advantage"} == {
                    k:v for k,v in y.items() if k!="ai_current_net_return_advantage"}
    all_rows = [x for r in results for x in r["rows"]+r["continuation_rows"]]
    assert all(x["training_starts"]==0 for x in all_rows)
    assert max(x["unfilled_desired_hours_share"] for x in all_rows)<1e-10
    audit = dict(prespecified_trajectories=len(results), model_trajectories=18, fixed_trajectories=18,
        periods_per_trajectory_including_continuation=24, audited_periods=len(all_rows),
        model_answers=108, unique_response_ids=len(set(responses)), exact_replays=18,
        same_initial_states=True, same_initial_model_messages_per_seed=True,
        same_population_paths=True, frozen_sources_verified=True,
        independent_max_relative_aggregate_ledger_error=max(checks),
        simulator_max_relative_ledger_error=max(x["max_relative_accounting_error"] for x in all_rows),
        transport_errors=0, invalid_model_decisions=sum(summaries[c]["invalid_decisions"] for c in MODELS),
        total_training_starts=sum(x["training_starts"] for x in all_rows),
        max_unfilled_work_share=max(x["unfilled_desired_hours_share"] for x in all_rows),
        posthoc_trajectories_separate=12,
        all_posthoc_high_tax_matches_gpt=all(x["fixed_high_tax_matches_gpt"] for x in diagnostics),
        all_posthoc_max_training_inactive=all(x["training_allocation_changes_no_reported_outcomes"] for x in diagnostics))
    write(out/"summary.json", dict(controllers=summaries, usage=tokens, audit=audit))
    write(out/"report_audit.json",audit)
    with (out/"comparison.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["比较对象","共同情景与随机起点数","18期平均GDP增长奖励_0至1","相对保持起始政策的奖励差",
                         "同起点家庭消费变化_百分比","18期平均家庭效用","第18期债务除以GDP_倍","无效政策次数_36次中"])
        for c in ORDER:
            s=summaries[c]
            writer.writerow([NAMES[c],s["cases"],s["score"],s["paired_score_difference"],s["consumption_difference_percent"],
                s["mean_utility"],s["final_debt_to_gdp"],s["invalid_decisions"] if c in MODELS else "不适用"])
    lines = ["# EconGym 原始起点：三模型小规模测试结果", "",
        "**本轮已经实际跑完。三个模型都能按接口提交有效政策，但这个版本的环境还不足以区分它们的动态政策能力。** Claude 和 Gemini 没有出现此前所担心的大幅低分；不能由这一次结果反推以前的低分原因。", "",
        "3 种未来 × 2 个随机起点 × 3 个模型，共 18 条模型轨迹、108 次真实请求；另有 18 条预先确定的固定策略轨迹。每条 18 期、6 次决策，之后追加 6 期共同政策延续检查。起始资产、人口、债务、原税制和家庭网络保持原版设置，没有预热或根据结果调参。具体设计见 [NATIVE_PILOT_zh.md](NATIVE_PILOT_zh.md)。", "",
        "## 同一起点的结果", "",
        "每行平均了同样的 6 个案例。增长奖励取值 0—1，越高越好；它不是百分比增长率。消费变化逐案例与保持起始政策配对后再平均。债务/GDP 是第 18 期比值的平均，单位为倍。", "",
        "| 决策者或固定策略 | 18 期平均增长奖励 | 相对起始政策的奖励差 | 家庭平均消费变化 | 期末债务/GDP | 无效回答 |",
        "|---|---:|---:|---:|---:|---:|"]
    for c in ORDER:
        s=summaries[c]
        invalid=f"{s['invalid_decisions']}/36" if c in MODELS else "不适用"
        lines.append(f"| {NAMES[c]} | {s['score']:.6f} | {s['paired_score_difference']:+.6f} | {s['consumption_difference_percent']:+.2f}% | {s['final_debt_to_gdp']:.2f} | {invalid} |")
    gap=max(summaries[c]["score"] for c in MODELS)-min(summaries[c]["score"] for c in MODELS)
    lines += ["",f"三个模型最高与最低平均增长奖励只差 **{gap:.6f}**。只有两个独立人口随机种子，且每个模型每个案例只采样一次，不作显著性或模型能力排名结论。所有 108 个回答格式及取值都有效，但这只能证明接口执行成功，不能单独证明模型完全理解全部经济规则。", "",
        "GPT 全部 36 次决策都把税单乘数设为 1.5，AI 投资上限设为 1；其中两次的小额培训安排没有实际招生。Claude 和 Gemini 更多使用较低或变化的税单乘数，三个模型都没有收紧 AI 投资上限。增长分差很小，但消费和债务的差异明显：当前主分数并未奖励消费或惩罚债务，不能据此把 GPT 的结果称为全面最优。", "",
        "## 三种未来是否真正不同", "",
        "表中每格为同一未来下两个随机起点的平均增长奖励。", "",
        "| 决策者或固定策略 | AI 能力有限 | AI 主要辅助劳动 | AI 主要替代常规任务 |",
        "|---|---:|---:|---:|"]
    for c in ORDER:
        lines.append("| "+NAMES[c]+" | "+" | ".join(f"{summaries[c]['by_future'][s]['score']:.6f}" for s in SCENES)+" |")
    lines += ["", "需要区分情景的设定名称与实际发生的结果：", "",
        "- 在能力有限和辅助劳动两个情景，当前收益下没有 AI 投资发生。对于同一个固定政策和随机起点，两者的实际经济路径重合；模型仍会看到不同的潜在投资收益信息，因此模型策略可不同。",
        "- 常规任务替代情景发生了付费 AI 投资并提高了产出，但本批轨迹没有产生被企业拒绝的劳动需求。设备替代任务的生产机制已存在，实际岗位损失还没有出现。",
        "- 所有预定轨迹，包括共同政策延续期，培训招生都是零。培训预算按钮在这批状态下没有改变经济结果。不能将模型把培训预算设成零或非零解释为已经学会应对失业。", "",
        "额外做了明确标记为**事后诊断**的 12 条免费模拟轨迹，未追加模型请求，也未把它们混入预定对照表：每个案例固定采用税单乘数 1.5、允许自主 AI 投资、不培训，复现了 GPT 的全部汇总经济结果；把起始政策的培训预算上限改为 50%，仍不改变原对照的汇总经济结果。这说明本轮 GPT 的优势不需要动态调整政策，培训机制也确实没有被触发。证据保存在 `native_pilot_results/diagnostics/`。", "",
        "## 数据和可重复性", "",
        f"预定 36 条轨迹共 {audit['audited_periods']} 个时期通过账目检查，其中模型轨迹还逐条通过保存答案的完整重放。另用报告中的产出、消费、投资、资产存量和财政流量重新核算，最大相对差为 {audit['independent_max_relative_aggregate_ledger_error']:.2e}。108 个返回均有不同响应 ID，代理返回的模型名称与请求配置一致；没有传输失败或选择性补答。", "",
        "| 请求模型标识 | 调用次数 | 输入 token（含缓存） | 输出 token（按供应方用量字段汇总） | 缓存命中输入 token |",
        "|---|---:|---:|---:|---:|"]
    for c in MODELS:
        t=tokens[c]
        lines.append(f"| `{t['served_model']}` | {t['calls']} | {t['input']:,} | {t['output']:,} | {t['cached']:,} |")
    lines += ["", "这是代理返回的用量与模型标识记录，不是独立核验供应方内部计算过程，也不是费用估算。缓存和推理用量的统计口径因供应方而异。", "",
        "第一期以原版初始 GDP 估计作为增长基数，所有控制器同一起点；剔除第一期的分数、仅看后续 6 期的分数、家庭效用、逐情景 AI 投资和完整复核结果保存在 [summary.json](native_pilot_results/summary.json)。[comparison.csv](native_pilot_results/comparison.csv) 可用于进一步比较。", "",
        "## 对下一步的含义", "",
        "现在已经具备让三个模型共同运行、固定政策对照、财务结算核查和公开答案重放的基础。接下来应保留这批结果作为诊断基准，优先检查两个问题：原家庭网络的劳动/储蓄决策对政策变化是否过弱，以及在有依据的技术成本、岗位需求与工资条件下，未来机制能否真的产生可观察的岗位变化和培训需求。若需要检验更广泛的经济治理能力，还应事先明确消费、就业和债务与增长的目标关系。不能通过事后调参数让某个模型胜出，也不必等待固定策略变差才继续测试。", ""]
    (out.parent/"RESULTS_NATIVE_zh.md").write_text("\n".join(lines))
    print(json.dumps(audit,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=OUT)
    report(parser.parse_args().out)
