# 季度数据来源、时间边界和复算

[结果与事件时间线](README.md) · [主检验约定](PLAN_zh.md) · [方向补充检验](DIRECTION_zh.md) · [跨季等待检查](PERSISTENCE_zh.md)

## 资料

[披露原数](data/reported.csv)与[来源索引](data/sources.csv)用 id 连接。P 和 W 分别代表 Ponsse、Wärtsilä，后面是会计年和季度。记录当次报告的发布日期、报告链接、格式与本次下载的 SHA-256。使用公司披露的合并数据，人员按期末人数，金额为百万欧元。部分企业的业务包括服务、软件和零件。员工涵盖全球各部门，无法直接代表机器人所在工厂。

- [Ponsse 交易所公告](https://www.ponsse.com/company/investors/releases)中的订单、净销售或早期营业额及 Personnel 段的期末人数。摘要缺失时读取随附 PDF。新订单和销售额使用 year-to-date 累计值。先按企业排列，每年第一季直接取累计值，后续季减去上一期当年累计值。四季度由全年减前三季。初报取整、口径变化会进入差值。经销商最低承诺在 [2009 年三季度](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-interim-report-for-1-january-30-september-2009)仍计入，[全年](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-financial-statements-for-1-january-to-31-december-2009)已排除。用各期实际披露，不以后来重列数字回填。2022 年先撤除俄罗斯订单，随后将有关业务列为终止经营，尤其不应把 2022Q2 的差额解读成可比的新签毛额。
- [Wärtsilä 财报档案](https://www.wartsila.com/investors/reports-presentations/result-material)中直接取当季 Order intake、Net sales、Order book 及期末 Personnel 的集团总计。年报或半年报中同时出现多个期间时，流量取单季，存量取季末。[年度报告](https://www.wartsila.com/investors/reports-presentations/annual-report/annual-report-material)中的 GRI 401-1 或 G4-LA1 表另外记录招聘与辞职。没有将历年介绍段落中的所有离职等同于辞职。2015–2023 年使用相近的分项表，2024、2025 年的离开人数披露未作为同一指标补入。
- [事件登记](data/events.csv)中 scope 写明工厂、地区、事业部、母公司或集团。status 分开记录计划、协商、决定、实施、调动与确认的净变化，缺失数量留空。历史发布页可能复用 URL，取正文日期核对。Ponsse 喷丸改造另见[设备商回顾](https://www.blastman.com/news/blog-posts/ponsse-continues-to-rely-on-blastman-for-abrasive-blasting-needs.html)。[焊机供应商](https://jucat.fi/references/ponsse-en/)能证实使用焊接机器人，无法单独证明某季完成调试。Wärtsilä 的[公司资料](https://www.wartsila.com/sth)与[2022 年度报告](https://www.wartsila.com/docs/default-source/investors/financial-materials/annual-reports/w%C3%A4rtsil%C3%A4-annual-report-2022.pdf?sfvrsn=14443b43_1#page=11)确认新中心包含机器人。没有将开业日当成每台设备投产日。
- [align.py](align.py) 在打分后接入事件，按企业和日历季度提取前一季、当季及后一季。36 条登记中有 30 条可定位到季度、月或日，共 90 行，包含重复季度。其余只能定到年或只有报道时间的记录保留在登记表。relative_quarter 为 0 的行对应该事件所在季。warning_date 是上季财报日期，warning_known_before_event_window 检查其是否早于事件最早可能日。forecast_date 对应方向模型发布时间。sim_hires、sim_exits、sim_releases 来自延续等待的模拟。它们都不能代替局部实测。一次事件可能有协商、公告、实施和年度核对多条记录，不能加总。

## 预测和评分

[model.py](model.py) 每次只把截至上期的记录传给拟合函数。设 t 为刚披露的季度，分别预测 t+1 和 t+2 季末相对 t 季末的变化。只用已有相应结局的历史季度拟合，逐期向前更新。主分析不在预测中使用公告以外的事件变量，也不假设企业首次采用机器人。

1. 目标为销售额及人均销售额从 t 到 t+h 的对数增幅。输入为 t 所在季度、人数和销售额的环比和同比对数增幅。含订单版本再加入当季新订单同比、期末在手订单环比与同比的对数增幅、近两季接单合计与销售合计之比的对数。特征在每个训练窗口内标准化。两方程都用岭回归，平方误差和加 8 倍系数平方和，截距不惩罚。因为采用相同的线性运算，相减等价于回归人数对数增幅。模型中的目标人数没有额外的机器人因果信息。
2. 预测销售额作为工作量，预测人均销售额作为每人正常工时的工作能力。用其比值取整得到目标人数。每季三个月使用同样的预测年内速率。t+2 路径先运行预测的 t+1 季，不读取 t+1 的真实结果。[simulate.jl](simulate.jl) 调用[上轮月度代码](../adjustment/Staffing.jl)，保留工时上限、人员守恒与产能约束。每季输出取三个按季计量的月度速率均值，需求未满足部分不结转。名义销售对应生产与交付之间的差距、价格和汇率均未分解。
3. 两个期限均用 2012–2017 年的目标期选择参数，两企业合计 96 个开发预测。为了让第一组测试都能用到完整开发期，2018Q1 不评分。第一组两期预测取两家 2017 年报都可见时才发布，各自经营信息仍截至 2017Q4。2018Q2–2026Q3 两个期限各 68 次，期限间重复。留后检验指按时间分割数据，研究过程中已经查阅过历史结果。
4. [原始候选预测](data/all_forecasts.csv)中 prior 对应 rule_00，主选择 rule_02，追加方向选择 rule_07。方向选择把两个事件的敏感度和特异度四项等权平均，并列时依次按人数误差、规则编号选择。选择只在含订单版本上做，再用同一设置去掉订单。flat 保持人数及销售不动，seasonal 取之前以相同日历季度结束、跨度相同的增幅中位数，direct 直接用两方程的目标人数。[评分程序](score.py)与[补充评分](direction.py)分别输出结果。两份表中 selected 代表各自所选规则。
5. 净减员要求人数严格下降。销售增且增员要求两者严格增长。人数平均绝对误差计算为各企业季度的预测与实测人数差的绝对值除以披露基期人数，再乘 100 取等权均值。销售误差是预测与实测比值的绝对自然对数均值。区间对 9 个目标年份整体配对有放回抽样 4,000 次，同年两企业共同抽取，报告所选模型减对照的差值。年份少、窗口重叠，区间没有覆盖重新选择模型的误差。
6. away_from_break 只在评分阶段剔除基期至目标期内包含所标记季度的预测。Ponsse 标记 2009Q4、2022Q1–Q2 和 2023Q3，涉及经销商承诺与俄罗斯业务。Wärtsilä 标记 2015Q2、2018Q2、2022Q2、2024Q3、2025Q3、2026Q2，涉及收购、厂区转移、俄罗斯业务影响和业务出售。标记是有限的核对清单，训练期仍保留历史原报表。剔除后两个期限分别为 53 和 47 次，主选择与原月度规则人数误差依然接近。预警另用 t 的新订单和在手订单均同比下降为条件，只预测下一季末人数是否低于 t。
7. [延续等待的代码](persistence.py)以每次最新实测人数为起点，带入上次预测末的连续人手缺口月数。只延续这项模拟状态，不将它当作实测。重置对照复现了同一规则先前的 68 组人数和进出流量。该检验和方向选择是在主评分之后追加的。
8. 年度辞职用 2015–2018 年辞职总人数除以年初人数合计再除以 12，得到约 0.419% 的月度流出假设。每年以全集团年初人数固定不变估算全年辞职人数，向下取整。它只用于 [flows.csv](results/flows.csv) 的独立数量级检查，未用于提前选择季度参数。原披露辞职口径涉及长期员工，不能假定全体雇员的自然离职都满足同一比率。unexplained 为期末减期初再减招聘加辞职，受统计范围与其他进出影响。

## 复算

在 labor_policy_bench 根目录运行。两种模式都将生成表与归档逐项比对，再运行自动测试。

```bash
python3 -m pip install -r robots/requirements.txt
bash robots/quarters/reproduce.sh scores
bash robots/quarters/reproduce.sh model
python3 robots/quarters/figures/plot.py
```

scores 使用保存的预测离线重建评分和事件表。model 从已核对的季度数字重新拟合、执行 Julia 和跨季等待检查。使用 Julia 1.10.14、Git 和项目锁定的 BeforeIT.jl，支持 JULIA 与 ROBOT_JULIA_PROJECT 环境变量，详见[上轮环境说明](../adjustment/METHODS_zh.md)。数值库或平台不同可能影响最后几位。

原始资料公开可读，项目保存事实字段及链接。可另行联网复核季报与年度流量表，程序只写入指定缓存。网页模板更新可能改变散列，审计会单列这种情况。检查只验证数字在文档中出现，不能自动确认字段含义、期间和口径。原表通过公司网站检索、按段落与表头提取以及人工核对整理。年度报告的 GRI 表与事件文本仍须按来源核查。

```bash
python3 -m pip install pymupdf==1.28.2
python3 robots/quarters/audit_sources.py /tmp/robot-quarter-sources
```

[Excel 工作簿](quarters.xlsx)由 [workbook.py](workbook.py) 从归档 CSV 生成。安装 openpyxl==3.1.5 后在项目根目录运行 `python3 robots/quarters/workbook.py`。
