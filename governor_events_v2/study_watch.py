"""Keep a readable status file; export evidence after verified completion."""

import os
from pathlib import Path
import time

from .study import MODELS, now, read
from .study_analysis import export

ROOT = Path(__file__).parent / "study_results"


def snapshot():
    status = read(ROOT / "pipeline_status.json") if (ROOT / "pipeline_status.json").exists() else {}
    lines = ["# 本轮预跑与主实验进度", "", f"最后检查：{now()}。", "",
             "型号与经济规则固定，全部通过 CLIProxyAPI。旧 pilot_results 未恢复。", ""]
    state = status.get("state")
    if state == "complete":
        lines += ["三家正式批次均已完成独立复算。", ""]
    elif state == "transport_or_execution_failure":
        lines += ["流程已停止：存在传输或执行失败，需要检查保留的失败记录。未自动重抽答卷。", ""]
    else:
        formal = status.get("stage", "").endswith("study_formal")
        lines += ["当前阶段：" + ("正式 48 题收卷。" if formal else "六条开发路径预跑；全部验收后自动冻结并进入正式实验。"), ""]
        try:
            os.kill(read(ROOT / "supervisor.json")["pid"], 0)
        except (ProcessLookupError, FileNotFoundError, KeyError):
            lines += ["注意：未检测到监督进程；下列是已有数据，不能据此断言仍在运行。", ""]
    lines += ["| 原型号 | 预跑已验收路径 / 2 | 预跑已保存答卷数 | 正式已验收题数 / 48 | 正式已保存答卷数 |",
              "|---|---:|---:|---:|---:|"]
    for model, config in MODELS.items():
        p, f = ROOT / "pilot" / model, ROOT / "formal" / model
        lines.append(f"| {config['model']} | {len(list(p.glob('*/verification.json')))}/2 | "
                     f"{len(list(p.glob('*/q*/answer.json')))} | {len(list(f.glob('*/result.json')))}/48 | "
                     f"{len(list(f.glob('*/q*/answer.json')))} |")
    lines += ["", "低分、首答无效和提前下台也可以是完整实验结果；下台后由现行法接管的剩余季度仍计分。", "",
              "[机器状态](pipeline_status.json) · [监督日志](pipeline.log) · [执行方案](../STUDY_zh.md) · "
              "[论文方法](../../paper/governance_methods.tex) · [实验设计](../../paper/governance_experiments.tex)", ""]
    if (ROOT / "formal/analysis/summary.json").exists():
        lines += ["[正式结果分析](formal/analysis/summary.json) · [逐题表](formal/analysis/tasks.csv) · "
                  "[福利曲线数据](formal/analysis/curves.csv) · [地区配对](formal/analysis/paired_regions.csv)", ""]
    target = ROOT / "STATUS_zh.md"
    tmp = target.with_suffix(".md.tmp")
    tmp.write_text("\n".join(lines))
    tmp.replace(target)
    return state


def main():
    while True:
        state = snapshot()
        if state == "complete":
            export(ROOT / "formal")
            snapshot()
            return
        if state == "transport_or_execution_failure":
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
