# PolicymakerBench 2.1.0-c2

本目录是独立的新版环境，基线保留在 [env_v2](../env_v2/README_zh.md)。[逐项验收](ACCEPTANCE_zh.md) 汇总实测结果。[公共题面和计分协议](protocol/README_zh.md) 说明交易、统计发布、福利、财政边界与开发搜索。工程验收不构成现实政策或新模型表现的证据。

## 安装与重建

在仓库根目录使用 CPython 3.12。在全新虚拟环境中安装锁定依赖。NumPy 仅供旧版样题及附录复核使用，季度模拟器和离线重放只使用标准库。保留基线代码和数据目录。精确哈希比对建议在相同 Python 版本和平台复算，跨平台数学库末位差异也可能影响摘要。

```sh
python3.12 -m venv .venv-c2
.venv-c2/bin/python -m pip install -r env_v2_1/requirements.txt
source .venv-c2/bin/activate
```

| 操作 | 单条命令 |
|---|---|
| 新版单元、配对和全部封存账测试 | `python -m unittest discover -s env_v2_1/tests -v` |
| 重放第一道技术降价题的快速路径，保存逐人逐企明细 | `python -m env_v2_1.experiment sample > /tmp/peb-c2-sample.json` |
| 从已封存的法律、经济体、冲击和引擎离线重建，摘要相符后覆盖本版报表 | `python -m env_v2_1.experiment rebuild` |
| 在临时目录复算并只读核对清单 | `python -m env_v2_1.experiment verify` |
| 单独核验 c1 基线 | `python -m env_v2.experiment verify` |

首次实验使用 `python -m env_v2_1.develop`、`python -m env_v2_1.pilot` 做开发搜索和预演，再以 `python -m env_v2_1.experiment freeze` 锁定清单，用 `python -m env_v2_1.experiment accept` 一次生成验收样本和结果。封存后禁止在原版本重新搜索或抽样。上述重建命令不再搜索、抽样或调用模型。

## 接口与证据索引

* [scenarios.py](scenarios.py) 沿用 c1 的共同基础经济和两条冲击，用独立随机流追加技术及培训属性。给答题者提供 `brief(world)`、公共规则和 [fields.json](protocol/fields.json)。`engine.submission(source, world, paths)` 锁定一份法律并执行所有未来。不得把私有 world 和路径交给答题者。
* [production.py](production.py) 处理投资前的生产合同、空岗工资、短租、学习和课程。[market.py](market.py) 先报价再用延迟接受算法撮合。[scalar.py](scalar.py) 独立按轮逐笔验证。[engine.py](engine.py) 负责结算、福利、发布和无新招抵免对照。共用账务、场景基础与评分函数依赖原版，纳入新版源文件摘要。
* [开发搜索](protocol/development.json) 和 [预演](protocol/preflight.json) 与 [封存法律](protocol/lock.json)、[运行清单](results/manifest.json) 分离。开发中的阶段性尝试放在 protocol/round1 至 round3。封存输入 [inputs.json.gz](results/inputs.json.gz) 包含实际简报和实现回放所需的私有状态。清单按解压后的内容计算 SHA-256。
* [diagnostics.json](results/diagnostics.json) 列出每个样本的所有比较、可行状态、失败标记、触发时间与不确定性。[mechanisms.json](results/mechanisms.json) 的三列为 c1 法律在 c1、c1 法律在 c2、c2 法律在 c2 的同样本复算。[bridge.json](results/bridge.json) 是前两列的逐样本结果。第三列还改变了候选池与求解方法，不能归为纯机制变化。
* [paths.csv](results/paths.csv) 每行是一种角色和未来。按 id 查 [ledger.jsonl.gz](results/ledger.jsonl.gz) 中的各季度账和 [ledger_index.json](results/ledger_index.json) 的逐路径摘要。同地同法律同条件只执行一次。events 记录渠道、编号、表达式分支和值。changes 记录相对分岔前公布值的实际合同财政差额。counterfactual 给出无抵免录用与净增岗位。groups 保留三类居民与企业分组账。金额按分，周报价和统计按美元，CEV 按百分数。machines、assisted、emergency、raises、unfilled、mismatch 为累计企业季数，emergency 已包括在 machines 内。training 为课程次数，trained 为末次记录中持有新增证书的人数。
* [固定对照](results/baselines.csv) 按普通委托和技术开关单列。[兼容性榜单](results/models.json) 仅复用旧模型七税率答卷。未来权重、低收入组、最差路径、就业、产出、债务、共同可行福利差及剔除争议的结果随表提供。
