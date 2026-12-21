# 当机器能做大部分工作，谁能分享收益？

**一项评测大模型设计劳动市场政策的研究提案与可运行样题**　·　开发版 v0.1

让模型扮演立法者。企业知道在哪些工序上用机器更便宜，政府只能看到工资单、发票和纳税记录。模型能否设计一套企业愿意遵循、财政付得起、让人生活得更好的规则？尤其当更少的人需要靠工作维持生计时，能否分清主动少工作和被迫失去收入？

[研究设计与模拟器选型](DESIGN_zh.md) · [第一道公开题](public/TASK_zh.md) · [实测结果、数据口径与局限](EVIDENCE_zh.md) · [模拟器](simulator.py)

**仓库文件范围**　新实验保留代码、结果汇总和离线测试样例；完整正式答卷与重复请求留在本机，见 [数据保留与复现说明](DATA_SCOPE_zh.md)。

**GovernorBench 六轮无表诊断**　直接重放 192 条历史轨迹。独立预测和选择相互印证的预测错误占总损失 22.59%，稳定预测正确却仍选错的占 6.49%。重问改选或预测不稳定涉及 54.12%，尚不能确定主因。[结果与审稿判断](econgym_future/mandate_blind/README_zh.md) · [事前方案](econgym_future/mandate_blind/PROTOCOL_zh.md) · [两个末轮案例](econgym_future/mandate_blind/CASE_zh.md) · [论文图](econgym_future/mandate_blind/blind.pdf)

**GovernorBench 先预测再决策**　提高预测上限后，91/96 张表交齐。在能看到自己预测的 182 次自由选择中，181 次符合预测，124 次实际最优。隐藏预测后只有 119 次与先前预测一致。仍有缺答，强主张未通过事前标准。[审稿判断与结果](econgym_future/mandate_forecast/README_zh.md) · [事前判据](econgym_future/mandate_forecast/PROTOCOL_zh.md) · [六项政策实例](econgym_future/mandate_forecast/EXAMPLE_zh.md) · [论文图](econgym_future/mandate_forecast/forecast.pdf)

**GovernorBench 信息与决策对照**　使用另抽家庭预测政策后果，三模型两项委托都选对的比例从 27/96 升至 93/96。只给本场前后两段结果时达到 96/96。[审稿问题与实验结果](econgym_future/mandate_information/README_zh.md) · [主实验方案](econgym_future/mandate_information/PROTOCOL_zh.md) · [补全规则的对照](econgym_future/mandate_information/rules/PROTOCOL_zh.md) · [论文图](econgym_future/mandate_information/information.pdf)

**GovernorBench 独立验证**　16 组新人口、32 个经济和两套新英文委托。给出后果时两项委托都选对的比例为 98.96%，隐藏后为 38.54%。两款模型在较低成本下的受益反转得到复现，较高成本下未达到事前规定的幅度。[结果、反例与核验](econgym_future/mandate_validation/README_zh.md) · [运行前方案](econgym_future/mandate_validation/PROTOCOL_zh.md) · [论文图](econgym_future/mandate_validation/validation.pdf)

**GovernorBench 委托对照实验**　同一经济只换受益人。给出政策后果时三模型都通过 24/24 对，隐藏后分别通过 17、9、5 对。六轮治理中，资本归属会改变点名照顾收入后半数的实际效果。[核心论点、配对实验与边界](econgym_future/mandate_transfer/README_zh.md) · [论文图](econgym_future/mandate_transfer/mandates.pdf)

**八模型治理实验已完成**　同一组 8 种未来和 5 组人口下，八个模型共作出 1,920 次有效决策。Sonnet 5.5 人均消费增幅最高，Haiku 5.5 就业比例最高，GPT-6.3 Astra 收入分配最均等。按资本所有权选税率的程序规则在两项消费指标上仍高于八个模型。[八模型结果与政策分析](econgym_future/RESULTS_COMPACT_EIGHT_zh.md) · [比较图](econgym_future/compact_eight_results/eight_models.pdf) · [全部情景和对照](econgym_future/compact_eight_results/TABLES_zh.md)

