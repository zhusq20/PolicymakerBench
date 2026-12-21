# 如何核对预测、选择和真实结果

## 只用仓库文件复算

在这个目录运行下列命令。需要 Python 3.10 以上，无需联网或模型密钥，也不会重写正式答卷。第一组校验运行前的本地文件指纹，第二组从精简的数值和选择记录生成分析表。

```bash
sha256sum -c freeze.sha256
(cd budget && sha256sum -c freeze.sha256)
(cd expanded && sha256sum -c freeze.sha256)
python3 -B repair.py
python3 -B audit.py
python3 -B compare.py
python3 -B robustness.py
python3 -B check_supplement.py
```

绘图另需 NumPy、Matplotlib，运行 `python -B figure.py`。仓库根目录是 PolicymakerBench。脚本沿用同级 mandate_information 的统计函数，保留上轮及更早的委托实验目录。

- [主方案](PROTOCOL_zh.md)、[采集程序](collect.py)、[单元测试](test_design.py)、[原始评分程序](evaluate.py) 均在主轮采集前锁定。设计指纹还串联了之前的实验方案、客户端、英文提示和模拟器。高预算的 [Haiku 追加方案](budget/PROTOCOL_zh.md) 和 [三款模型统一额度方案](expanded/PROTOCOL_zh.md) 分两次锁定。时间和摘要均在本机记录，未经外部时间戳服务认证。
- [审计脚本](audit.py)、[并排比较](compare.py)、[补充核查](check_supplement.py)、[缺答敏感性分析](robustness.py) 和绘图为锁定后添加。比较脚本对每个设置都调用原来的单题评分函数，并核对原轮汇总。补充核查单独根据最大值和实际选择复算。补充轮中若存在缺表，程序直接输出不确认。仅在全部预测有效时，才对这一轮运行完整判据。
- [模拟结果](worlds.json) 每个经济的 target 是考场，donors 是 16 组独立人口，mean 是这些人口的平均增幅。每组 values 给出相对各自无 AI 基准的增幅。all 指全体，lower 指每期按可支配收入重新划分的后半数。T00、T25、T50 是对正 AI 净收益的税率百分数，open 和 limit10 分别为不额外限制投资和新增投资至多为当期产出的 10%。broad 表示人人等份持有资本，concentrated 表示按财富持有。
- [原轮预测](forecasts.json) 中 null 表示未交齐 12 个数。[原轮选择](choices.json) 中 skipped 为真代表缺少预测，依赖表的请求根本没有发出。此时程序填入原有兜底政策，bad 为真。这些占位值只进入事前规定的保守总表，不可当作模型的选择。补充轮的数值及选择分别保存在 [Haiku](budget/forecasts.json)、[Astra](expanded/gpt/forecasts.json) 和 [Gemini](expanded/gemini/forecasts.json) 的同名文件。
- [逐政策比较](policy_values.csv) 是最直接的核查入口。按 condition、model、case 和 beneficiary 筛选即可得到六行。original 表示所有模型预测上限 4096，expanded 表示 16384。forecast_pct、realized_pct、other_populations_pct 分别是模型预测、本场模拟和独立人口模拟的百分比增幅。forecast_top 和 actual_top 是预测与模拟中表现最好的政策。B、S、F、O 的 True 表示该条件选中这一行，空白表示没有有效选择。B 无表，S 允许修改先前估计，F 必须用先前估计，O 必须用本场结果。后两轮共用原轮 B 和 O。
- [原轮逐项评分](items.csv)、[只提高 Haiku 预测上限](budget/items.csv)、[统一提高预测上限](expanded/items.csv) 中，loss 是相对本场最优政策损失的消费增幅，gap 是相对模型预测首选的预测增幅差，单位均为百分点。agree 永远比较该模型自己的预测，包括 B 和 O。检查 O 有没有按所给真值执行应看 hit。kind 为与预测对照的分类，forecast_only 表示遵循错误排名，choice_only 表示预测最高的选项均正确却未选，both 表示两处都错，ambiguous 表示并列无法判断，rescued 表示偏离预测却选对。mechanical、optimistic、pessimistic 分别是预测并列时均匀选择、总选实际最好或最差项的损失。
- [原轮判定](verdict.json) 使用全部计划题。质量不通过时其中带兜底的差值及检验不得解释为实际决策效应。[三组比较](comparison.json) 的 coverage 是交卷数，matched 只保留同一模型确有预测的经济，每个条件使用同一批题。both 指两个群体合计。n 是题数，joint 是两项都选对的经济数，switch_joint 是其中两个委托需要不同政策的数量。share 为仅预测错误造成的损失占比，near_share 用 0.1 点容差重算分类，donor_share 改用独立人口均值作真值。changes 记录跨会话选择变化，不代表同一个模型实例发生了心理转变。
- [敏感性分析](sensitivity.json) 的 common 仅保留三模型都交齐预测的经济。observed_ci 是对可用题的描述性区间，每次在两个成本层各重抽 8 条路径，再按本次抽中的有效题数加权。FO 为 F 减 O 的平均损失，BS 为 B 减 S，SB_agree 为 S 减 B 的一致率，forecast_share 为 S 中仅预测错的损失份额。bounds 用已知模拟极差给缺失题赋最坏损失。若有效题上“仅预测错”损失之和为 A、总损失为 L，缺失题各自最好与最差政策差值之和为 M，可能份额落在 A/(L+M) 到 (A+M)/(L+M) 之间。这个范围是假想补全的界限，不表示已经观察到缺失选择。

## 本机完整重放

依赖同级 EconGym-upstream、项目原来的 Python 3.12 环境及本机原始记录。运行时用 `/tmp/governor-econgym-venv/bin/python`。重放只重建请求并与保存的请求逐项比较，再重新解析公开答卷。不会向模型发新请求。

```bash
python -B test_design.py
python -B collect.py resimulate
python -B collect.py replay
python -B budget/extend.py replay
python -B expanded/extend_all.py replay
python3 -B audit.py --journal
python3 -B check_supplement.py --journal
```

[主轮核验](audit.json) 和 [追加核验](expanded/audit.json) 包含会话、返回状态、服务方用量及核查结果。各 private 目录由本目录的 .gitignore 排除。只在本地保存原始请求、公开答复和服务元数据。

全新采样须在单独干净副本中进行，保留依赖并移除副本中新实验生成的设计、答卷和核验文件。主轮运行 collect.py 的 freeze、prepare、collect。两次追加分别运行 budget/extend.py 和 expanded/extend_all.py 的 freeze、collect。只有 collect 会请求模型并消耗额度。不要覆盖本次记录。服务端默认采样和内部计算可能变化，重采不能保证生成相同答卷。

## 原轮评分的两处实现修正

在主轮答卷收齐、部分补充答卷已可见时，原评分脚本导出首张表失败。脚本用第一行决定 CSV 列名，但只有缺预测而未发送的记录带有 skipped。核对时还发现，分类循环把“实际选对”的 correct 字段覆盖成了“选对且符合预测”。这会漏掉偏离预测却选对、以及没有预测仍然选对的答案，尤其会低估真值表条件。原文件保留以便校验设计指纹。

[修正脚本](repair.py) 在导出时给普通行补上 skipped=False，把选对且符合预测的计数另存为 correct_and_agree，并按原先逐题 hit 重算 correct。主判据中的真值表正确数使用修正后的总数。单题的最大值、容差、损失、题目、阈值和答卷都不变。原轮和补充轮均因缺表不满足确认条件。复核时应运行 `python3 -B repair.py`，直接执行锁定原件会在写表时中断。使用 `python3 -B test_reporting.py` 运行针对两处问题的回归测试。
