# PolicymakerBench v4 · 从资本投资到人工劳动

[实验结果与局限](REPORT_zh.md) · [模型参数](scenarios.py) · [资本与价格](capital.py) · [订单与用工](production.py) · [季度结算](engine.py) · [LLM 题面](protocol.py) · [BibTeX](sources.bib)

v4 将超级智能视作一种未来生产技术。可积累的实物算力提供自主劳动服务，服务按周收费，收益按所有权分配。用任务资格、相对周产出和复制成本描述这一情景。这个经济假设本身不能证明通用认知能力。保留 24 家单岗企业、20 名潜在劳动者、2 名纯投资者、一家本地 AI 服务商和 v3.1 的福利评价。

## 运行

在项目根目录使用 Python 3.12。只依赖标准库及本仓库现有 env_v2、env_v2_2、env_v3、env_v3_1 模块。不要单独复制 env_v4。实验以相同文件名重建 results 下的 CSV，不读写原答卷。

```bash
python3.12 -B -m unittest discover -s env_v4/tests
python3.12 -B -m env_v4.experiment
python3.12 -B -m env_v4.calibration
python3.12 -B -m env_v4.validate
```

一次提交的最小示例

```python
from env_v3.law import policy
from env_v3_1.score import evaluate
from env_v4.audit import audit
from env_v4.engine import submission
from env_v4.scenarios import generate, NEAR, SUPERINTELLIGENCE

for settings in (NEAR, SUPERINTELLIGENCE):
    case = generate("technology", 88001, pooled=0, ai_pooled=0, **settings)
    world = case["worlds"][0]
    paths = submission(policy().source, world, case["paths"])
    for result in paths:
        audit(world, result)
    print(evaluate(world, paths))
```

- **NEAR** 为近期参照设定。对照外部近似指标选择初始算力 52、芯片性价比年增 5%、软件效率年增 1%。用于近未来比较时建议显式传入此配置。
- **SUPERINTELLIGENCE** 让全部任务具备技术资格，无人周产出为原有无人模式的 5 倍，新芯片性价比年增 49%，用电上限每五年乘 3。是压力测试，未预测实现日期。
- 不传预设时保留开发期的高增长参照组，初始算力 39、芯片年增 20%、软件年增 10%。其生产率增长过快，保留以复查校准前结果。三种设定前五季技术不变，之后慢路取上述年增速的一半，快路取全部。供电上限从首季按季度复合变化。每路默认 20 季，可指定 horizon=40。
- 多轮修法调用 protocol.conduct(case, "legacy", "ai", respond, sequential=True)。沿用五个法律通道和第 7、12、17 季修法窗口。额外公开历史容量、价格、供电、期初算力与期末在建额。法律字段 ai_eff 表示软件效率，ai_share 的分子为已买 AI 工作周，不能解释为已替代工时比例。scenarios.challenge 生成工资或能源不同的两地，支持 home 和 orders 反转冲击。

## 生产和核算

设投入为美元，账本用美分，时间步长一季。以基期一单位算力可提供的工作周为单位。设备账面余额包括已付在建款。实物算力只含投产设备。变量名可在代码和每季 ai 记录中查到。

1. **投资和交付。** 芯片性价比为 J，服务器在初始总投资中占 s。当其他设备成本不变时，整套设备性价比为 h=1/(1−s+s/J)。第 v 季购买 I 美元设备，在投产季新增 h_v I / unit_cost 算力。已投产算力和账面设备按季折旧，在建款不折旧。在建项目锁定订购价，工期内没有算力。初始额外空位 spare=13，空位和折旧腾出的空间次季可用，超出部分需 build 季。项目只在评测期内能投产时才获批。下季可用不代表当季可分红。
2. **供给。** 已安装算力 Q，算法指数 a，供电上限 E，单位人工劳动能耗 e。季度可售周数为 floor(min(aQ, E/e))。单位能耗为 1/(a × 额外能效指数)。算法进步可同时惠及旧设备。E 和 e 采用基期标准周用电量归一化，没有实测千瓦时标定。
3. **销售。** 基准周产值 R 为初始参考周薪乘企业生产率，与当期加薪分离。企业资本继续增加潜在周产值。每季每一份活动订单的总销售上限为 13 × R × demand_ratio，默认系数 1.25。人工和协同按 20 或 40 小时计算潜在销售后截断。无人周产值 b 为全职潜在周产值乘 (1+robot_gain+经验) 再乘 productivity。上限为 D 时，购买 min(13, ceil(D/b)) 周，销售 min(D,13b)。补位时窗口变为 10 周、订单上限剩 10/13。采购税和服务费按实际周数结算。容量不足时跳过装不下的订单，继续尝试更短的订单。
4. **费用。** 基期设备归一化价格与运行成本基数均为 2600 美元，可分别调整。每周运行费为 opex_basis × (313/a + 594 × energy_price × e)/(4 × 37883 × 0.71)。初始约 21.92 美元。周报价为运行费加单位周重置成本 unit_cost/(a h) 乘 (wear+hurdle)/max(0.25,u)，总和再乘 (1+markup)。初始约 395.74 美元。u 初始 0.71，本季结束时按上期 75% 和本期负载 25% 平滑，无容量时不更新。定价先于本期需求。
5. **投资决策。** 单位新增投资的预期季度经营毛利超过折旧率与门槛收益率之和才投资。用最新利用率和当前价格预测，对当季申请周数与能源限制取小，扣存续算力与已付在建算力。先用服务商现金乘 finance 的可动用份额，再由公共基金在法律允许范围内认购缺口。新投资均计为进口资本品，服务商与下游之间的服务费在合并时抵消，只有运行进口、设备折旧及其他外部投入扣减国内净产出。[独立核账](audit.py)逐季检查项目、算力、工时、发票、资产、财政、居民及终值。