**EconGym 任务经济最小分支**　资本可逐步承担全部任务，比较技术覆盖、设备成本和资本所有权。600条固定政策及敏感性轨迹完成；工资刚性与收益归属会改变政策含义。[结果与局限](econgym_future/RESULTS_TASK_zh.md) · [运行前设计](econgym_future/TASK_MODEL_zh.md) · [逐项结果](econgym_future/task_results/TABLES_zh.md)。

**任务经济三模型小测**　原参数冻结，GPT、Claude、Gemini完成144次决策，与六套固定策略比较就业、消费与分配。没有总分，尚无普遍超越固定策略的证据。[结果](econgym_future/RESULTS_TASK_MODELS_zh.md) · [实际政策序列](econgym_future/task_model_results/POLICIES_zh.md)。

**六模型分项比较**　追加GPT-6 Sol、GPT-5.6 Sol、Claude Haiku 5.5共144次决策，沿用同一题面、人口与参数。新增型号更保就业，消费增长较低；没有综合排名，实际代理费用未核实。[补测结果](econgym_future/RESULTS_TASK_BUDGET_zh.md) · [六模型与固定策略](econgym_future/task_budget_results/COMPARISON_zh.md)。

**省token小测试**　当前状态加程序历史摘要已完成117次调用。同一状态输入token减少82.3%，完整轨迹平均减少78.6%；部分政策和经济结果明显变化，尚不能视为决策等价。两条程序策略及六套固定策略已配对，经济参数未改；该小测试结束时尚未启动正式实验。[验证报告](econgym_future/RESULTS_COMPACT_zh.md) · [完整比较表](econgym_future/compact_pilot_results/TABLES_zh.md)。

**压缩观察正式评测已完成**　摘要直接定义为统一观察接口，不再要求与完整历史决策一致。3模型、8种未来、5个人口起点，共720次有效决策；经济参数与全部程序对照冻结，27,000期账目核对通过。Haiku更保就业，GPT和Gemini消费增长较高，简单所有权规则仍是强对照。[结果报告](econgym_future/RESULTS_COMPACT_BENCHMARK_zh.md) · [全部比较表](econgym_future/compact_benchmark_results/TABLES_zh.md) · [正式方案](econgym_future/COMPACT_BENCHMARK_zh.md)。

