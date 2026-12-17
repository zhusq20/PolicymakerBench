# 复算美国劳动市场实验

在 `labor_policy_bench/labor` 下工作。这里使用 [BeforeIT.jl 官方提交 a031602](https://github.com/bancaditalia/BeforeIT.jl/tree/a03160252203488d70661284b9a50403454c92dd) 的季度调度、信贷、生产函数、商品市场和账目。美国分支仅提供 [2024Q4 structural 初值](https://github.com/MarketsReplica/US_BeforeIT.jl/tree/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/data/us/baselines)，读取前检查 SHA-256。保留原有 Python 样题和宏观调研目录。

## 离线看结果

Python 3.10 标准库即可。按以下顺序校验文件、从原始表重建月度数据、从已保存的路径重算评分。不加 `-O`。

```bash
(cd raw && sha256sum -c SHA256SUMS)
sha256sum -c SHA256SUMS
python3 panel.py
python3 summarize.py
sha256sum -c SHA256SUMS
```

绘图另用 Matplotlib，运行 `python3 figures/plot.py`。见[英文说明](figures/duration.md)和[排版代码](figures/duration.tex)。

## 完整重跑

使用 Bash、Git、Python 3.10 和 [Julia 1.10.14](https://julialang-s3.julialang.org/bin/linux/x64/1.10/julia-1.10.14-linux-x86_64.tar.gz)。设置 `JULIA` 可指定可执行文件路径。首次运行下载固定提交与 [Julia 锁文件](../macro_review/env/latestenv/)中的依赖，后续复用缓存。默认使用用户缓存目录，可用 `LABOR_CACHE` 指定新目录。原始调查数据已归档，不联网更新。脚本会重写派生数据和结果，最后核验散列。跨平台浮点数、随机序列或库版本可能引起差异。

```bash
bash reproduce.sh
```

- [劳动模块](src/Labor.jl)通过自己的 `Economy <: BeforeIT.AbstractModel` 参与 `BeforeIT.run!`，不覆盖原生模型方法。用 `simulate.jl` 中的 `run_path` 作调用示例。每条路径重新建立经济体。包装后只对 `Economy` 推进季度，内部 `base` 是共享存储。
- [backtest.jl](backtest.jl) 和 [duration_test.jl](duration_test.jl) 只需 Julia 标准库，可直接执行。前者保存两个估计窗的[参数](results/coefficients.csv)、[逐起点预测](results/predictions.csv)，后者保存[失业时长检验](results/duration_test.csv)。每个起点的逐人测试用 32 条路径，每一万人缩为一人，初始就业和空缺均分给 130 家企业，保持起点的就业加空缺总容量一个月。它检验离散抽样和岗位上限的影响。
- [simulate.jl](simulate.jl) 另需上述 Julia 环境和美国初值文件路径。每种规格 64 条路径，种子为 271829–271892。劳动市场另加 100000，初始时长分配另加 200000。模型内部的交易顺序可能分化，同号种子不保证后续冲击完全相同。保留[季度账](results/quarter.csv)与[月度账](results/monthly.csv)。`E0,U0,N0` 是月初人数，`forced` 是强制缩编人数，`months_open` 是本月填补的岗位从发布到填补的月数之和，含发布月。起点仅用实际空缺估计紧张程度，首月建立模型自己的岗位队列，无法知道初始岗位已等待多久。
- [summarize.py](summarize.py) 生成[分时期误差](results/scores.csv)、[季度分位数](results/macro.csv)、[月度分位数](results/flows.csv)、[实际留存率诊断](results/duration.csv)与[历史对照](results/comparison.csv)。分位数来自给定初值与参数下的随机路径，不能解释为真实经济的置信区间。误差为模型减现实，比例以百分点计，空缺除以招聘量为比值。

## 数据和口径

原始文件归档于 [raw](raw/)，检索日为 2026-12-17，保留当时已修订的季调值。美国劳工统计局数据取自圣路易斯联储 FRED。CSV 的原始下载地址为 `https://fred.stlouisfed.org/graph/fredgraph.csv?id=序列号`。[构表程序](panel.py)保存字段对应关系，按年月连接，缺失不补零。

| 文件或序列 | 用途 |
|---|---|
| [CPS 就业、失业、非劳动力状态流量](https://www.bls.gov/cps/cps_flows.htm) | 从就业、失业、非劳动力出发，到就业分别为 LNS17000000、[171](https://fred.stlouisfed.org/series/LNS17100000)、172，到失业为 174、175、176，到非劳动力为 178、179、180。简写均沿用 LNS 前缀和五个零后缀。单位千人 |
| [CE16OV](https://fred.stlouisfed.org/series/CE16OV)、[UNEMPLOY](https://fred.stlouisfed.org/series/UNEMPLOY)、[LNS15000000](https://fred.stlouisfed.org/series/LNS15000000) | 三种状态的人数，千人。流量矩阵不含人口边际进出，因此行列和与分别发布的存量可能不同 |
| [UNRATE](https://fred.stlouisfed.org/series/UNRATE)、[CIVPART](https://fred.stlouisfed.org/series/CIVPART)、[LNS13025703](https://fred.stlouisfed.org/series/LNS13025703) | 官方失业率、劳动参与率、失业者中已失业至少 27 周的比例，百分数 |
| [JTSJOL](https://fred.stlouisfed.org/series/JTSJOL)、[JTSHIL](https://fred.stlouisfed.org/series/JTSHIL)、[JTSJOR](https://fred.stlouisfed.org/series/JTSJOR) | JOLTS 非农岗位空缺、招聘量和空缺率。单位分别为千个、千人次、百分数。企业调查按岗位计，与 CPS 的人口覆盖及调查时点有别 |
| [费城联储 FMP](https://www.philadelphiafed.org/surveys-and-data/macroeconomic-data/employer-to-employer-transition-probability)，[2026 年 11 月工作簿](https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/employer-to-employer/2026/e2e-2026-11.xlsx) | Fujita、Moscarini、Postel-Vinay 基于 CPS 估计的换雇主概率。用 FMP_SA 原始小数，分母为上月就业者。单独估计直接换雇主，包含在就业到就业中，不增加就业总人数 |

[连续面板](panel.csv) 从 2000 年 12 月到 2025 年 9 月。2025 年 10、11 月缺失 CPS 转移，FMP 对应两月为补估，均未计入流量检验。[跨缺口对照](evaluation.csv)单独保留 2025 年 1 月至 2026 年 9 月，整机前进时不读这张表，事后按各指标是否有观测评分。失业率等季度对照取季末月。转移率与时长按月评分。调查修订、发布时间和美国初值编制日期均未重建，符合历史回看用途，不能当成实时预测。
