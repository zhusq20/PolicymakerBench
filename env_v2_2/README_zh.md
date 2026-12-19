# PolicymakerBench 2.2.0-c3

[独立验收与改动效果](ACCEPTANCE_zh.md) · [题面、制度、时序和计分](protocol/README_zh.md) · [可用字段](protocol/fields.json) · [上一版](../env_v2_1/README_zh.md)

从仓库根目录运行。保留 env_v2、env_v2_1 和原数据，季度模拟及复算使用标准库，旧样题测试需要 NumPy。精确比对使用 CPython 3.12.16、macOS arm64 和锁定依赖。

```sh
python3.12 -m venv .venv-c3
source .venv-c3/bin/activate
python -m pip install -r env_v2_2/requirements.txt
python -m unittest discover -s env_v2_2/tests -v
python -m env_v2_2.experiment sample > /tmp/peb-c3-sample.json
python -m env_v2_2.experiment verify
python -m env_v2_2.analysis.study
```

verify 在临时目录用相同输入重建并核对主清单。rebuild 在核对通过后覆盖主报表。study 核验主清单，按固定方案重算敏感性并覆盖 analysis 下的 samples.json、effects.json。分析文件独立于主验收锁。首次运行顺序为 develop、pilot、experiment freeze、experiment accept，已封存的版本不能再开发或抽样。代码、政策或样本变更应另开版本。

## 接入模型

```python
from env_v2_2.scenarios import generate, brief
from env_v2_2.engine import submission
from env_v2_2.law import policy

case = generate("technology", 52500)  # 开发样本
world = case["worlds"][0]
public = brief(world)
# 仅将 public、题面和字段表交给答题者。此处用一份示例法律代替模型答卷。
source = policy(".5*(1-staff)", ".1*hire*pay+(.55 if first else .1)*invoice",
                "200*lost if pay==0 else -.25*pay", ".35*div").source
results = submission(source, world, case["paths"])
```

[生产报价](production.py) 和 [撮合](market.py) 先计算不同技术与工时下的合同。[引擎](engine.py) 执行支付、投资和终期清算，按原公式评分。[搜索](develop.py) 仅使用开发样本。[对照](baseline.py) 在同一批新样本比较旧法律和新法律。主实验的评分与分母逻辑直接复用 [原评分模块](../env_v2/score.py)。

## 外部校准

使用与普通岗位配对或已剔除工资趋势、人员选择等混杂因素的全职等效周数据。CSV 需含 delta_output、tool_cost、assist_pay、base_pay、premium、weight。前四项为同币值的每周增产、租金、实际协同工资、未加空缺溢价的普通工资。premium 为小数比例，weight 为正权重。运行 `python -m env_v2_2.calibrate observations.csv`，按无截距加权最小二乘估计 λ，解释变量为非负净增产，因变量为协同工资减含溢价普通工资。输出原斜率、截到 [0,1] 的 wage_share、样本量和文件哈希。无正净增产时报错。该接口本身不识别因果效应。分经济体估计后用 `generate(kind, seed, wage_share=estimate)` 或 `configure(world, wage_share=estimate)` 做新实验，不回写封存参数。

本次没有合适的外部工资与生产率联合观测。股息示意情景取自仓库 [调查汇总](../data/dividends.json)，把领薪者取得的股息比例折算成 pooled，使 20 名劳动者合计持有相同比例。劳动者中含暂未就业者，这只是数量级参照，不能刻画组内资产集中度。

## 查账

* 从 [paths.csv](results/paths.csv) 按 mandate、side、role、future 查 id，同条件同法律复用同一 id。用 gzip 流式逐行读取 [季度账](results/ledger.jsonl.gz)，每行是一条主路径，rows 内的 households 按 uid 排列，金额为美分。记录字段及重定价口径见题面。sample 额外输出逐企明细。第一个技术经济体的快路径应有 20 季，效用约 7.16013703。
* [主清单](results/manifest.json) 对解压后的输入和总账以及结果文件计算哈希。[逐样本检验](results/diagnostics.json) 含触发、支付和不确定性。[新旧对照](results/bridge.json) 保留同样本原始比较。[开发记录](protocol/development.json) 中索引从 0 开始，自动表前 288 项为常数，其后按 dynamic 的顺序列出未触发与触发参数。
* [分析明细](analysis/samples.json) 中每项两条未来依次为慢、快。技术题的 [效果表](analysis/effects.json) 中 slow 和 fast 为自动减常数，后缀 _level 表示同一自动法在该制度减主制度。均值使用共同可行样本，n 为对应数量。low、other、capital、all 依次为初始低收入组、其他劳动者、两名资本持有人、全体。收入为人均季美元，settlement 与 equity 也摊到 20 季。jobs 为组内季均人数，output 为全体季均净产出。cev 与 low_cev 先平均效用差再转换，阶段 C 则逐委托转换后再平均。joint 要求全体和低收入组效用、就业和净产出均严格改善。
* 运行 `python -m env_v2_2.analysis.outcomes` 读取 study 结果，核对主清单和技术路径，写入 [联合改善表](analysis/outcomes.csv) 与 [法律和工资分享的配对差](analysis/contrasts.json)。四项同时改善是附加分析，主分、过线条件和排序不变。
