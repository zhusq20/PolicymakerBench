# 第三轮资料和复算

[回测结果](README.md) · [评分前约定](PLAN_zh.md) · [预测程序版本](MODEL_SHA256SUMS) · [复算脚本](reproduce.sh)

## 数据来源与连接

1. [Yong Tan (2024) 中国工业机器人企业数据 V1](https://doi.org/10.17632/vgnzgft54m.1)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。企业衍生表保留原许可。沿用[原表及国家统计局价格指数的处理](../METHODS_zh.md)。读入本年应付工资总额、四位行业、地区和两个用工字段。企业用散列代号连接，未导出名称或联系方式。原表的海关交易方向 impexp 非空记录只有进口，country 不能作为出口目的地。srobot 正值只说明观察到机器人进口，存在国产采购、转售、投产滞后等未观察因素。
2. [联合国统计司 UN Comtrade](https://comtrade.un.org/en/) 的[年度货物进口接口示例](https://comtradeapi.un.org/public/v1/preview/C/A/HS?period=2005&reporterCode=842&cmdCode=AG2&partnerCode=0%2C156&flowCode=M&partner2Code=0&customsCode=C00&motCode=0&maxRecords=500)。[sources.py](sources.py) 分别获取美国 842、日本 392 在 1998–2008 年按 HS 章汇总的进口金额。同一报告国、年度和章，用世界合计减去中国 156，再合并两国。BASKETS 给出两位制造业行业与相关商品章的近似映射。部分行业共用章，不能再跨行业求和。按当期 HS 分类、名义美元金额计算对数增长，受改版、汇率与价格影响。以事件年 t−2 和 t−3 的变化乘以基期出口交货值占总产值的比例。仅保存[派生增幅](data/trade.csv)。留一年数据时滞，使用现存历史版本，不能还原实际发布日期和此后修订。没有出口的企业暴露为零。
3. [中国企业家调查系统 2007 年中国企业经营者问卷跟踪调查报告](https://finance.sina.com.cn/news/2007/1114/1103.html)，2007 年 11 月发布。按表 32 行业订货净预期、表 33 地区用工净预期、表 38 行业出口增减差额、表 46 制造业平均产能利用率提取本期数值。净预期为预计增加的比例减预计减少的比例。行业名称按报告顺序映射到两位代码，食品和饮料共用一组，未覆盖的行业保留空值。地区按省级代码分为东中西和东北，见 [REGION](sources.py)。仅在 t=2008 的样本检查，另存[匹配记录](results/survey_inputs.csv)。按值越高、扩产增员概率越高且减员风险越低的方向计 AUC，同行同分。出口调查只看正出口交货企业。比较对象为完全相同的第二轮企业子样本。这里评估单项排序，无法识别调查指标对企业模型的增量作用。合并结果仅为描述，另按首次、再次分列。

## 预测和检验

[features.py](features.py) 的经营信息只取 t−1 及以前，进口当年的信息仅限是否记录进口、数量、金额和制造业资格。价格调整、基期行业、人员定义、对照企业匹配、历史窗口和随机情景沿用[第二轮的方法](../competition/METHODS_zh.md)。所有训练窗口的结果年均小于 t，当批目标企业从训练窗口排除。2004 年的基期为 2003 年，使用当年可得的年末人数。缺 2004 年产值不影响 2003 到 2005 年的端点比较。2004 年旧版预测也是按当时可见历史重新拟合。

| 指标组 | 定义及局限 |
|---|---|
| operations | 扣价销售产值增速、产成品占总产值比重的下降、总产值相对固定资产的对数周转率与同业中位数之差、周转率距此前两年最高值的变化、出口交货额扣价增量除以上期总产值、同四位行业至少 10 家其他企业的销售平均增速。没有实测生产能力与在手订单 |
| labor | 年末与年均人数之比的对数、应付工资总额除以人数后的对数相对同业中位数之差、人均应付工资的对数增长。不能测量招聘计划或离职 |
| foreign | 上述外需变化乘企业出口交货比重，权重限于 0 到 1。两国只代表部分国际市场 |

上一年变化不可得时，在能比较的情况下回看两年并年化。同行销售增长先截在 ±1，再按四位行业排除自身后平均。[覆盖表](results/coverage.csv)按所有有资格的企业统计。2003 年缺年均数，2008 和 2009 年缺年末人数与工资。缺失的新增变量标准化后置零，缺值本身不带方向。企业没有因少一个新指标而退出。

[forecast.py](forecast.py) 在历史对照企业的第二轮产值与每人产值两项对数增长残差上分别拟合岭回归，使用训练内残差。特征减去对照中位数、除以标准差（下限 0.01）后限于 ±3，惩罚系数为 0.15 乘对照窗口数。每项预测修正不超过 ±0.25。产值修正改变份额权重，按行业重新归一。每人产值修正改变效率。保留相同的行业总量、进口调整和每家企业 768 对相同冲击，调用[原 Julia 企业模块](../firms.jl)。没有重新估计冲击分布、模拟宏观反馈或更改政策评分。具体系数见[滚动估计表](results/coefficients.csv)。

[预测](results/predictions.csv)先于标签写出。all 是全部指标，market 是第二轮，end_only 只加基期年末差距，without_end 去掉年末差距，without_operations、without_labor 和 without_foreign 分别去掉一组后重新拟合。history 给出训练期首次进口企业三类比例。independent 沿用第二轮放松行业总量约束的对照。对原来 680 个可预测事件，这三种参照结果都和上一轮核对。

[evaluate.py](evaluate.py) 计算同年企业对的 AUC、三类概率平方误差之和、分类命中、增长率排序和平均绝对对数误差。区间按进口年内企业配对重抽 4,000 次，模型固定，不包括训练误差、行业共同冲击和多重比较校正。各组分别评分。[逐企业表](results/firms.csv)中 v2、v3、end_only 分别对应第二轮、全部新指标和仅年末差距。实际人数为 base_n 和 end_n，产值倍数为 q_ratio。early 的人数为两个年末，short 的终点为进口当年。预测类别取概率最高者。

[closing.py](closing.py) 是看到主分数后补充的起点检查，不修改模型。对 2006–2008 年样本，before 为基期年末，end_n 为进口后一年平均。两端可比且不涉及 2010 年异常值的 2006 年组另用 2007 年末 after 核对。名为 gap_auc 的列只使用基期年均人数除以年末人数的对数排序。[换起点诊断](results/forward.csv)保留原预测类别和减员概率，以不同起点的标签重新评估排序和识别数。up 为增产且对应期间人数变化，up_annual_cut 则固定在按年均口径已经判定增产减员的企业。该检验没有重新训练或校准新目标。用年末存量和一整年平均人数比较也会受到季节性影响。

## 重跑

从 labor_policy_bench 根目录运行。所有结果写入独立临时目录，与归档逐文件比较。

```bash
python3 -m pip install -r robots/requirements.txt
bash robots/signals/reproduce.sh scores
bash robots/signals/reproduce.sh sources
bash robots/signals/reproduce.sh raw
python3 robots/signals/figures/plot.py
```

scores 使用保存的预测和核对字段离线评分并运行测试。sources 从缓存或公开接口重新提取外需及调查表，SIGNAL_CACHE 可指向已有缓存。raw 使用校验过的约 1.69 GB 企业原表和本地派生指标重跑预测、全部评分和测试，可设 ROBOT_RAW 指定已有原表路径。Julia 1.10.14、Git、BeforeIT 固定版本和 ROBOT_JULIA_PROJECT 等设置见[上一轮复算指南](../competition/METHODS_zh.md)。不同平台或后续数据修订可能影响逐文件比较。
