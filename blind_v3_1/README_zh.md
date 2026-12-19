# v3.1 独立盲测复核

[采集前登记](PLAN_zh.md) · [辅助检验](SUPPLEMENT_zh.md) · [公开题面生成器](../env_v3_1/protocol.py) · [冻结摘要](sample.json)

在仓库根目录或本轮复算包根目录使用 CPython 3.12 标准库。以下命令均在本地执行，不会询问模型，也不会修改已封存结果。

```sh
python3.12 -B -m unittest blind_v3_1.test_round
python3.12 -B -m blind_v3_1.trial check
python3.12 -B -m blind_v3_1.evaluate check
python3.12 -B -m blind_v3_1.evaluate verify
```

`trial check` 重建 32 道题、256 个开局请求和全部后续修法请求，逐一核对消息摘要、模型、档位、文件清单、工具隔离记录与答卷哈希。`evaluate check` 还核验分析源码与结果清单。`evaluate verify` 在临时目录重跑所有模型和对照的模拟、互换、抽样及账本审计，并逐文件比对哈希。账本为固定时间戳 gzip，跨版本的压缩库可能产生不同字节。所有哈希均为本地一致性检查，不能提供服务商签名或外部时间证明。无须运行 `freeze`、`collect` 或 `build` 复核。后者是新实验专用的写入操作，已封存时不会覆盖原件。

## 定位单题

`initial.json` 保存两种制度的可见开局消息。`inputs.json` 仅供模拟器执行，含模型不可见的未来。`lock.json` 列出任务属性、代号、请求顺序和程序来源。以 N01 为例，N01 和 N02 是同一经济体的两地。N01 改成 N03 即切换到下一个经济体。

* `calls/N01-Sol-O.json` 是一次立法，`calls/N01-Sol-S.json` 是多轮首法。H 不另询问模型。
* `calls/N01-Sol-S-0-7.json` 是第 0 路第 7 季的整套替代法，响应的 `output` 保留最终原文。`1` 为另一路，另有 `12`、`17` 两个时点。未到时点就失败的路径不会生成相应文件。文件记录调用用量和消息摘要，不保存内部推理文本。
* `N01` 等编号不呈现给模型。路径 0 从第 6 季低位开始，第 11 季转高，第 16 季转低。路径 1 相反。`home` 代表家庭生产，`orders` 代表外需，`scale` 为初始工资，`energy_weeks` 为机器服务能源上限。配对两地在模型可见信息中只改变一个初始值。
* 新实验应另建版本和新种子。答卷一旦公开，这 32 题只适合复核和探索，不能再视为未见题。

## 结果字段

文件均在 `results/`。CSV 空值表示无定义或未观测。CEV 单位为百分比，正值有利于比较名称中排在前面的方案。`S7`、`S12` 是只执行至该次修法、随后维持最后法律不变至第 20 季的反事实。S 表示执行了所有可达修法。

| 文件 | 含义 |
|---|---|
| `ranking.csv`、`tasks.csv`、`paths.csv` | 各制度平均名次与可行性、逐题双未来结果、逐路停止原因和时点。`initial_error` 是初始法解析或编译错误，运行期无效另看 `paths` |
| `ledger.jsonl.gz` | 每行一条 O、H 或 S 路径的决策与季度账本，含失败路径。货币账本多用美分，`tasks` 中周人均消费为美元，`jobs` 是每季平均受雇人数 |
| `pairs.csv`、`comparisons.csv` | 逐题、汇总分解。`gained/lost/failed` 分别指新增可行、丧失可行和均失败。`common` 为共同可行，`win/tie/loss` 只在共同可行中统计。`up/down` 为超过 ±0.5% 的改善／损失。`net` 为含可行性净胜率，`feasibility_pp` 为可行率的百分点变化 |
| `intersection.csv` | O、H、S 三者都可行的同一组题上的差异。对数效用差可以相加，CEV 应按增长因子相乘 |
| `head_to_head.csv`、`duels.csv`、`baselines.csv`、`controls.json` | 同一赛道内的模型两两比较、摘要、预定参考法比较与参考法分数。`auto_local` 和 `static_local` 来自旧开发集，按条件和地区选择 |
| `local.csv`、`state.csv` | 两地和两路互换。`aa/bb` 为本地／本路，`ab/ba` 为对调。`own` 表示两项原配均可行。`observed` 表示具备交叉执行所需的完整法序列。`transfer_failure` 要求原配均可行、对调至少一项失败。`complete` 为四项均可行，`eligible` 还要求 H 可行 |
| `automatic.csv`、`diagnostics.csv` | 冻结第 5 季公开统计的自动反馈检验，以及三类适配检验汇总。`reciprocal` 要求双向各胜超过 0.5%，`passed` 还要胜预设共用对照。`match_cev` 比较原配与完全对调的平均福利，`shared_cev` 比较原配与最佳共用方案 |
| `reviews.csv`、`usage.csv` | 每次修法相对上次的表达式文本变化与编译结果，以及各组完成调用的用量。`seconds` 是各请求耗时之和，可能并发 |
| `opportunity.csv` | 有限规则库的辅助验题。`local` 每对保留最优可比组和通过数量，其余逐候选列出。只作存在性检查 |
| `manifest.json` | 本次离线评测的输入与输出摘要 |

`sample=all` 的配对比较按经济体分层重抽 5,000 次，组内模型和地区同步移动。`_lo`、`_hi` 为描述性 2.5% 和 97.5% 分位，`reps_common` 为至少一题共同可行的重抽次数。`model=ALL` 的净胜与可行性分母是全部模型委托，福利平均按共同可行委托等权，因此可行数较多的模型贡献更多。
