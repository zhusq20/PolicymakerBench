# 工业机器人装上以后，订单能预警减员吗？

**有预警价值，但还不能可靠预测裁员。** 本轮整理了芬兰制造商 Ponsse 与 Wärtsilä 在 2006 年一季度至 2026 年三季度的 166 份季度披露。两家企业共 156 次可比较的记录中，新订单和在手订单同时同比下降后，下一季末净减员的比例为 **24/35（68.6%）**。其他时候为 **44/121（36.4%）**。单靠这个信号，会漏掉 68 次净减员中的 44 次。

[Excel 汇总工作簿](quarters.xlsx) · [逐季数据](results/panel.csv) · [每份季报的日期与链接](data/sources.csv) · [36 条事件及出处](data/events.csv) · [事件前后订单、人员与预测](results/event_windows.csv) · [回测和复算方法](METHODS_zh.md)

## 一家企业先增员，随后裁员，后来又恢复招聘

Ponsse 的 2008 年一季报确认在 Vieremä 工厂安装重型焊接机器人。[当年年报第 12 页](https://mb.cision.com/Main/18192/2770117/1012243.pdf#page=12)确认年内有三台焊接机器人投入使用。具体哪天开始生产仍不清楚。下表按经营期间排列，订单和人数来自集团，工厂与母公司的事件单独标明。

| 期间 | 当季新订单，百万欧元 | 季末在手订单，百万欧元 | 季末人数 | 同期证据 |
|---|---:|---:|---:|---|
| 2007 Q4 | 125.5 | 110.1 | 945 | 安装前一个季末 |
| 2008 Q1 | 66.2 | 100.5 | 1,020 | [工厂安装焊接机器人](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-interim-report-for-1-january-31-march-2008) |
| 2008 Q2 | 49.5 | 64.4 | 1,100 | [仍在满负荷生产](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-interim-report-for-1-january-30-june-2008) |
| 2008 Q3 | 51.5 | 61.0 | 1,065 | 新订单同比少 37.0%，在手订单同比少 24.4% |
| 2008 Q4 | 57.2 | 41.5 | 981 | [工厂通过临时停工停产](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-financial-statements-for-1-january-31-december-2008) |
| 2009 Q1 | 29.0 | 32.9 | 916 | [母公司确认 2 月实施解雇](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-interim-report-for-1-january-31-march-2009) |
| 2010 Q2 | 78.9 | 50.0 | 828 | [恢复招聘，临时停工结束](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-interim-report-for-1-january-30-june-2010) |

![Ponsse quarterly orders and staff](figures/ponsse.png)

[英文图注和条件](figures/ponsse.md) · [PDF](figures/ponsse.pdf) · [LaTeX](figures/ponsse.tex)

三个时间差会改变解读。

- **订单先走弱，企业当时仍在增员。** 2008 年二季度接单额同比少 35.2%，在手订单仍比上年同期高 2.2%。到三季度两项同时下滑。三季报于 10 月 28 日发布，已晚于 [10 月 16 日的停工协商公告](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-to-start-negotiations-to-adjust-operations-to-market-situation)。用这份财报无法提前预测协商。
- **裁员、临时停工和净减员各有口径。** [2009 年 2 月 3 日方案](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-plc-s-employee-co-operation-negotiations-concluded)包括约 35 份临时合同和约 10 项退休安排。[全年报告](https://www.ponsse.com/company/investors/releases/-/asset_publisher/XbANRjhQNz7o/content/ponsse-s-financial-statements-for-1-january-to-31-december-2009)确认母公司相对当年 1 月少了 158 人。不能把 158 当作 2 月解雇人数。同期还有金融危机、出口下滑和巴西业务调整。
- **恢复招聘也有滞后。** 2009 年末集团有 781 人，2010 年一季度 786 人，二季度 828 人。公司报告二季度开始为扩产招聘，四季度转两班是三季度报告中的计划。2009 年末起在手订单剔除经销商最低承诺，跨口径比较需谨慎。

## 换一家企业，机器人投产时发生了什么？

Wärtsilä [2022 年 6 月 1 日启用 Vaasa 新中心](https://www.wartsila.com/investors/blog/post/the-next-step-in-wartsila-s-decarbonisation-strategy-opening-of-the-sustainable-technology-hub)。[年报第 11 页](https://www.wartsila.com/docs/default-source/investors/financial-materials/annual-reports/w%C3%A4rtsil%C3%A4-annual-report-2022.pdf?sfvrsn=14443b43_1#page=11)说明柔性制造和机器人在其中的作用。[二季度报告](https://www.wartsila.com/docs/default-source/investors/financial-materials/interim-reports/half-year-financial-report-jan-jun-2022.pdf?sfvrsn=406e2443_4#page=13)确认正在提升产能，[三季度报告](https://www.wartsila.com/docs/default-source/investors/financial-materials/interim-reports/interim-report-january-september-2022.pdf?sfvrsn=1a9d2e43_1#page=14)确认新旧厂同时运转。

| 2022 年 | 季度新订单，百万欧元 | 季末在手订单，百万欧元 | 季末集团人数 |
|---|---:|---:|---:|
| 一季度 | 1,380 | 6,107 | 17,351 |
| 二季度 | 1,440 | 5,936 | 17,547 |
| 三季度 | 1,616 | 6,229 | 17,585 |

以 4 月 28 日已披露的一季报为起点，[主模型](results/vaasa.csv)在三种效率假设下都预测人数不动，漏掉了增员。[追加的方向模型](results/direction_vaasa.csv)在需求预测相同的条件下，假设集团额外效率增幅为 0%、1%、3%，预测二季度末分别为 17,637、17,463、17,124 人。最后一种会把增员判成减员。没有这条产线在集团中的工时份额，不能用这一次结果倒推出机器人提高了多少效率。

更能说明人员口径问题的是 [2024 年 8 月 1 日的交易](https://www.wartsila.com/media/news/01-08-2024-wartsila-to-transfer-its-manufacturing-site-in-trieste-italy-to-shipping-company-msc-3479159)。255 名员工随意大利工厂转入 MSC，集团该季末人数只比上季末少 53。其他变化合计抵消了 202 人，无法单独算出同期招聘数。

## 预测检验和优化

从每次财报发布日往前取数据。用 2012–2017 年的结果选用工参数，2018 年二季度至 2026 年三季度按时间留后检验。每个期限有 68 个企业季度，两家企业各 34 次。它们是重复观测，不能解释成 68 家独立企业。此前已查阅历史披露，属于开发回放。

**当季末**指季报发布所在季末，相对最新披露的上季末。发布时本季已经开始。三类结果为净减员、名义净销售额与人数同时增加、其他。金额受到价格和业务结构影响，销售增加不能直接证明实物扩产。

| 按当季末判分 | 三类判对 / 68 | 识别净减员 / 31 | 误报减员 | 识别销售增且增员 / 20 | 人数平均绝对误差，占期初人数 |
|---|---:|---:|---:|---:|---:|
| 沿用上轮月度规则 | 23 | 2 | 0 | 4 | 1.66% |
| 主检验，按人数误差选参数 | 23 | 2 | 0 | 4 | 1.65% |
| 追加检验，按增减方向选参数 | 44 | 14 | 5 | 16 | 1.60% |
| 追加规则，去掉订单信息 | 40 | 15 | 9 | 14 | 1.57% |
| 直接使用回归给出的目标人数 | 44 | 14 | 5 | 16 | 1.58% |
| 历史同季增幅中位数 | 40 | 19 | 14 | 14 | 1.93% |

**最影响判断的是允许人数不变的范围。** 主检验选出的 3% 区间让模型在 68 次中报了 59 次不变。看到结果后，改用同时看净减员和销售增且增员的平衡准确率，从同一批已算好的参数中重选。去掉 3% 区间后，一期三类判对 44 次。仅把主规则的区间降为零也判对 44 次。追加模型单看人数增减方向判对 46/68，实际变化至少 1% 时判对 26/37。与直接回归相比，一期每次分类都相同。

**多给一季，优势没有延续。** 在再下一季末与基期比较，追加规则三类判对 39/68，直接回归 41/68。追加规则人数误差 3.06%，上轮规则 2.93%。主模型加订单后的一期人数误差比去掉订单高 0.107 个百分点，二期低 0.027 个百分点，配对区间都包含零。单看“新订单和在手订单同比同时下降”，留后期触发时有 11/17 次净减员，没触发时为 20/51。这个信号适合提醒关注，不能单独决定哪家会减员。

[主检验逐期预测](results/forecasts.csv) · [主检验评分](results/summary.csv) · [配对区间](results/intervals.csv) · [追加预测](results/direction_forecasts.csv) · [追加评分](results/direction_summary.csv) · [订单预警](results/warning_counts.csv)

## 能验证解雇和招聘了吗？

模型原来每次加载财报都重置等待月数。由于主动减员要等满三个月，一期模拟永远不触发主动减员。现在可选择[延续上季等待月数](carry.jl)。68 次中有两次模拟出现主动减员，分别为 Wärtsilä 2020 年四季度和 Ponsse 2023 年四季度。两次都有其他流动抵消，所有季末人数与重置版本一样。没有找到这两个窗口的可比解雇总数。

查到的三次有数量的解雇决定也说明了问题。下表对比公告所在季度的方向模型预测。模拟只读取前期财报，既不知道协商情况，也没有工厂级订单。判对集团净变化不代表判对解雇。

| 芬兰本地决定 | 预测时点 | 集团人数预测变化 | 集团人数实际变化 | 延续等待后模拟主动减员 |
|---|---|---:|---:|---:|
| [Wärtsilä 2019-03-14，78 人](https://yle.fi/a/3-10689093) | 01-30 | +285 | −69 | 0 |
| [Wärtsilä 2019-11-07，92 人](https://yle.fi/a/3-11057120) | 10-25 | −186 | −223 | 0 |
| [Ponsse 2022-08-24，23 人](https://yle.fi/a/3-12592188) | 08-09 | −30 | −62 | 0 |

Wärtsilä [年度人员表](data/annual.csv)还能检查离职假设。用 2015–2018 年辞职人数除以年初人数和月份数，得到每月约 0.42%。在固定岗位规模的简化检查中，2019–2023 年的年度辞职预测平均绝对误差从每月 1% 假设下的 1,061 人降至 206 人。辞职指披露表中的 resigned，分母近似采用全集团年初人数。招聘、退休、并购和合并范围等口径不同，不能直接把人数差额划为解雇。[年度核对](results/flows.csv) · [等待时长逐季核对](results/carry_forecasts.csv)

**决定**　保留默认模型。新增季度预测、按方向选参数及跨季等待均可复算。下一次独立验收应增加企业数量，优先找同一工厂按月记录的投产、订单、入职和分原因离职。在相同误报水平下，要求更少漏报减员、同时保持对销售增且增员的识别，并稳定超过直接预测。只有得到同范围的解雇和招聘流量，才能单独给这两项打分。