**长程治理开发版：英文模型题面**　40 季在任治理，四类任内事件与新进入者。[English task](governor_events_v2/TASK_en.md) · [文本答卷接口与运行方法](governor_events_v2/README_zh.md#英文模型题面与运行入口) · [主评测方案与封存条件](blind_governor/PLAN_zh.md)。当前仍是开发版。

**万人、500家企业的新比较**　GPT、Claude、Gemini 各做相同10个40季情景，统一输入、回答预算与工具权限，保存原始答卷和实际税补账本。[环境说明](governor_us_10k/README_zh.md) · [实验与复查](governor_us_10k/comparison/README_zh.md) · [结果报告](governor_us_10k/comparison/results_20261220/REPORT_zh.md)。

**此前的 v5.1 主盲测**　三家供应商与退出机制，按 0.025 周交易，近期与超智能情景各 32 题。[版本选择](paper/SIMULATOR_zh.md) · [机制和校准](env_v5_1/oligopoly/README_zh.md) · [四模型盲测](blind_oligopoly/README_zh.md) · [原版 v4 盲测](blind_v4/README_zh.md)

**[参数化政策函数库](policy_interface/PARAMETRIC_zh.md)**　模型自由组合 25 个政策函数，自定连续参数和生效条件。扩展股息税范围，单独评测。

**补充实验**　[0.025 周版 v4 与 v5.1 对照、规则分解及复现](market_structure/README_zh.md)

**经济模拟器 v5.1 实验版**　[动态报价与投资规则](env_v5_1/README_zh.md) · [三家供应商为什么少投了 30.69%](env_v5_1/REPORT_zh.md)

**经济模拟器 v5**　[三家 AI 供应商与共享电网](env_v5/README_zh.md) · [与 v4 对照、校准复查和旧政策重放](env_v5/REPORT_zh.md)

**经济模拟器 v4**　[资本积累、人工劳动与订单约束](env_v4/README_zh.md) · [配对实验与校准](env_v4/REPORT_zh.md) · [BibTeX](env_v4/sources.bib)

**宏观模拟器调研**　[BeforeIT.jl、美国分支与其他候选](macro_review/README.md) · [意大利历史回测、美国长期压力测试与招聘改造实验](macro_review/LOCAL_TESTS_zh.md)

## 工业机器人历史回测

[290 家中国制造企业的预测与实测](robots/README.md) · [逐企业结果](robots/results/firms.csv) · [数据来源与复算](robots/METHODS_zh.md)

已知企业第一次被观察到进口机器人，比较进口前一年与后一年。企业用工模块在净减员、扩产增员和其他三类中判对 171 家，按历史比例猜判对 170 家。进口规模没有稳定提高判断能力。只能观察净人数变化，无法区分解雇和主动离职。此次单独检验企业模块，未改动美国宏观模拟和政策评分。

[第二轮模型和迁移检验](robots/competition/README.md) · [逐家预测与实测](robots/competition/results/firms.csv) · [配对区间图](robots/competition/figures/transfer.md)

加入同业匹配和产值份额预测后，首次进口组判对 174/290，再次进口组从 140/257 提高到 154/257。两组都多识别了扩产增员企业，也漏掉了更多减员企业。2010 年的一年期检验未过关，保留原模型。

[第三轮回测与用工起点核对](robots/signals/README.md) · [逐企业预测](robots/signals/results/firms.csv)

第三轮加入经营、用工和外需指标，未稳定提高减员识别。在 108 家增产且年均人数下降的企业中，89 家后期年均人数也低于进口前年末。第二轮识别出其中 30 家，加入全部新指标后识别出 26 家。

[第四轮年末用工回测](robots/timing/README.md) · [逐年企业路径](robots/timing/results/paths.csv) · [设备投产与订单核对](robots/timing/CASE_zh.md)

2006 年进口的 241 家企业中，有 69 家在随后两个年末的同比变化方向相反。年末模型重新训练后只判对 112 家，原年均模型按同一结果评分能判对 130 家，保留原设置。

[第五轮按月模拟用工](robots/adjustment/README.md) · [逐家预测与实测](robots/adjustment/results/firms.csv) · [同样增产时的减员风险排序](robots/adjustment/results/growing.csv)

企业可以调整工时、暂停补招、等待订单变化持续后再增减人手。进口次年实际增产增员的 88 家中，新模型认出 26 家。对同样增产的企业，分辨哪家会减员的排序正确率由 57.1% 变为 57.4%，未见稳定提高。保留原设置。

[第六轮企业季度回测](robots/quarters/README.md) · [Excel 工作簿](robots/quarters/quarters.xlsx) · [订单和人数](robots/quarters/results/panel.csv) · [投产、招聘与裁员证据](robots/quarters/data/events.csv)

在两家制造商的 166 期披露中，新订单和在手订单同时同比下降后，下一季末净减员比例为 24/35，其他时候为 44/121。改用增减方向选参数后，68 次留后预测中三类判对数由 23 增至 44，与直接回归相同。仍无法验证逐季主动裁员人数。

## BeforeIT 劳动市场开发版

**拆开工时与时薪**　[历史预测与金额分解](labor/careers/HOURS_zh.md) · [复算方法](labor/careers/HOURS_METHODS_zh.md)。原工时已知的 1,133 人中，加入工时后对大幅降薪风险的判断更准。用同样信息直接预测风险与先分开预测再合成，误差几乎相同。报价时薪损失仍被高估，保留原有模拟工资规则。

**失业后转职业与工资损失**　[九期调查和整机验证](labor/careers/README.md) · [复算方法](labor/careers/METHODS_zh.md)。职业模块独立启用。下文保留此前劳动市场基线。

[改造结果和历史检验](labor/README.md) · [Julia 模块](labor/src/Labor.jl) · [复算指南](labor/REPRODUCE_zh.md) · [历史误差表](labor/results/comparison.csv)

在官方 BeforeIT.jl 上接入美国初值。季度内逐月追踪就业、失业、退出、跳槽和岗位延续，并按实际工作月数结算。从 2024 年末单一起点出发，随后七个季末的失业率均方根误差由原版的 1.30 个百分点降至 0.65，保持起点调查值为 0.19。历史检验还显示，长期失业的平均水平改善，危机后的高峰仍被低估。该模块与下面的 Python 政策样题独立运行。

## 先看一个会改变结论的例子

向企业购买的软件和机器人服务统一征收 30% 附加费，把净收入平分给所有初始劳动者。企业会少买一些用来替代员工的设备，也会少买一些能帮员工提高效率的工具。改变机器利润归谁，其他条件完全相同，运行结果如下。每一行都与**同一情景中不加这笔费**比较。

| 税后利润归属假设 | 初始工人就业比例变化，百分点 | 人均净产出变化 | 全体福利变化，消费等价 | 初始周薪后 40% 福利变化，消费等价 |
|---|---:|---:|---:|---:|
| 按美国调查中的股息分布近似 | +6.29 | −1.91% | +20.26% | +23.83% |
| 一半按股息分布，一半平分 | +6.29 | −1.91% | +4.83% | +3.33% |
| 全部平分 | +6.29 | −1.91% | −0.94% | −4.19% |

消费等价表示把对照组每个人的消费按同一比例调整，需要调整多少，才能得到政策组的平均福利。这里的福利还包含未就业的额外损失。这个数字与收入增幅、GDP 增幅含义不同。

**就业结果完全相同，福利方向却能相反。** 在这个模型里，若收益本就人人分享，征费重新分配利润的好处消失了，减少生产的代价还在。它也暴露了题目的一处风险。如果研究者预设了一种所有权结构，排行榜可能主要反映哪个模型恰好猜中了这个设定。[逐情景账本](reports/examples.csv)

这些数值用于检查题目，不能据此推算真实政策效果。当前模型只观察一次转型后的截面，按单人核算，没有价格和投资反馈。特别是，它把当期全部利润分给初始劳动者，消费对转移支付非常敏感。[实证检查](EVIDENCE_zh.md)显示，调查中这个群体只拿到约 55% 的成年人股息。正式版必须补齐其余人口。

## 怎样运行

在项目根目录执行以下命令。样题只需要 Python 3.10 及以上的标准库，日常运行只读小型汇总表。宏观实验另见[复现说明](macro_review/REPRODUCE_zh.md)。

```bash
python simulator.py examples/levy.json
python simulator.py examples/bridge.json
python -m unittest -v
python audit.py
```

第一条复算上表。第二条演示自定义再就业补贴曲线。第三条检查调查口径、企业选择、账目、边界和重放。第四条重建 [9 份样例的结果](reports/examples.csv)、[关闭新增自动化的对照](reports/control.csv) 和 [324 组简单政策的比较](reports/grid.json)。

## 下载数据

运行样题直接使用仓库里的汇总表。要从原始调查重建汇总表，在仓库根目录运行一条命令即可（Python 3.10 及以上，无需安装额外依赖）。

```bash
python prepare.py data/raw/cps
```

脚本将美国人口普查局的 [CPS 失去工作者调查](https://www.census.gov/data/datasets/2026/demo/cps/cps-displaced-worker.html)（2018 至 2026 年，每两年一期）和 [2026 年 CPS 年度社会经济补充调查](https://www.census.gov/data/datasets/2026/demo/cps/cps-asec-2026.html) 下载到 `data/raw/cps/`，共六个压缩包，约 207 MB。

参照数据已随仓库提供。需要最新版时，可从圣路易斯联储 FRED 直接下载 [失业率 CSV](https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE) 和 [职位空缺率 CSV](https://fred.stlouisfed.org/graph/fredgraph.csv?id=JTSJOR)。

## 可以和不可以从这里得出什么

- 已用五期美国失去工作者调查与一期年度收入调查，复核数据口径，做跨期检验，跑通企业选择、转岗、政府预算和不同收入群体的福利计算。
- 12 个情景全部公开。当前版本可供出题、发现漏洞和比较人工基线。它没有通过真实宏观政策模拟所需的验证，也没有启动任何被测大模型。请勿把样例排序写成模型成绩。
- 建议首先复现历史上机器人采用后的就业、工资与企业扩张，再解锁对未来的盲测。若两套均能解释历史数据的模拟器给出相反排名，应报告排名依赖哪些经济假设。
