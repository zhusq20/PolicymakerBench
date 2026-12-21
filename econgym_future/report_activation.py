"""Audit and export the saved mechanism experiments without model calls."""
import csv
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
OUT=HERE/"activation_diagnostics"
def read(p):return json.loads(p.read_text())


def main():
    design=read(OUT/"design.json")
    assert hashlib.sha256((HERE/"diagnose_activation.py").read_bytes()).hexdigest()==design["diagnostic_source_sha256"]
    summary=read(OUT/"summary.json")
    scenes={"limited_ai":"AI 能力有限","labor_complementing_ai":"AI 主要辅助劳动","routine_replacing_ai":"AI 主要替代常规任务"}
    names={"original":"原设置","no_new_ai":"原设置＋禁止新增 AI","no_wage_floor":"取消工资下限",
        "bc_wage_anchor":"工资参照与实际家庭行为对齐","bc_anchor_no_ai":"工资参照对齐＋禁止新增 AI",
        "bc_anchor_training":"工资参照对齐＋允许培训","equal_depreciation":"仅取消 AI 的额外折旧差"}
    def onset(x):return "未发生" if x is None else x
    def trajectory(seed,scene,variant):
        return read(OUT/"trajectories"/f"seed{seed}_{scene}"/(variant+".json"))
    with (OUT/"comparison.csv").open("w",newline="") as f:
        w=csv.writer(f)
        w.writerow(["未来情景","随机种子","诊断条件","观察期数","首次AI投资期","首次未满足工作需求期",
                    "累计培训入学人次","平均未满足工时比例","平均家庭消费_模拟货币单位","平均家庭效用"])
        for d in summary["trajectories"]:
            case=next(c for c in design["cases"] if c["id"]==d["case"])
            for horizon in (18,60):
                s=d[f"summary{horizon}"]
                w.writerow([scenes[case["scenario"]["name"]],case["seed"],names[d["variant"]],horizon,
                    onset(s["first_ai_investment"]),onset(s["first_unfilled_work"]),s["training_starts"],
                    s["mean_unfilled_work"],s["mean_consumption"],s["mean_household_utility"]])
    for seed in (211,212):
        for scene in scenes:
            original=trajectory(seed,scene,"original")
            assert original["summary60"]["first_unfilled_work"] is None
            if scene!="routine_replacing_ai":
                assert original["summary60"]["first_ai_investment"] is None
                assert trajectory(seed,scene,"bc_wage_anchor")["summary60"]==trajectory(seed,scene,"bc_anchor_training")["summary60"]
            else:
                assert original["summary60"]["first_ai_investment"] in (10,11)
                assert trajectory(seed,scene,"bc_wage_anchor")["summary60"]["first_unfilled_work"] in (17,19)
                assert trajectory(seed,scene,"bc_anchor_no_ai")["summary60"]["first_unfilled_work"] is None
                assert trajectory(seed,scene,"bc_anchor_training")["summary60"]["training_starts"]>0
    static=[r for p in (OUT/"static").glob("*.json") for r in read(p)]
    audit=dict(dynamic_trajectories=42,dynamic_periods=2520,static_budget_preserving_states=len(static),
        max_dynamic_relative_accounting_error=max(r["summary60"]["max_accounting_error"] for r in summary["trajectories"]),
        max_static_factor_income_relative_error=max(r["factor_income_relative_error"] for r in static),
        max_static_numerical_derivative_relative_error=max(r["max_numerical_derivative_error"] for r in static),
        original_first18_exact_replay=summary["original_first18_exact_replay"],
        frozen_pilot_sources_unchanged=summary["pilot_sources_unchanged"],model_calls=0)
    (OUT/"report_audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    print(json.dumps(audit,ensure_ascii=False,indent=2))


if __name__=="__main__":main()
