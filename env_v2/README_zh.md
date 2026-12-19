# PolicymakerBench 季度环境 2.0.0-c1

一次提交四个政策表达式，独立执行两条 20 季路径。新版只读仓库旧数据，所有开发记录、预登记和结果都在本目录。先看 [逐项验收](ACCEPTANCE_zh.md) 和 [题面与计分](protocol/README_zh.md)。原始目标见 [ENV_V2_zh.md](../ENV_V2_zh.md)。

## 从仓库根目录复算

实测 CPython 3.12.16、NumPy 2.3.5。用空虚拟环境运行下列命令。NumPy 仅用于旧版复核，季度引擎、计分和重建只使用标准库。精确哈希校验建议使用相同 Python 版本和平台，数学库的末位差异也可能导致字节比对失败。

```sh
python3.12 -m venv .venv-v2
.venv-v2/bin/python -m pip install -r env_v2/requirements.txt
```

每项操作各一条命令。以下用虚拟环境内的 python，可先执行 `source .venv-v2/bin/activate`。

| 操作 | 命令 |
|---|---|
| 全部测试，含旧版复核和封存账逐条检查 | `python -m unittest discover -s env_v2/tests -v` |
| 重放样例 71800 的第一条未来，保存完整的逐人、逐企业和财政记录 | `python -m env_v2.experiment sample > /tmp/peb-v2-sample.json` |
| 离线重建全部结果并比对，通过后才替换本版报表 | `python -m env_v2.experiment rebuild` |
| 只读检查封存件，再在临时目录复算全部结果 | `python -m env_v2.experiment verify` |
| 只读复核原附录 | `python -m env_v2.legacy` |

不需要联网、模型密钥或再次搜索。保留根目录的 `data/calibration.json` 及原实验目录。重建依赖封存版本、[输入和冲击表](results/inputs.json.gz)、[政策及源文件哈希](protocol/lock.json) 和 [运行清单](results/manifest.json)。清单对压缩文件按解压后的内容取摘要。评分故障中断整次构建，不以模型失败代替。若修改引擎，使用新版本和未使用过的验收样本，不覆盖此封存包。

## 程序入口与证据

* [law.py](law.py) 按 [字段表](protocol/fields.json) 解析白名单表达式。对新答卷使用 `engine.submission(source, world, paths)`，只向答题者提供 `scenarios.brief(world)` 和公共规则。不要把私有 world 或 paths 交给答题者。场景由外部驱动，表达式没有状态和模拟器入口。
* [market.py](market.py) 先定岗位再撮合和支付。[scalar.py](scalar.py) 独立按笔计算单期结果。[engine.py](engine.py) 的 paired 在同一初始状态和冲击下关闭新招抵免，用企业与岗位编号识别共同录用。
* [score.py](score.py) 计算两类检验和模型名次。[experiment.py](experiment.py) 负责封存与报告。开发阶段使用 `python -m env_v2.develop` 在 [开发集](protocol/development.json) 搜索，随后依次执行 `freeze`、`accept`。本版已执行并禁止重复生成验收集，复算请用上表的命令。
* [分情景原始分](results/paths.csv) 每行标记委托、地区、策略、未来、自动化开关和账本 id。同一委托内完全相同的法律及运行条件复用一份账本。按 id 查 [逐季 JSONL](results/ledger.jsonl.gz) 和 [逐路径摘要](results/ledger_index.json)。金额为分，工资报价与统计为美元/周，比例为小数，CEV 为百分数。events 依次为渠道、收款人或企业编号、分支列号与真假记录、交易金额。groups 汇总三类居民和企业的流水与季末存量。counterfactual 为当季无新招抵免对照。
* [两类诊断](results/diagnostics.json) 包括所有样本、失败标记、控制组效用、触发季度、受益人数、减税额、支出和不确定性。[固定策略](results/baselines.csv) 单列每题开关自动化结果。[模型榜](results/models.json) 只演练旧答卷的评分与重算，含原始分、名次、共同可行差值、权重敏感性和排除争议题后的结果。

本版使用合成微观经济体，行业工资相对值来自原样题的职业中位数。投资、家庭生产、劳动供给和终期清算均为显式模拟假设。普通情景、诊断题和模型演练的解释范围不同。未执行历史留出检验、40 季长期试验或独立盲测。
