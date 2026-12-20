# 论文环境与草稿索引

当前主实验采用 40 季、四类事件和新进入者的 [governor_events_v2](../governor_events_v2/STUDY_zh.md)。新论文段落在 [方法](governance_methods.tex) 和 [实验设计](governance_experiments.tex)，尚无正式模型结果结论。下文 v5.1 及既有 Overleaf 说明保留为历史记录；本次没有修改远端论文。

## 历史环境 · v5.1 三家供应商与退出

主评测使用 [MAIN](../env_v5_1/oligopoly/market.py) 和[公开题面](../env_v5_1/oligopoly/protocol.py)。每地初始三家 AI 供应商，最小合约单位 0.025 个 agent-week。三家按各自成本、产能、历史成交与未满足需求独立决策，共用电网。企业可以跨供应商拆单。主排名只接受新题面下的独立答卷。

| 用途 | 入口 | 数据 |
|---|---|---|
| 主盲测 | [blind_oligopoly](../blind_oligopoly/README_zh.md) | [收卷前锁定的方案](../blind_oligopoly/PLAN_zh.md) · [合成题目摘要](../blind_oligopoly/sample.json) |
| 近期校准 | [calibration.py](../env_v5_1/oligopoly/calibration.py) | [训练网格](../env_v5_1/oligopoly/results/pilot.csv) · [留出复查](../env_v5_1/oligopoly/results/holdout_summary.csv) |
| 竞争与退出对照 | [diagnostics.py](../blind_oligopoly/diagnostics.py) | [7 组结果](../env_v5_1/oligopoly/results/mechanism_summary.csv) |
| 订单与投资实验 | [oligopoly_checks.py](oligopoly_checks.py) | [配对结果](../env_v5_1/oligopoly/results/order_summary.csv) |
| 历史基线 | [v4 记录](SIMULATOR_v4_zh.md) | [旧盲测](../blind_v4/README_zh.md) · [旧实验段落](05_exp_v4.tex) |

[市场规则、结果和复现方法](../env_v5_1/oligopoly/README_zh.md)。旧的 env_v5_1.engine 按整周运行，market_structure.v51 没有退出，两者保留用于复查旧实验。历史 v4 和本次主评测使用不同种子、不同交易单位和规则，不能把排名差单独归因于市场集中度。

正式论文源文件位于 Overleaf 项目的 section/。本目录的 02_economy.tex、03_simulator.tex 和早期 PDF 是历史草稿。
