# 如何核对这次独立验证

## 先核对顺序和未改动的文件

在本目录运行下列命令，前三项只需要系统文件工具和 Python 3.10 以上的标准库。复算不会访问模型，后两条分析命令会重建同名结果表。

```bash
sha256sum -c freeze.sha256
python3 -B test_score.py
python3 -B check_outputs.py
python3 -B score.py
python3 -B summarize.py
```

[设计清单](design.json)记录每组人口、两种资本归属、成本、技术覆盖速度、题序、模型设置、两套完整英文委托及源文件指纹。[锁定记录](freeze.sha256)保存设计清单的指纹。核对器逐项比较方案、生成器、评分器与测试文件，重算双对、两方向的消费差和符号翻转检验的尾部概率。主评分器枚举各组加减号，独立核对器把同一问题转成挑出哪些组取负号，累加其绝对值。两者必须一致。时间来自本机系统，不提供外部不可篡改证明。

锁定、生成、采集、核验分别在 [design.json](design.json)、[prepared.json](prepared.json)、[started.json](started.json)、[completed.json](completed.json)、[audit.json](audit.json) 留有时间记录。fixed.json 存六项固定政策的两个群体消费增幅。outcomes.json 每行记录的对象包括任务、模型、执行政策序列、无效数量、两项增幅和六轮历史指纹。T 后数字表示净 AI 收益税百分比，open 表示无额外上限，limit10 表示新增投资至多为当期产出的 10%。

## 结果表怎么读

- [配对结果](pairs.csv)每行是一个模型与一个经济，两个目标始终成对。show、hide 分别为完整后果表和隐藏结果，A、B 是英文改写，repeatA 为无表 A 原题复测。switch 为 1 表示两种委托最好的固定政策没有交集。old 是开发集规则，constant 始终免税不限投。两个值都要求两项委托同时答对。D_lower 是点名优先后半数相对优先全体时，后半数消费增幅的变化。D_all 反向计算，全程看全体消费。两者都以百分点为单位。
- [固定选择汇总](fixed_summary.csv)按模型以及所有情景、应换、可保持、较低和较高成本分别汇总。shown_only 和 hidden_only 是同一对题只有该条件通过的数量。loss_difference_pp 是无表相对给表多损失的目标消费增幅。word_flips 比较 A 与 B，repeat_flips 比较 A 与原文复测。两者按单题统计，包含兜底执行政策。
- [动态结果汇总](dynamic_summary.csv)按模型、成本区间、资本归属和写法汇总。word 为 both 表示两种写法一起统计。positive、zero、negative 是 D_lower 大于、等于、小于零的经济数。both 表示 D_lower 与 D_all 同时为正的经济数。first 是六轮比冻结最初政策，commit 是六轮比同写法的无表一次承诺。正数表示六轮更好。
- [逐组差值](blocks.csv)每行是一组新人口，gap_pp 对三个模型、两种归属、两种写法等权。最后两列为 Haiku 与 Gemini 的 D_lower 平均值。统计检验与抽样都在组层面进行。不能把一列 64 对当成 64 组独立人口。
- [判定文件](verdict.json)给出事前标准的机器判定。H1 是给表优势。H2_near 是反转复验，H2_far 是高成本压力测试。cross_cost 表示两层都过关。clean_fixed、clean_dynamic 在相应任务中去掉有无效作答的整组人口，报告保留数据的方向。门槛没有据此改变。
- 重画[论文图](validation.pdf)可在装有 Matplotlib 的环境运行 `python -B figure.py`。

## 从模拟器重放

本次运行使用同级 EconGym-upstream 的指定版本以及项目已有 Python 3.12 环境，依赖见[上层说明](../README_zh.md)。本机解释器为 `/tmp/governor-econgym-venv/bin/python`。在本目录运行 `python -B verify_run.py --controls` 重新模拟固定政策，运行 `python -B verify_run.py` 重建所有已发送的请求并用原答卷重放六轮治理。核验器检查配对人口、技术路径、投资到货、产出、分红和税收账目、返回模型、响应标识及原文复测。不会请求模型。完整核验依赖本机 private 目录里的请求、最终公开答卷和传输错误记录，目录已由本地 .gitignore 排除。没有保存模型私有推理。

新采样会消耗额度。仅在保留上层依赖及代理设置的全新实验副本中，依次运行 experiment.py freeze、experiment.py prepare、experiment.py collect。准备阶段再运行会拒绝覆盖。collect 会跳过已有答卷，遇到无法确认状态的已发请求会中止该模型。重新采集属于新样本，不能用来代替这批原始答卷。