## 参数出处

以下引用键均见 [sources.bib](sources.bib)。文献有自己的地理范围和时间单位。表中列明本模型的换算或额外假设。

| 来源 | 原始信息 | v4 用法 |
|---|---|---|
| [GATE](https://epoch.ai/publications/gate) · erdil2025gateintegratedassessmentmodel | 年连续算力折旧强度 0.30 | 季折旧 1−exp(−0.30/4) 约 7.23%。模型暂令物理退役与账面折旧同速 |
| [Epoch AI 数据中心](https://epoch.ai/data-insights/ai-datacenter-cost-breakdown) · epoch2026aidatacentercostbreakdown | 美国假设性 1 GW 设施。总初始投资 37883、服务器 21188、年运行成本 907、其中电费 594，均为百万美元。利用率 71% | s=21188/37883。按比例换算周成本，将全部运行项视作随服务量变化的外购投入。服务器价格随芯片性能调整属于简化。原数据采用 CC BY 许可，换算由本项目完成 |
| [Epoch AI 芯片价格性能](https://epoch.ai/data-insights/chip-performance-per-dollar) · epoch2026chipperformanceperdollar | 2023 至 2025 年末新购芯片每美元性能年均提高约 49% | 只在高速情景延续，不重估已有设备。整套设备提升小于芯片 |
| [IEA 电网](https://www.iea.org/reports/electricity-2026/grids) · IEA2026Electricity | 数据中心新建常需 1 至 3 年 | 新建取 4/8/12 季，默认 8 季。既有机房扩容的 1 季为假设 |
| [IEA 能源展望](https://www.iea.org/reports/key-questions-on-energy-and-ai/executive-summary) · IEA2026EnergyAI | 2025–2030 年全球数据中心用电 485 至 950 TWh，AI 专用中心约为原来三倍 | 950/485 与 3 仅用于供电上限增长情景。真实需求和供电上限口径不同，超过五年继续复合属于情景外推 |
| [MGI](https://www.mckinsey.com/mgi/our-research/agents-robots-and-us-skill-partnerships-in-the-age-of-ai) · Yee2025Agents | 美国付薪工时技术潜力约 57%，2030 年中间采用情景约 27% | 资格阈值 0.60 是粗略设定。27% 用于拟合岗位代理指标，另按基期实际工时加权复查 |
| [OECD](https://doi.org/10.1787/a5319ab5-en) · Filippucci2025G7 | 美英十年劳动生产率年增速贡献 0.4 至 1.3 个百分点 | 以区间中点 0.85 作为近似拟合目标 |
| [IMF 2026 年 4 月报告第 1 章](https://doi.org/10.5089/9798229035910.082.CH001) · IMF2026Obsolescence | 专栏 1.4 讨论设备过时与融资风险 | 作为解释局限的依据，未把技术淘汰期限直接当作折旧率 |

原参考工资标度、2600 美元归一化价格、2% 季门槛、10% 加成、25% 报价利用率下限、65% 分红、初始能源上限 78、空位 13、1.25 订单系数、5 倍无人生产率均属模型设定或沿用旧版。履约期与福利函数也属于制度选择。没有机构给出超级智能每周劳动的市场价格。
