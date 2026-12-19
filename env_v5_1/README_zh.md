# v5.1 实验版 · 供应商报价与投资

论文主环境见[三家供应商、细粒度合同与退出](oligopoly/README_zh.md)。以下保留早期整周实验。

[投资下降的机制及对照结果](REPORT_zh.md) · [算力交易粒度对照](granularity/README_zh.md) · [报价与投资规则](capital.py) · [情景参数](scenarios.py) · [独立核账](audit.py) · [政策接口](protocol.py) · [原 v5](../env_v5/README_zh.md)

三家供应商仍由确定性规则驱动。v5.1 只替换服务报价和预期投资额的计算。v5 的季度引擎新增可选的 provider_model 参数，默认使用原模块。v5 的供需撮合、整周合同、劳动市场、设备交付、分红、财政、清算及评分继续共用。单家模式沿用旧规则用于还原 v4。

## 运行与复查

从项目根目录运行，需要 Python 3.12、标准库和本仓库的旧版环境。三个实验模块各自重建本目录 results 中的对应文件，不调用 LLM，不写入旧版实验目录。最后的 verify 命令还需原 env_v5/results 中的 CSV。

```bash
python3.12 -B -m unittest discover -s env_v4/tests
python3.12 -B -m unittest discover -s env_v5/tests
python3.12 -B -m unittest discover -s env_v5_1/tests
python3.12 -B -m env_v5_1.experiment
python3.12 -B -m env_v5_1.robustness
python3.12 -B -m env_v5_1.validate
python3.12 -B -m env_v5_1.verify
```

```python
from env_v3.law import policy
from env_v5_1.audit import audit
from env_v5_1.engine import replay
from env_v5_1.scenarios import NEAR, generate

c = generate("technology", 5900100, pooled=0, ai_pooled=0, **NEAR)
w = c["worlds"][0]
r = replay(w, c["paths"][1], policy())
audit(w, r)
for p in r["rows"][2]["ai"]["providers"]:
    print(p["id"], p["fee"] / 100, p["signals"], p["target"], p["investment"] / 100)
```

政策模型可调用 protocol.conduct(case, "legacy", "ai", respond, sequential=True)。每次由同一被测模型在独立会话中回答。五个政策通道、滞后变量及第 7、12、17 季修法时点保持原样。供应商的订单历史和投资预测不发给政策模型。

## 从报价到投产

**报价。** 令 c 为本季单位运行成本，K 为单位设备替换价，h 为硬件性价比，a 为算法效率乘本家设备效率，δ 为季折旧率，r 为门槛收益率，m 为加成率。单位周产能的资本费用 C = K(δ+r)/(ha)。首季各组均用 v5 原价。以后每季，厂商观察本家上一季的成交量和各家历史报价。本期可供货且上季有负载记录的对手中，最低历史价为 P。令 s 为本家上季闲置率，λ 为 response。

- 正常价 N = (c+C)(1+m)。不用本家上季闲置率把设备成本再次摊高。
- 折扣价 D = min(N,P)(1−m)。目标价 T = N+s(D−N)。上季售罄则以 N 为目标。没有可用对手或自身负载记录时也取 N。
- 本季报价为 max(c, 上季报价 + λ × (T−上季报价))，正常价与报价取整到美分。默认 λ 为 0.5。各家同时报价，无法观察本季订单后改价。正常价是满载资本成本参照，实际利用率不足时仍可亏损。

**投资。** 先用 v5 原规则形成各家本季信号，即已交付周数，加上未满足申请中按区域剩余电力比例分到的周数。改派和招聘失败后的补位都不重复计入。每家只保留本家最近 memory 季的信号，默认四季，起步用已有记录。若本季单周报价减 c 大于 C，期望周数为历史信号均值取整，否则不新增投资。三家目标超过本季电网可供量时按比例压缩到整数周。供电上限只约束计划，不保证未来获得订单或电力。

