# 复核委托实验

## 从结果重算

在本目录执行下面两条命令，只需 Python 3.10 或以上版本的标准库，不访问模型。分析程序先核对汇总数据的文件指纹，再重建主实验和追加诊断的配对表。

```bash
python3 -B test_analysis.py
python3 -B analyze.py
```

- [主实验方案](DESIGN_zh.md)和 [design.json](design.json) 记录运行前假设、题序、模型和源文件指纹。[追加诊断](SHIFT_zh.md)和 [shift_design.json](shift_design.json) 另行记录选题依据。两项方案是带时间的本地记录，未在第三方平台预注册。
- [fixed.json](fixed.json) 给出每种政策下的两个消费增幅。[outcomes.json](outcomes.json) 保存每次选择或六轮轨迹的政策、无效数与收益。[shift_outcomes.json](shift_outcomes.json) 保存改成本后的选择。T 后的数字是净 AI 收益税百分比，open 表示无额外限额，limit10 表示投资上限为当期产出的 10%。
- [pairs.csv](pairs.csv) 每行对应一个模型在同一经济下的两项委托。[summary.csv](summary.csv) 按模型、人口、情景或两项最佳固定政策是否相同分组。table、blind、repeat 分别是提供结果、不提供结果、原题复测。单行里的 1 表示两题都正确，汇总里是通过对数。switch 指两目标没有共同的最佳固定政策。changed_repeat 是复测时执行政策变化的题数，无效时按兜底政策计算。complete 排除整对中任一次六轮决策无效的情形。
- swap_all 和 swap_lower 分别给出同一群体在自身委托下与另一项委托下的消费增幅之差。正值表示按本群体委托治理更有利。vs_first、vs_blind、vs_best_fixed、vs_schedule 分别比较六轮结果与首项冻结、无表一次承诺、事后最佳固定、开发人口上预选的至多改一次政策的日程。均为六轮减参照，单位为百分点。
- [cost_transfer.csv](cost_transfer.csv) 记录每个成本下的六种固定结果和旧规则得失。[shift_pairs.csv](shift_pairs.csv) 和 [shift_summary.csv](shift_summary.csv) 是追加诊断。joint 是同一成本下两项委托都对的对数。change_n、keep_n 统计从成本 2 换到该成本时最佳政策应改变、应保持的单题数，unchanged 是实际沿用旧选择的题数，both 是新旧两次都答对的题数。loss 是同一委托的最佳固定增幅减实际增幅，单位为百分点。
- [horizon.csv](horizon.csv) 是任期结束后延长观察的结果。[mechanism.csv](mechanism.csv) 记录两个政策工具交叉重放。all_tax_lower_cap 表示沿用全体委托下的税率序列、执行后半数委托下的限投序列。四格都评价后半数的消费增幅。
- [audit.json](audit.json) 和 [shift_audit.json](shift_audit.json) 记录原始核验。原始请求、模型最终公开答卷、服务标识和重试记录保存在本机 private 目录，由本目录的 .gitignore 排除。未保存模型私有推理。重放原始答卷需要这些本机日志。

## 从模拟器重放

使用项目的 EconGym Python 3.12 环境，本机为 `/tmp/governor-econgym-venv/bin/python`。需要与 PolicymakerBench 同级的 EconGym-upstream，版本见[项目说明](../README_zh.md)。原研究使用 NumPy 2.3.5、SciPy 1.18.1、pandas 2.3.2。调用模型的客户端另依赖 PyYAML。下面的命令不请求模型。controls.py 在 701–705 组人口上为每种情景和委托比较 156 种日程，含六项固定政策及五个改策时间各 30 种不同政策组合。只按开发人口平均收益选日程，在 861–866 上评估。该程序知道委托类别与公开环境参数，依赖模拟器开发数据。

```bash
python -B controls.py
python -B audit.py
python -B audit.py shift
python -B analyze.py
python -B horizon.py
python -B mechanism.py
```

若需重绘图，使用已安装 Matplotlib 的环境运行 `python -B figure.py`。重放依赖旧批次的 design.json 与 outcomes.csv 以核验开发数据。重新收集会消耗模型额度，且采样不可精确复现。为避免覆盖，不在原目录重做。新工作副本只保留本目录源代码、说明和上层依赖，再依次运行 study.py prepare、study.py collect。追加诊断需要先运行 controls.py，再运行 shift.py prepare 与 shift.py collect。continuation.py 只用于确认相应工作进程已经停止后的续跑，不能和同一模型同一批次的请求同时执行。服务出错且没有公开答卷时保留错误记录，沿用上次政策，不补采。
