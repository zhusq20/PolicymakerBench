# 工业机器人进口企业回测的资料与复算

[主要发现](README.md) · [首轮评分前的方案](PROTOCOL_zh.md) · [企业结果](results/firms.csv) · [样本流失](data/coverage.csv)

## 使用哪些公开数据

1. Yong Tan (2024), [The Influence of Industrial Robots on Firm-level Pollution Emissions: Evidence from China (Data for Replication)](https://data.mendeley.com/datasets/vgnzgft54m/1), Mendeley Data, V1, [DOI 10.17632/vgnzgft54m.1](https://doi.org/10.17632/vgnzgft54m.1), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。处理包括筛选、跨年匹配、去除企业名称和联系方式、对企业代码取散列、计算相对值及增长率。衍生表沿用上述署名和许可。数据于 2026-12-17 核验。有关原始调查匹配的说明见 [Qi、Tan 和 Zhang 的论文](https://doi.org/10.1016/j.econmod.2024.106686)。本回测新增的预测和评价不属于原作者的研究结论。
2. 国家统计局《中国统计年鉴》[2006 表 9-13](https://www.stats.gov.cn/sj/ndsj/2006/html/I0913C.HTM)、[2007 表 9-16](https://www.stats.gov.cn/sj/ndsj/2007/html/I0916C.HTM)、[2010 表 9-12](https://www.stats.gov.cn/sj/ndsj/2010/html/I0912C.HTM)、[2012 表 9-12](https://www.stats.gov.cn/sj/ndsj/2012/html/I0912C.HTM)。按上年为 100 连乘工业品出厂价格指数，来源交叠的年份核对一致。[提取脚本](prices.py)输出 [ppi.csv](ppi.csv)，0 表示全国工业总指数，2001 和 2002 两列均填全国值。以基期两位行业代码选取整个区间的指数。基期早于 2003 年时，行业分类变化可能影响映射，整个区间采用全国值。
3. [美国 ASM 机器人公开表](https://www.census.gov/library/publications/2024/econ/2021-asm-robotic-equipment.html)公布了按行业、州和规模等汇总的指标，不能从中追踪某一工厂的就业和产出。[西班牙 ESEE 复现包](https://b2find.eudat.eu/dataset/d7e75908-d489-521e-bd64-c8c737c324ed)注明其企业数据不能转交。[德国复现包](https://data.mendeley.com/datasets/8wbpy7b5tv/2)的说明将 IAB 雇主与雇员数据标为模拟替代数据。[另一套中国数据](https://data.mendeley.com/datasets/7rxrz86x48/1)的主表没有可直接配对的企业人数和产值字段。[上市公司材料](https://data.mendeley.com/datasets/shp6xm5rdt/1)使用行业机器人数据构造企业暴露度。本轮只用第 1 项企业原表和第 2 项价格数据。中国的参数和结果没有写入美国模拟器。

## 企业样本

[prepare.py](prepare.py)只读取指定的 13 列。原表 main_data.dta 有 444,374 个法人年度、91,774 个不重复的法人代码，2000–2013 年，同一代码同一年没有重复。样本受原调查范围、进出口匹配和污染调查覆盖限制，不能推及所有企业。使用年均从业人数 labor1。2003 年此项缺失，用年末人数 labor2 作为早期估计的替代口径。2004 年 output 全缺，2011–2013 年两个用工字段均缺，空值不计为零。

先按 firmid 和年份排序。主事件为 srobot 首次大于零，正值与 srobotvalue 大于零逐行一致。参照原作者 Table 1 Summary Statistics.do 所用的当年数量字段，不把累积存量重复当作年度新增。进口记录间断、国内采购、转售和设备质量都可能导致误判。部分记录的数量很大，模型使用对数强度和有界标准化以限制个别记录影响。srobot8 的编码细节未独立核实，仅作另一字段的敏感性检验。企业代号用于在本目录的表之间连接，不能据此识别为特定上市公司。

事件年与前一年均要求属于制造业，按原表 industry_2 的 13–37、39–43 类筛选。主窗口取前一年和后一年有正人数与正产值的企业。两位行业固定在基期。企业此前必须有记录，避免新进入调查的当年直接作为事件。进口前连续观察两个完整经营年度作为额外检查。2006–2009 年主样本均满足此前一年 robot1 为零。四年合计 510 家企业首次有进口记录，其中 507 家当年属于制造业。

| 进口年 | 首次出现进口的制造企业 | 能预测 | 能评分 | 训练企业 | 训练结果最晚年份 |
|---|---:|---:|---:|---:|---:|
| 2006 | 132 | 82 | 77 | 293 | 2005 |
| 2007 | 157 | 99 | 80 | 293 | 2005 |
| 2008 | 142 | 97 | 79 | 370 | 2007 |
| 2009 | 76 | 60 | 54 | 450 | 2008 |

2006 和 2007 年的训练企业相同，因为 2005 年进口者缺 2004 年基期产值。表中的 48 家失访企业无次年行。主样本可能偏向存续企业。结果年度存在调查口径变化的可能，另报去掉 2010 年结果的 236 家。不进行缺失结果插补。[cases.csv](data/cases.csv)只放进入模型前能观察到的经营特征、已知进口和索引字段，[observations.csv](data/observations.csv)单列结果。每个代号在每种窗口和数量定义下最多一次。

## 怎样从预测到判分

每年重新拟合。主窗口只用截至 t−1 年末的经营记录，另给 t 年的进口数量和金额。具体要求为训练结果年份小于 t。测试企业当年的其他经营信息不进入主预测。这里按记录年份做历史回放，没有还原统计发布时滞。各年份模型都使用同一套规则。先写[预测](results/predictions.csv)，再用结果表评分。2010 年后缺失的用工数据无法支撑新的训练期和五年检验，保留可构造的早期五年配对供核查，不报告为外推成绩。

1. [replay.py](replay.py) 用企业基期人数、年龄、人均产值相对同年同行业中位数的位置、出口交货值与工业总产值之比、工业销售产值与工业总产值之比、上期产值及人数增长、行业类别、每百人进口数量和人均进口金额。早期数量及金额取 log(1+x)，规模与增长使用对数，连续特征按训练样本标准化，缺失填训练均值，限制在正负 3 个标准差内。各项输入的固定截断范围见 design 函数。
2. 以基期产出为 1，分别估计期末产值增长和人均产值增长。前者排除相对人均产值，后者排除产销比和产值前期增速，允许两者对特征作不同反应。训练目标为对数增幅，拟合时截在正负 log(4)，评分使用未截断结果。两式为带截距的岭回归，平均平方损失加 0.2 倍系数平方和。将每家历史企业的两项残差作为一对，依次加到每家待评企业的两个预测上，等权使用所有历史企业。残差来自样本内拟合，可能低估不确定性。
3. [firms.jl](firms.jl) 调用 [BeforeIT.jl 固定版本](https://github.com/bancaditalia/BeforeIT.jl/blob/a03160252203488d70661284b9a50403454c92dd/src/agent_actions/firms.jl) 的 desired_capital_material_employment 和 leontief_production，以及项目中 [Labor.utilisation](../labor/src/bridge.jl)。在每种情景里用预测的产值近似所需产出。给足资本和材料，假定招工、减员均能实现目标。目标人数为目标产出除以预测人均产出后取整，最低一人。再按利用率与生产函数结算实际产出。每类概率为满足该条件的情景数除以全部情景数。模拟为条件式的企业期末计算，用工近似年均人数。没有逐月模拟人员流动、企业间订单转移或政策反馈。若订单和每人产出已知，人数几乎由恒等式给定，不能把预测的效果独立归功于生产函数。
4. 三类为 cut 净减员、expand 产值和人数同时增加、other 其余。分母均为同一批企业，未按人数加权。5% 检验要求人数降幅严格大于 5%，或产值与人数增幅都严格大于 5%。history 用已经可得的训练比例。direct 用相同信息拟合多项逻辑回归，L2 惩罚，C=10/训练企业数。no_dose 隐去该次进口规模，但保留已知进口这一条件。lp_only 为事后增加的单变量逻辑回归。加入后复查，前四种方法的预测和最初保存的 7,740 行逐值相同。
5. [score.py](score.py) 报告三类判对率、各类 Brier 分数、三类 Brier 之和及同年 AUC。合并 AUC 以同一个进口年内所有一正一负的企业对为分母。[diagnostics.py](diagnostics.py) 补充排序区间、分组校准与事后分项检查。95% 区间按年内企业有放回配对重抽 4,000 次，固定拟合结果，保留各年的原样本数。未计入经济共同冲击、系数估计、原调查抽样、样本选择和多重比较。只有四个主测试年份。
6. [预测明细](results/firms.csv)中的 base_n 和 end_n 是两期人数，output 是末期产值与基期产值之比，median_jobs 和 median_output 是各情景相应比值的中位数。不同指标的中位数可能对应不同情景。prediction 取概率最高的一类。判决与 observed 对照。after 以进口当年为起点，可用当年经营数据。long 从进口前一年到后三年，仅能评 2006、2007 两批。mean_only 去掉基期或结果年为 2003 的记录。national 改用全国价格指数计算两项训练和评分目标，保留原先的企业特征。two_prior、clean_prior、no_2010 仅限制评分样本。

## 复算

从项目根目录运行。使用 Python 3.10.16，数值库版本见 [requirements.txt](requirements.txt)。脚本将结果写入临时目录，再与项目内各表对照。全部预测与评分在 CPU 上完成。

```bash
python3 -m pip install -r robots/requirements.txt
bash robots/reproduce.sh scores
bash robots/reproduce.sh
bash robots/reproduce.sh raw
python3 robots/figures/plot.py
```

第一种模式仅读已保存预测，离线重建评分、诊断并运行测试。第二种从提取后的样本重跑预测与评分，需要 Julia 1.10.14 和 Git，使用项目原有 [Julia 锁文件](../macro_review/env/latestenv)。可设 JULIA 为程序绝对路径，ROBOT_JULIA_PROJECT 为已安装的同版 latestenv 绝对路径，旁边须有同版 Latest。第三种还从原始文件重建企业面板和价格序列。程序下载约 1.69 GB 原始数据至用户缓存，或用 ROBOT_RAW 指向已有 main_data.dta，ROBOT_CACHE 指定缓存目录。原始文件不放进代码仓库。所有下载与结果均有散列核验。不同数值库可能影响最后几位。最后一条命令重绘论文插图。
