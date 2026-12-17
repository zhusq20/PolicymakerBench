# 哪个宏观模拟器能用来研究 AI、机器人和人的福祉？

2026 年 12 月 17 日 · [本机实验与完整数字](LOCAL_TESTS_zh.md) · [复现说明](REPRODUCE_zh.md) · [下一版模拟器设计](ADAPTATION_zh.md)

**建议在意大利央行团队的 BeforeIT.jl 上做第一版，保留行业交易、信贷、价格和国民账户，先重建劳动市场，再引入企业的自动化决策。** 用官方意大利数据检验代码和回测流程。延续现有美国样题时，独立采用美国历史数据重建每个起点。美国分支有可利用的投入产出表和校准程序，仍需单独通过劳动市场检验。把牛津团队的 `macro-main` 留作第二个独立实现，用来检验换一套家庭和招聘行为后结论是否成立。

**最直接的理由来自一个可以被现实推翻的预测。** 现实中，有些企业招不到人，同时有人找不到工作。原版匹配会一直进行到岗位或求职者有一方用完。我们在 1,920 个模拟季度里没见过一次二者在匹配后并存。这样的模型会把“一个人失业后能否转去做另一份工作”中的技能和时间障碍直接消掉。再额外投入培训费用，很难得到可信的政策比较。[源码](https://github.com/bancaditalia/BeforeIT.jl/blob/a03160252203488d70661284b9a50403454c92dd/src/markets/search_and_matching_labour.jl#L20-L65) · [实测和小改造](LOCAL_TESTS_zh.md)

另一个现实检验更接近最终问题。[法国制造业研究](https://www.nber.org/papers/w26738)发现，采用机器人的企业可以扩大就业、降低劳动收入份额，同时行业总就业下降。若把每台机器人直接折算成固定数量的失业者，模拟器就无法解释企业抢走竞争对手订单后发生的变化。这也是保留企业间交易和产品市场的主要理由。

## 怎样判断“经过真实数据验证”

按证据能够支持的结论筛选。真实数据初始化能说明起点像现实。拟合过的失业率、工资或财富分布只能说明校准达到了目标。把部分时间、地区或行业留出，提前固定参数再作预测，可以检验动态。研究政策效果还需要看历史冲击后不同群体的反应，尤其要有未用于调参的因果证据。四种证据不能相互替代。

**本次审阅的模型里，没有一套同时展示了公开可复现的美国劳动流动、自动化冲击和家庭福利三方面的样本外验证。** 下表将论文、可取得的软件和适合承担的工作分开。只有前三项做了本机运行，范围见[实验记录](LOCAL_TESTS_zh.md)。

| 候选与可用性 | 已有实证或测试 | 本项目适合怎样用 |
|---|---|---|
| [BeforeIT.jl 官方版](https://github.com/bancaditalia/BeforeIT.jl/tree/a03160252203488d70661284b9a50403454c92dd)，Julia，v0.6.0 起 Apache 2.0 | 奥地利和意大利的模型谱系有同行评议的滚动预测研究。这里另跑了意大利失业和产出回测 | 首选开发基础。宏观传导较完整，能对单个行为模块做小范围干预。职业、工时、资本归属和技术选择需要补 |
| [US_BeforeIT.jl](https://github.com/MarketsReplica/US_BeforeIT.jl/tree/6e2b99df761ae35f5562aa7c9749bbe05c22aa95)，独立美国分支，Julia，仓库 [Apache 2.0](https://github.com/MarketsReplica/US_BeforeIT.jl/blob/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/LICENSE) | 作者报告 61 个起点的 GDP 和物价预测。失业率水平落后于简单延续。我们复跑了其 24 季度诊断 | 复用 68 行业数据处理、供需配平、回测脚本。需要历史起点、增长和人口修正。与官方版共享机制，不能充当独立佐证 |
| [INET Oxford / Macrocosm 的 macro-main](https://github.com/INET-Complexity/macro-main/tree/bd53010c6ec473626d0371615a1970161e077bae)，Python | [工作论文](https://www.inet.ox.ac.uk/publications/no-2024-06-forecasting-macroeconomic-dynamics-using-a-calibrated-data-driven-agent-based-model)有跨国预测。这里跑通法国样例与招聘相关测试 | 最强替代候选。可配置求职、住房及家庭金融行为。先核对数据与软件许可，再做同口径回测 |
| [加拿大央行 CANVAS](https://www.bankofcanada.ca/wp-content/uploads/2022/12/swp2022-51.pdf#page=42) | 作者用 2010–2019 年季度数据与 ToTEM、VAR、AR 比较，GDP 和投资有优势，短期家庭消费较弱 | 研究预期与定价。可取得的 [BeforeIT 扩展](https://github.com/bancaditalia/BeforeIT.jl/blob/a03160252203488d70661284b9a50403454c92dd/src/model_extensions/init_CANVAS.jl#L1-L13)只实现四项改动中的两项，未包含微观住户与企业初始化。未核实完整公开复现链 |
| [纽约联储 DSGE.jl](https://github.com/FRBNY-DSGE/DSGE.jl)，Julia | [Staff Report 1082](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr1082.pdf)检验 2011 年以来实际发布的产出与通胀预测，疫情前接近私人预测，之后较弱 | 真实时间信息集的参照。适合检验总量预期、利率和通胀，不直接追踪谁失业后转了什么职业 |
| [美联储 FRB/US](https://www.federalreserve.gov/econres/us-models-python.htm)，Python 公开模型、方程、历史数据和示例 | [模型说明](https://www.federalreserve.gov/econres/us-models-about.htm)给出美国宏观行为和预期机制。发布包中的未来基线是示例，不能当真实观测 | 比较同一财政或利率冲击下 GDP、失业、物价的方向和量级。个体再就业需要另外建模 |
| [OG-USA](https://github.com/PSLmodels/OG-USA) 与 [OG-Core](https://pslmodels.github.io/OG-Core/content/theory/calibration.html)，Python | 美国年龄、收入类型、税制等校准的世代交叠模型。长期结构校准与短期预测是两类检验 | 用于检查持续分红、人口老龄化和代际财政负担。季度岗位匹配较弱 |
| [Econ-ARK HAFiscal](https://github.com/econ-ark/HAFiscal)，Python 论文复现包 | 异质家庭储蓄、消费刺激、失业保险和福利研究。可检查不同资产家庭如何花掉新增收入 | 单独验证转移支付到消费的反应。需由外部提供企业技术选择和职位需求 |

未把通用求解框架、课堂经济游戏、仅靠语言模型扮演居民的实验列为已验证的经济体。代码开放与完整校准数据能否公开获取需要分别核对。

## 对 BeforeIT 的证据应该有多少信心

### 两篇同行评议论文分别回答了什么

[软件论文](https://arxiv.org/abs/2502.13267)介绍模块、性能与扩展。实际预测证据主要来自其底层模型和各国适配研究。[奥地利，Poledna 等，European Economic Review 2023，表 3](https://irihs.ihs.ac.at/id/eprint/6453/1/poledna-miess-et-al-2023-economic-forecasting-with-an-agent-based-model.pdf#page=16)和[意大利，Di Domenico 等，Economic Modelling 2025](https://doi.org/10.1016/j.econmod.2025.107046)的[表 6](https://u-pad.unimc.it/retrieve/e079c031-5be0-4572-acaf-7c1de867511d/Ec%20Mod%202025.pdf#page=14)都从 2010Q1 至 2019Q3 按季初始化，每个起点 500 条随机路径，预测目标截止 2019Q4。较远期可评分的起点更少。

下表为作者报告的 **GDP 均方根误差相对一阶向量自回归 VAR(1) 的改善比例**。正值表示误差较小，括号内是论文的检验 p 值。意大利取 1 比 100,000 缩放规格。

| 研究 | 提前 1 季度 | 提前 4 季度 | 提前 12 季度 |
|---|---:|---:|---:|
| 奥地利 | −13.0% (0.36) | +25.6% (0.40) | +49.2% (0.50) |
| 意大利 | −20.1% (0.31) | −19.8% (0.50) | +11.0% (0.36) |

这些 GDP 差异在 5% 水平都不显著。可以把这个模型家族当成值得实测的宏观基线，尚不能断言它稳定优于统计模型。奥地利论文特别说明使用事后修订的数据，投入产出表发布也有滞后。两篇论文的数字都不能直接算到当前 Julia 提交、美国分支、未验证的招聘机制或未来 AI 政策上。

### 这次直接运行的结果

用官方意大利数据，在 2010–2016 年的每个第四季度模拟未来三年。下表按七个起点计算均方根误差，越小越好。AR(1) 用截至当季的历史变化拟合下一季变化，逐季推算。和上面论文的多变量 VAR、数据尺度、预测起点及指标定义不同。

| 预测目标 | 官方主分支固定提交 | 保持起点水平 | AR(1) |
|---|---:|---:|---:|
| 1 年实际 GDP 累计增幅，百分点 | 1.583 | 1.632 | 1.517 |
| 1 年失业率变化，百分点 | 1.138 | 1.140 | 0.967 |
| 3 年实际 GDP 累计增幅，百分点 | 3.294 | 3.542 | 3.984 |
| 3 年失业率变化，百分点 | 2.402 | 2.385 | 2.548 |

![One-year unemployment changes by forecast origin in Italy](figures/italy_unemployment.png)

2011 年末出发，下一年实际失业率升了 2.20 个百分点，模拟均值却下降 0.13 个百分点。去掉任意一个起点重算，模型与保持不变的误差差值会改变符号。**劳动市场检验需要独立设立**。七个起点无法给出稳定的模型排名。图中蓝带是给定参数下的模拟分位数。[英文图注和方法](figures/italy_unemployment.md) · [每个起点的结果](results/by_origin.csv)

### 美国分支为什么值得用，也为什么要谨慎

[美国仓库说明](https://github.com/MarketsReplica/US_BeforeIT.jl/blob/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/README.md#L70-L105)提供 2024Q4 结构初值、2026Q1 近期估计和单独的历史预测流程。作者在 2010Q2–2025Q2 的 61 个起点上每次抽 500 条路径。README 对经供需配平等修正的 v2 报告实际 GDP 增长和 GDP 平减指数通胀的加权误差比为 0.830。[仓库稿件](https://github.com/MarketsReplica/US_BeforeIT.jl/blob/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/paper/US_ABM_Forecasting_Paper.tex#L1170-L1183)在更新的比较中报告 0.828。分母是 VAR(1) 的误差，比较集合和规格有差别。这些数字是作者报告，未在本机完整重跑。

对我们更有用的是[稿件里的失业率结果](https://github.com/MarketsReplica/US_BeforeIT.jl/blob/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/paper/US_ABM_Forecasting_Paper.tex#L1400-L1416)。未屏蔽疫情时，模型均值的误差比为 0.995，简单延续类模型约 0.65。作者列出的[主要限制](https://github.com/MarketsReplica/US_BeforeIT.jl/blob/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/paper/US_ABM_Forecasting_Paper.tex#L1715-L1736)包括把 2024 年结构向历史回填、各期用相同劳动存量起步、模拟几年后可能耗尽劳动力。我们在该仓库自带诊断里实测了最后两项，三个历史起点都从 3.724% 起步，v2 到第 24 季度三组均值均为零。增长修正只能部分缓解。[本机数据](results/us_stage.csv)

### 为什么牛津模型值得做同场比较

[Wiese 等的工作论文第 5 节和表 5](https://oms-inet.files.svdcdn.com/production/files/Forecasting_Macroeconomic_Dynamics_Sep2024_WP-compressed.pdf?dm=1727710642)研究 38 个 OECD 国家，覆盖 2013Q1–2017Q4 的 20 个初始化时间，每组 1,000 条路径，比较五个宏观总量、六个预测期限的误差中位数。作者按国家汇总后，在 38 国中的 33 国优于 IIASA 模型。对手是论文所用的 IIASA 实现，不能把 33 国解释为每个就业指标或最新 Julia 版本均被击败。其误差汇总办法也不同于我们对模拟均值的评分。

[劳动配置](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/macromodel/configurations/labour_market_configuration.py)和[匹配实现](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/macromodel/markets/labour_market/func/clearing.py)可处理保留工资、跨行业流动、招聘与解雇速度和成本等选项。默认配置中部分成本为零，部分开关关闭。必须确认所选匹配器实际读了哪些参数。公开包包含 [HFCS 和 Compustat 的合成替代工具](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/spoof_data/README.md)，商业和保密微观数据的可得性会影响论文复现。仓库 [LICENSE](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/LICENSE) 与 [README](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/README.md#L450-L458)列 Apache 2.0，[pyproject.toml](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/pyproject.toml#L7-L13)却标为 Proprietary。对外再发布前应厘清这处元数据冲突与各数据源的许可。

## 选型何时应该改变

若研究首先关心家庭资产负债、住房风险和消费反应，牛津模型值得优先比较。若目标是估计央行预测表现，优先用有真实时间预测记录的基线。对本项目最有信息量的下一步，是让 BeforeIT 改造版与牛津模型面对同一组历史失业、招聘、岗位转换和家庭消费数据。事先固定评分、参数来源和留出期。**如果改造后仍持续低估失业持续期，或只靠限制招聘就能任意改变政策排序，应暂停用它评政策，改用通过检验的机制。** [具体实现和验证顺序](ADAPTATION_zh.md)
