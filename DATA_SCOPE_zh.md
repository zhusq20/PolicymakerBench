# 仓库保留哪些实验文件

**压缩观察正式批次补充：** econgym_future/compact_benchmark_results是随后采用摘要为统一接口的独立正式批次，设计为720次调用。保留冻结设计、英文接口、对照校验清单、逐情景逐人口指标、与全部基线的配对差值、政策序列、token统计、核对与运行环境记录；runs内原始请求和公开回答、controls与references完整经济轨迹仅本机保留。重放与重建报告需要本机记录；3项正式运行器测试和此前9项摘要测试均不调用模型。原小测试的不一致结果未删除或修改，正式观察接口的选择见 [正式方案](econgym_future/COMPACT_BENCHMARK_zh.md)。

2026-12-20 的更新采用精简提交。新实验的完整本机文件约 1.8 GiB，主要体积来自每次请求重复携带的历史输入。GitHub 保留代码、文档、测试、实验设计、结果汇总和必要的测试样例。未上传的文件仍保存在原本机目录，未被删除；已有 Git 历史也未改写。

| 文件用途 | GitHub 保留内容 | 仅本机保留内容 |
|---|---|---|
| 评测代码与论文草稿 | 新环境、模型接口、实验执行和分析脚本、测试、说明与论文草稿 | 未采用的 `*.pending.txt` 草稿 |
| 正式实验与历史回答实验 | 固定题目与配置、参照轨迹、汇总、核验记录、分析表 | 各模型逐题请求和答卷、恢复备份、压缩源码副本 |
| 接口与缓存小测 | 方法、汇总、核验记录及离线测试所需的部分输入 | 批量调用记录和大部分重复请求正文 |
| 早期预跑 `pilot_results/` | 用于离线测试的既有请求、答卷与结果 | 运行日志、锁文件与未完成的临时写入 |
| 美国资料约束的开发版 | 参数来源、事前设计、控制政策逐题结果、汇总与核验 | 无额外裁剪 |
| 审计报告 | 报告、分析代码、汇总、逐题和逐次决策表 | 完整合同明细、供应商明细、大体积原始答卷示例和日志 |

具体范围由根目录 `.gitignore` 固定，防止后续普通 `git add` 再次加入这些大文件。实验中用于固定配置的 `lock.json` 保留；只忽略运行互斥用的 `*.lock` 文件。

## 可以复现到哪一步

从 GitHub 克隆后可以阅读汇总、运行模拟器和以下离线测试。这些测试不会调用付费模型：

```bash
python -B -m unittest discover -s governor_events_v2/tests -v
python -B -m unittest \
  governor_us_v1.test_benchmark \
  governor_events_v2.cache_review.test_cache \
  governor_events_v2.interface_trial.test_trial \
  governor_events_v2.interface_trial.structured_formula.test_trial \
  governor_events_v2.interface_trial.structured_formula.test_history_run \
  governor_events_v2.interface_trial.structured_formula.test_history_formal -v
```

完整正式实验的逐题重放、原始请求核验和部分审计脚本仍需本机原始数据。部分历史报告中的原始答卷链接因此只在原本机目录有效。汇总文件内的文件校验值用于核对已有原始记录，并不表示这些记录都已上传。这里没有提供完整原始数据的下载地址。

运行新的模型实验还需要自行配置模型服务；仓库中的代理路由文件保留原实验本机路径，不能直接视为其他机器可用的服务配置。原有暂停状态和实验冻结文件保持原样，不应在缺少原始数据的新克隆中直接续跑旧批次。

## 万人模型比较的保存范围

`governor_us_10k/comparison/results_20261220/` 保留实验设计、汇总、逐题和逐季收支表、固定收入组表、实际法律表、统一核验记录及核对器修正的来源记录。三个模型子目录中的完整请求、公开答卷和居民/企业账本仅保存在本机，并由 `.gitignore` 排除。重新运行三家模型需要已配置的模型服务；从 GitHub 可阅读汇总并运行离线代码测试，原始答卷重放仍需本机记录。

## EconGym 任务经济对照的保存范围

`econgym_future/task_results/` 保留运行前设计及代码摘要、600条轨迹在第40/60期的结果汇总、配对中文CSV与独立核对记录。`runs/` 下完整36,000期记录和运行日志仅保存在本机，由 `.gitignore` 排除，未删除。功能测试无需这些记录，逐期审计需要本机记录或重新运行实验；不调用付费模型。运行器拒绝覆盖已有结果，复跑应使用独立工作副本。机制和复现说明见 [本轮报告](econgym_future/RESULTS_TASK_zh.md)。

`econgym_future/task_model_results/` 保留三模型小测的冻结设计、逐情景指标、模型与六套固定策略的配对差值、政策序列和核对结果。`runs/` 中请求、公开政策答复及逐期记录，`controls/` 和 `references/` 中完整对照轨迹，以及运行日志只保存在本机。功能测试不调用模型；精确答复重放与独立核对需要上述本机记录。未保存模型私有推理。重新采集需要可用的模型服务，不能把新采样当成旧答复的精确复现。见 [三模型报告](econgym_future/RESULTS_TASK_MODELS_zh.md)。

`econgym_future/task_budget_results/` 保留GPT-6 Sol、GPT-5.6 Sol和Claude Haiku 5.5补测的设计、六模型逐项比较、政策序列、分项顺序与核对结果；完整 `runs/` 请求和回答、`task_budget_preflight/` 连通性检查及运行日志留在本机。对照直接复用上一轮相同起点，并核验全部原始对照文件摘要。没有保存私有推理，也没有因补测覆盖旧模型结果。

`econgym_future/compact_pilot_results/` 保留117次调用的冻结设计、逐次token统计、相同状态的政策比较、完整轨迹指标、固定与自适应策略汇总、核对结果和运行环境记录。`runs/` 内请求与公开回答、`controls/` 与 `references/` 完整轨迹及 `compact_*.log` 仅保存在本机，未删除。摘要由程序生成，不调用其他模型；未保存模型私有推理。9项功能测试可离线运行；结果重放、报告重建和账目核对需要本机原始记录。正式实验未启动，旧实验记录与经济源码未覆盖。见 [输入摘要验证报告](econgym_future/RESULTS_COMPACT_zh.md)。

## GovernorBench 委托、预测与决策实验

本次提交保留五组实验的代码、设计、结论、论文图表、按题整理的结果和复核记录。可以从[委托对照](econgym_future/mandate_transfer/README_zh.md)、[独立验证](econgym_future/mandate_validation/README_zh.md)、[政策信息对照](econgym_future/mandate_information/README_zh.md)、[展示预测后决策](econgym_future/mandate_forecast/README_zh.md)和[不展示预测的独立测试](econgym_future/mandate_blind/README_zh.md)进入。各目录的 `REPRODUCE_zh.md` 分别说明哪些结果可从仓库复算，哪些核验需要本机存档。原始模型请求和完整答卷保留在本机的 `private/` 目录。仓库中的选择及预测记录足以复核主要评分。

本批新增文件按单个文件不超过 2 MiB 筛选。EconGym 的三份大型逐期模拟结果、激活诊断轨迹、万人实验的演示账本、开发轨迹、完整对照轨迹和运行日志均留在本机。已有报告中指向这些文件的链接仅在本机可用。仓库保留汇总表和生成代码。