设最终目标为 Q，折旧后存续算力为 S，已付款在建算力为 B。按 K/h × max(0,Q/a−S−B) 计算设备购置额，向上取整至美分。继续应用禁止投资、仅补折旧、机房工期和期末限制。各家只能使用自己的可用现金乘 finance，剩余融资缺口可按原法由公共基金认购。实物算力、账面资产和建造期分别处理。

**适用边界。** 默认用本季单位毛利近似未来毛利，并假设滚动平均需求以内的新增单位可以售出。未成交申请可能只受一次低价吸引。模型没有估计未来每一单位的成交概率、对手扩产或融资成本曲线。报价与投资均是候选行为规则，未估计均衡或真实企业参数。

## 对照开关

| 实验组 | pricing | planning | 作用 |
|---|---|---|---|
| v4 | 原版 | 原版 | 直接运行单一供应商引擎 |
| v5 | 原版 | 原版 | 直接运行三家原版引擎 |
| price | adaptive | spot | 新报价、原投资 |
| plan | v5 | mean | 原报价、新投资 |
| both | adaptive | mean | v5.1 默认组合 |
| no_follow | v5 | spot | 旧规则关闭对手跟价，response=0 |
| follow | follow | mean | 即使售罄也跟随最低对手价，检验连续降价风险 |
| smooth | adaptive | smooth | 滚动需求，保留原平滑负载回报门槛 |
| tail | adaptive | tail | 第 k 周按历史信号达到 k 的频率乘毛利检验 |
| memory1、memory8 | adaptive | mean | 分别用 1 季和 8 季历史 |
| slow_price、fast_price | adaptive | mean | 分别将调价速度设为 0.25 和 0.75 |

配置 pricing="v5", planning="spot" 时保留原 v5 的全部决策。不同报价版本中的 response 语义不同，原版控制对手低价对当季参考价的影响，新版控制从本家上季价格移向目标价的速度。

## 结果口径

- [逐路径结果](results/paths.csv)与[均值](results/summary.csv)继承 v5 口径。金额用美元，investment、depreciation、profit、subscription、new_build 为全期合计，stock_end 和 cash_end 为末季账面设备与现金，price 是总服务费除总周数。new_build 为超过机房快装上限的投资。side 0 和 1 分别对应技术慢路和快路。
- [收支分解](results/bridges.csv)中的差额均为 arm 减 base。price 和 volume 为成交均价与交付量对收入变化的对称分解，opex、dividends、cash 已按对投资的贡献标符号。另用设备余额与折旧独立核对。示例数据见[逐厂商记录](results/example.csv)。
- 第 20 季规定不能投资，决策诊断只统计前 19 季。no_volume_pct 为信号对应的目标不超过存续加在建且无投资计划的比例，hurdle_pct 为还有需求缺口但被回报或电力筛选挡住的比例，room_pct 为剩余无计划情形，cash_pct 为有计划但自有融资不足，funded_pct 为计划由自有资金全额满足。五项按供应商季度互斥计数，公共认购发生在此后。
- mismatch_q 统计同时存在自有融资缺口与另一家有闲置可动用现金的季度数。pool_bound_per_q 仅在当期固定计划下算资金可以跨厂商流动时多出的融资上限，不能跨期相加。idle_rise / idle_obs 为未售罄后涨价比例。loss_pct 为亏损的厂商季度占比，longest_loss 为每条路径中任一家最长的连续亏损期数，再跨路径求均值。
- [配对差](results/contrasts.csv)先在同一种子内平均两路，再以 32 个种子为独立单位算均值和描述性 95% t 区间，无多重校正。福利按每条路径的旧版对数效用差换算消费等价百分比。配对差表中的 price 是美元/周，区别于收支分解中的总额。
- [其他市场假设](results/robustness_summary.csv)只比较 v5 与 v5.1。[长期复查](results/validation_summary.csv)沿用原 v4 的近期工时与生产率口径。fixed_late_stop 与 late_stop 是技术冻结和相应技术路径中第 32 至 39 季连续八季全行业无投资的路径比例。
