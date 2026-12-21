# 三家模型在万人环境中的同条件比较

本目录使用 `governor_us_10k`，让 GPT、Claude、Gemini 各自从第一季作答，完成相同的10个情景。每题有10,000名成年人、500家普通企业、3家AI供应商和40季任期。

运行前固定题目、模型标识、输出预算、工具权限、真实对话历史和两项政策对照；配置见结果目录的 `design.json`。没有训练模型，也不将失败回答修正后重新抽样。模型服务沿用项目已配置的本机 CLIProxyAPI 路由。完整公开答卷、压缩请求和账本保存在本机，汇总和复查代码可进入仓库。

现有批次：[`results_20261220/REPORT_zh.md`](results_20261220/REPORT_zh.md)。最终核验见 [`verification.json`](results_20261220/verification.json)。

## 运行入口

以下命令会进行付费模型调用，需已配置对应代理；必须使用新目录准备独立批次：

```bash
python3 -B -m governor_us_10k.comparison.run --prepare --out /absolute/path/new-batch
python3 -u -B -m governor_us_10k.comparison.run --out /absolute/path/new-batch
```

同一批次中断后重跑会校验原始请求，并复用已保存回答；如果请求发出但没有保存回答，程序会停止等待人工核查，不自动重新抽样。已有完成核验的任务不会再调用模型。

只读复查与报告生成不调用模型：

```bash
python3 -B -m governor_us_10k.comparison.verify --out governor_us_10k/comparison/results_20261220
python3 -B -m governor_us_10k.comparison.analyze --out governor_us_10k/comparison/results_20261220
python3 -B -m governor_us_10k.comparison.report --out governor_us_10k/comparison/results_20261220
python3 -B -m unittest governor_us_10k.test_benchmark governor_us_10k.comparison.test_run governor_us_10k.comparison.test_rounding -v
```

`verify` 检查来源代码、三家相同初始输入、真实对话历史、预算、模型返回标识、请求/答卷一一对应和已保存的重放核验。每项任务收集完成时，运行器还会实际从原始答卷重放完整经济，并加载40份账本独立核对。`analyze` 从实际账本提取税收、补贴、财政返还和公共投资，而不是从模型解释猜测政策效果。

## 工资税边界的核对器修正

首轮运行发现，合法的10%基础税加27%附加税会因三次美分取整，在个别账户比“37%乘已取整工资”高1.05美分，旧核对器的1美分容差会误报。修正改为分别核对两笔税的法定整数美分上限，不改变经济运行、税率或资金流。回归测试同时检查合法边界通过和额外1美分非法征税仍然失败。

修正发生在模型答卷产生后，因此显式保存原设计、原核对器和中断状态，并用原有答卷重放所有模型。`repair_rounding.py` 是这次修正的来源记录，不是新实验的必需步骤。该比较是10题、每题一次回答轨迹的开发实验，不能当作供应商整体能力排名或现实政策效果估计。

## 福利得分拆分与政策行为诊断

[福利得分拆分报告](results_20261220/welfare_review/REPORT_zh.md) 将消费水平、消费分配、闲暇、换行业和期末资产分开，并对三家原政策做离线撤除及格式诊断。没有调用模型或改写原始成绩；逐人效用和期末资产账户均已复核。复现入口为 `python3 -B -m governor_us_10k.comparison.welfare_review --out governor_us_10k/comparison/results_20261220`，补充诊断为 `welfare_followup`，报告生成入口为 `welfare_report`，离线测试为 `python3 -B -m unittest governor_us_10k.comparison.test_welfare_review -v`。

## 规则理解与固定政策的小规模验证

[验证方案](VALIDITY_PILOT_zh.md) · [完整结果](validity_results_20261220/REPORT_zh.md)。Claude和Gemini在原题面下均答对32项规则与一步应用问题，但附加规则说明没有一致改善三题长期成绩。在开发集选定的固定27%工资附加税、财政余款均分返还规则，验证三题平均福利增益为+13.824%，三题均超过GPT同题的历史结果，同时就业和总消费几乎不变。现阶段分数不足以单独证明长期治理能力。12条新任期、8次小测及离线对照单独保存，原实验保持不变。
