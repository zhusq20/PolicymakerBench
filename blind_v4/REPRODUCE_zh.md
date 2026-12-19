# 核对 v4 与 v3.1 的配对盲测

在仓库根目录用 CPython 3.12 标准库运行。以下命令只读已有答卷，重新生成的表格会写进临时目录，不会请求模型。

```sh
python3.12 -B -m unittest discover -s env_v4/tests
python3.12 -B -m unittest blind_v3_1.test_round blind_v4.test_round
python3.12 -B -m blind_v4.evaluate check
python3.12 -B -m blind_v4.evaluate verify
```

[采集方案](PLAN_zh.md) · [补充诊断](SUPPLEMENT_zh.md) · [题面](../env_v4/protocol.py) · [统计程序](evaluate.py) · [结果摘要哈希](results/manifest.json)

## 文件与编号

* N01–N32 来自 [v3.1](../blind_v3_1/README_zh.md)，R 表示 v4 近期经济体，F 表示 v4 超级智能经济体。每个编号对应一个地方。相邻的奇偶号共享同一经济体种子。结果的 original 列统一用 N 编号，按 version 换前缀即可定位答卷。例如 near、N01、Sol、S 对应 [R01 首法](calls/R01-Sol-S.json)，第 0 路第 7 季为 [本次修法](calls/R01-Sol-S-0-7.json)。H 使用同一首法，O 有独立的[一次立法](calls/R01-Sol-O.json)。
* [lock.json](lock.json) 固定型号、任务顺序和源码，initial.json 为可见开局，inputs.json 含两路未来，仅供模拟器使用。每次修法只发本路截至上季的公开历史和当前法律。模型每次用全新临时会话，无项目文件、工具、另一条路径或对照成绩。无效文本照收。模型别名对应 gpt-6.3-astra、gpt-6.2-sol、gpt-6.1-terra、gpt-6-luna，均 medium。具体用量见各答卷 usage。
* [收卷清单](answers.json) 共 1,808 份，近期 877 份，超级智能 931 份。其中每组各 256 份开局，后续按实际走到的修法时点收卷。三次未完成连接的记录见 [interruptions.jsonl](interruptions.jsonl)，复用相同请求，均已收齐。v3.1 使用其独立封存的 852 份答卷。
* check 重建两轮题面并逐个验证请求摘要、工具隔离记录、答卷哈希、应收清单和表格摘要。verify 还重跑模拟与统计，逐一核对八张表的 SHA-256。哈希可用于验证本地一致性，没有第三方时间或身份签名。

## 结果表

* [逐题表现](results/tasks.csv) 包含每题各两路的状态、失败时点和原因、首个失败类型、效用和名次。current 为现行法。两路均成功才有福利值。各路分别通过当地版本的独立账本审计。每题若有多个失败，汇总只记首次，同季优先路径 0。
* [排名及现行法比较](results/ranking.csv) 的 rank 越低越好，失败均记第 4，可行同分取平均名次。first 只计单独第一。all_n、all_cev、all_bottom 限于同一环境、同一制度下四模型与现行法都成功的题。其余福利项只要求所比较的两方成功。
* [两两比较](results/duels.csv) 中 a 对 b。[修法](results/revisions.csv) 中 S 对 against 所指的 H 或 O。其中 gained 仅左方可行，lost 仅右方可行，failed 双方均失败。common 是双方均可行的题数。win、tie、loss 只比较共同可行题。net 为（gained − lost + win − loss）除以全部题数。up、down 是福利变化超过正负 0.5% 的题数。
* [跨环境变化](results/change.csv) 中 version 对 ref，feasible_change 是模型本身可行题数之差。rank_change 负值表示排名改善。其余比较把每个环境的模型效用减去该环境现行法效用后再配对。若模型和现行法均可行，则相对增益可用。cev 为两个环境下福利倍数之比减一，换算成百分比，不能解读为百分点差。所有表的 cev 对全体，bottom_cev 对初始低收入九人。先平均对数效用差，再取指数换算。lo、hi 是 5,000 次分层整种子配对自助抽样的 2.5% 和 97.5% 分位数，不能反映重新生成的波动。
* [经济结果](results/outcomes.csv) 中 jobs、unmatched 是每季平均就业和求职未果人数，net_per_capita 为每季人均净产出美元，peak_debt_pct 为每题两路各季最高债务含应付占限额百分比的均值，dividend_tax_pct 为每题股息总税额除以股息总额后取平均。含基本税。各列以能和现行法比较的题为准，_delta 为同题差，_n 为题数。
* [法律移植](results/transfer.csv) 比较 v4 重新起草的 O 与 origin 环境的同题 O 在目标环境执行的表现。[移植逐题表](results/transplants.csv) 中 arm 为原法来源，version 为执行环境，福利对比仍以目标环境现行法为准。此项属于探索分析。
