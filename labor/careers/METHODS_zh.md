# 职业与工资模块的复现和数据口径

新增的[工时与时薪检验](HOURS_zh.md)单独使用 [Python 依赖和复算入口](HOURS_METHODS_zh.md)。以下为原版职业与周薪模块。

[结果与局限](README.md) · [估计程序](fit.py) · [历史检验](validate.py) · [整机实验](run.jl)

## 复算

在仓库根目录进入 `labor`。历史检验只需 Python 3.10 标准库。整机模拟还需 [Julia 1.10.14 与固定版本的 BeforeIT](../REPRODUCE_zh.md)。可设置 `JULIA` 指定 Julia 路径，`LABOR_CACHE` 指定上游仓库缓存目录。首次下载需联网。大型调查压缩包保存在 `data/raw/cps`，按仓库约定不纳入 Git。缺文件时程序从人口普查局下载，并在读取前检查 SHA-256。可直接用归档的汇总表运行 Julia。

```bash
cd labor
# 只复算职业与工资的历史检验
python3 careers/validate.py
# 依次运行新增的 Python 测试、历史检验、Julia 测试、整机实验和校验
bash reproduce.sh careers
# 单独核验已保存的表
(cd careers && sha256sum -c SHA256SUMS)
# 重绘图片，另需 Matplotlib
python3 careers/figures/plot.py
```

`bash reproduce.sh` 不带参数时保留上一版的运行方式。新旧实验共用季度引擎。职业模块的模拟初值和随机种子见 [run.jl](run.jl)。给 `L.Economy` 构造器传入 `careers=L.Careers(base,L.career_rule(),seed; constrained=true)` 可启用固定职业岗位，`false` 则允许改写岗位类别。每条独立路径新建状态。新职业、上次失业后未工作月数、个人合同率分别存于 `occ`、`gap`、`contract`。在每次推进一季度后读取 `events`，下一季度前可清空已消费的事件。事件保留旧工资、新工资、空档月数、原职业和新职业，模型金额按真实季度工资率记账。

## 原始资料

