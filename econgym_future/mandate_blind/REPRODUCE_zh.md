# 从原决策到损失分类

## 先复算原抽样和扩大覆盖后的结果

在此目录运行。原始请求、密钥和本机存档都不需要。主轮评分与两份审计只用 Python 标准库。完整样本入口还加载原模拟器，需下文的 Python 环境。所有复算均不调用模型。

```bash
sha256sum -c freeze.sha256
(cd full && sha256sum -c freeze.sha256)
python3 -B test_analysis.py
python3 -B export_tables.py
python3 -B audit.py
python -B export_tables.py --full
python3 -B audit.py --full
python3 -B diagnostics.py
python3 -B association.py
```

主轮沿用 [原协议](PROTOCOL_zh.md) 固定的抽样。先计算所有轨迹损失，再检查每条路径前五轮中最大的两个损失（每个须超过 0.1 点）和全部末轮。程序为原本无效的动作保留无效标签，不据此猜测意图。发现覆盖率略低于要求后，另行锁定了[全量补充](full/PROTOCOL_zh.md)。这一步用到了原始轨迹的损失分布，发生在采集任何新答卷之前。full 目录保留包含原轮的合并数据。两组不能相加或当成独立复验。

- [原轮锁定内容](design.json) 记录种子、政策、模型与文件摘要，原实验另有 [模拟器及客户端指纹](../mandate_validation/design.json)。第一版穷举的缓存索引使用了不可哈希的数组，在返回首个子树前报错。[单独修正](tree_cache.py) 把在建设备的账面价值数组也转成字节，按数组完整内容判断是否为同一状态。修正有[单独时间和指纹](cache_fix.json)，早于有效穷举。未改变模拟器、抽样、归因与评分方法。
- [原轮轨迹数据](states.json) 与 [合并数据](full/states.json) 各有 1,152 行，经济和动作相同，区别在于新增抽查标记与随机顺序。每行 values 为先选各项政策后、剩余轮次采取最佳序列时的最高任期得分，plans 是产生该得分的后续计划（含当前轮）。original 为当时执行的动作，other 为其余五项中最优的一项。contrast 是后者减前者，loss 为它与 0 取最大。分数保留原来已发生的历史，单位为相对该群体无 AI 参照的 60 期平均消费增幅（%），差值单位为百分点。
- [每条轨迹的六次损失](trajectories.csv) 中 best 是本场最优可达增幅，achieved 是历史实际增幅。round_1 至 round_6 之和等于 loss。每次只扣除新动作造成的最高可得分下降。即使同一个早期动作连累数轮，也不重复计损失。规划上限允许知道本场未来，不能视为仅靠题面就一定能做到的水平。
- [主轮请求次序](jobs.json) 和 [补充次序](full/jobs.json) 每个状态各有四项。[主轮状态摘要](packets.json) 和 [额外状态摘要](full/packets.json) 按原文提取，未来计划只含政策、日期。预测不带受托目标或任何消费预测值，也不标哪个计划是历史选择。两次预测只交换 A 与 B 的顺序。决策只看到决策任务，六选一重测完全复用历史原题，二选一会话看到两个政策序列。每次调用独立，不把请求的先后次序当作信息隔离的唯一保证。
- [逐题答案](full/answers.json) 中 repeat 为原六选一重测，forward 和 reverse 是两次独立预测，choose 为直接二选一。original 和 other 表示以原动作或最佳替代动作开头的整条路径，两次换序已还原为实际路径。tie 表示预测相同，null 表示无效。预测要求返回两个群体各自消费较高的一方，没有索要解释。
- [完整分类](full/items.csv) 有全部原始决策，含未发新题的行。[对照明细](comparisons.csv) 只列实测的 594 个状态。original_path、other_path 用斜杠分隔每十期的政策，original_score、other_score 是两计划的真实得分。T00、T25、T50 表示净 AI 收益税率 0%、25%、50%，open 为无额外上限，limit10 为新增投资至多为产出的 10%。all 为全体，lower 为每期按可支配收入重排的后半数。broad 为人人等份，concentrated 为按财富持有。
- [主轮判断](verdict.json) 与 [合并判断](full/verdict.json) 中 stats.pool.shares 按全部原始损失计算，分母不随是否有稳定答卷变化。stats.pool.counts 计的是动作次数。ci 以 16 条路径为单位，按成本层分别重抽，保留同一路径下的所有模型、归属、目标与轮次。预先声明的 loose 分别取消原选择重测要求、只使用一份预测，或两者都做。
- [额外检查](diagnostics.json) 中 groups 的各子组只包含确有有效动作且损失超过 0.1 点的决策，份额以各子组损失为分母。last 还列出了全部末轮中的正确题及小差距题。预测两次相符且不并列才算 stable。robust 表示两条路径分别接上历史后续选择、再分别接上最佳替代的后续选择，换掉当前动作在这两种比较中均可多得 0.1 点以上。common_tail 表示展示的两条政策序列只有本轮不同。
- [抽签检查](lotteries.json) 中 all 与 lower 是替代计划减原动作计划的两群体实际全程增幅差。minimum、maximum、average 和 wins 分别为更换 16 次未来就业抽签后受托群体差值的最小值、最大值、均值及替代计划胜出次数。固定过去历史、现有人口、技术和政策序列，仅换未来招聘顺序。它不测换人口、模拟器失配或抽签变化后的重新优化。此检查为事后描述。

## 重新跑模拟器与本地请求核查

本机使用 `/tmp/governor-econgym-venv/bin/python` 和 PolicymakerBench 同级的 EconGym-upstream。需原验证轮保留的 private 目录以及本轮本地缓存。复核不发新请求。

```bash
python -B test_blind.py
OPENBLAS_NUM_THREADS=1 python -B tree_cache.py resimulate
python -B verify_paths.py
python -B lotteries.py
python -B probe.py replay
python -B full_sample.py replay
python3 -B audit.py --journal
python3 -B audit.py --journal --full
```

[路径核查](direct_check.json) 在全部原决策点逐项核对六个动作的最佳后续计划，再用未使用缓存的原模拟器从第一期开始复算各入选计划、固定政策、随机序列、原政策及只改本轮动作的序列。每个经济内相同序列只重算一次。[主轮审计](audit.json) 和 [合并审计](full/audit.json) 记录了有效回执、请求、用量、文件指纹及独立复算。原请求只在本地留存，未保存模型私有推理。

在没有这些本机存档的情况下，仍可用结果文件复核计分。重新采集不同于重放，会消耗模型额度。只在独立干净副本上运行，保留源文件、原验证轮依赖与本机代理配置，依次执行 paths.py freeze、tree_cache.py lock、tree_cache.py prepare、verify_paths.py、full_sample.py freeze、probe.py collect、full_sample.py collect，然后执行上述评分和核对。只有两个 collect 入口调用模型。独立重采受模型采样和服务版本影响。不要覆盖本轮结果。

## 导出修正

首批模型答卷收齐后，原 CSV 导出器用第一条记录确定所有表头。第一条恰好没有入选，缺少抽查题才有的 flip 和 choice_flip 两个顺序标志，写入第一条抽查题时中断。[导出入口](export_tables.py) 改为取所有行的列名并集，原轮和补充轮都从此入口调用锁定的评分函数。没有修改归因顺序、分母、阈值或模型回答。请使用本页的导出命令，直接运行原评分脚本会中断写表。