美国人口普查局 CPS Displaced Worker Supplement，2010 至 2026 年每两年一期。[2010 手册](https://www2.census.gov/programs-surveys/cps/techdocs/cpsjan10.pdf)与[2016 手册](https://www2.census.gov/programs-surveys/cps/techdocs/cpsjan16.pdf)的记录长度为 1,172。[2018 手册](https://www2.census.gov/programs-surveys/cps/techdocs/cpsjan18.pdf)至[2026 手册](https://www2.census.gov/programs-surveys/cps/techdocs/cpsjan26.pdf)为 1,222。基础调查字段保持原位置，补充调查从第 951 位移到第 1,001 位。[解析程序](survey.py)使用分期偏移和长度检查。示例原件见 [2010 年](https://www2.census.gov/programs-surveys/cps/datasets/2010/supp/jan10pub.zip)和 [2026 年](https://www2.census.gov/programs-surveys/cps/datasets/2026/supp/jan26pub.zip)。

| 变量 | 含义及处理 |
|---|---|
| PRDISPWK、PESD3、PWSUPWGT | 失去工作者标记为 1，原工作最后年份已知，补充权重为正。年份码 1、2、3 依次指调查前三年、前两年、前一年 |
| PEMLR、PRSDOCC、PRDTOCC1 | 当前就业状态 1 或 2，丢失的工作和现工作取 1–22 类，军职及缺失不参与职业配对 |
| PESD25 或 PTSD25、PESD26 或 PTSD26 | 到下一份工作相隔周数和此后工作份数。按 1–12、13–25、26 周及以上划分，末档不拆分顶码者。模拟对应 1–2、3–5、至少 6 个非就业月 |
| PRSLWKLY、PRSCWKLY | 原工作和现工作通常周薪，以美分计。保留公开文件中的插补值，只用两者都为正的记录估计损失。PTSLWKLY、PTSCWKLY 用于另行剔除顶码值 |
| PESD19、PRFTLF | 旧工作通常每周至少 35 小时，当前为全职劳动力。现职全职标记可能涉及多份工作 |
| PESLE1O、PESCE2O、PESENH1O、PESEH1OA | 前后都报按小时计薪且时薪为正的人另算实际时薪，覆盖有限，不替代主样本 |
| PTERNWA、PWORWGT | 2018 年 1 月基础调查中，20 岁及以上就业且周薪及离组权重为正的人员。用于各职业就业份额、工资中位数和 10 个分位代表点 |

**外部口径核对。** [美国劳工统计局 2026 年 8 月公告表 7](https://www.bls.gov/news.release/archives/disp_08272026.htm)按原岗位任职三年以上、原为全职领薪、调查时重新就业统计，不要求中间有空档。原和现受薪身份分别用 PESCOW1 与 PEIO1COW 为 1–5，任职年数按 PTSD18TN 或 PRSD18TN 两位隐含小数处理。复算重新就业 1,942 千人、现为全职领薪 1,593 千人。前后周薪均可用的四档名义变化，从下降至少两成到上升至少两成，人数分别为 369、317、354、302 千人。六项均与公告四舍五入到千人的数值相同。工资缺失者仍可计入总人数。[九期同口径表](results/bls.csv)没有强制限制离职空档。官方口径核对与主样本评分分开。

**购买力。** 取 BLS [CPI-U 全项目非季调月度指数](https://fred.stlouisfed.org/series/CPIAUCNS)，[原始快照](CPIAUCNS.csv)取于 2026-12-17。失去工作只有年份，因此用离职年可用月份的指数平均值衡量旧工资购买力，用调查年 1 月指数衡量现工资。2025 年 10 月缺失，该年用 11 个月。实际比值等于名义新旧比乘以离职年指数再除以调查月指数，金额按 2018 年 1 月购买力表达。观察不到确切离职月份，这会使接近两成门槛的判定产生误差。旧工资由受访者回忆，当前工资可能经插补。可用率见[覆盖表](results/coverage.csv)。

## 参数与检验

1. [职业去向](results/transitions.csv)按原职业和空档估计。先除以训练样本平均权重，再在加权计数中加入分布较宽的参照组，以减少小样本波动。总体加 1 份起点职业分布，各原职业加 10 份总体分布，各空档组加 60 份该原职业的分布。对旧工资低于 600、600 至不足 900、900 至不足 1,400、至少 1,400 美元四档，分别调整转职业相对留下的几率，使训练样本每档的转职业比例与观测一致，保持其余 21 个去向相对份额。旧工资未知时使用未调整分布。
2. [工资变化](results/wages.csv)按原工资档、是否换职业、工作空档、目的职业中位薪资档逐级细分。比值分六档，前两档上限分别为 0.6 和 0.8，含上限。后三个分界点 1、1.2、1.5 归入较高档。按层分别加 1、40、30、30、45 份上级分布，档内用加权对数均值还原代表比值，先将极端值截在 0.2 至 2.5。只在估计档内代表值时截尾。最后用训练期最近两期即 2016、2018 年的真实群体构成迭代调整六档概率，直到各档边际概率差小于 10⁻¹⁰。分档、平滑强度与校准窗口是开发设定。
3. [预测评分](results/scores.csv)中 `model` 对 22 个去向求概率加权和，`original` 不用原工资影响转职且不校准近期工资，`no_pay_move` 仅加近期校准，`recent_pay` 与 `pay_only` 分别仅用最近两期和全部训练期的原工资档预测降薪。`constant_move` 给每个人相同换职业概率，`pooled` 不分原职业抽去向，`stay` 固定原职业和原实际周薪。[分组诊断](results/conditional.csv)里的 `loss_cond` 单独代入真实去向，不能解释为事前预测。各表概率以 0 至 1 计，`median_real_change` 为实际周薪比的加权中位数减一。
4. [整机运行](run.jl)按每份初始职业工资分布抽样，将工资排序与模型雇员工资排序匹配，以两边工资总额之比换算原工资档。该换算没有将模型金额逐人校准为美元。撮合前只知道上季已结算工资，当季新工作尚未结算就再次失业时，职业选择使用未知工资档。结算在季度内按月份依次进行，重返工作时用实际最后工资决定工资档。只在有正工资历史的失业后再就业事件上抽取新旧工资比。旧模型的工时和生产率公式不变，每个就业月仍算一个完整工作月，所有周薪变化都折为收入率变化。
