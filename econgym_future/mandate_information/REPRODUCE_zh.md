# 核对方法

## 只用公开结果复算

在本目录用 Python 3.10 以上运行以下命令。只用标准库，离线覆盖生成的汇总文件，不修改答卷。

```bash
sha256sum -c freeze.sha256
python3 -B analysis.py
python3 -B check.py
```

[设计](design.json)含三款模型设置、题序、种子和主要代码指纹。它还锁定[上一轮设计](../mandate_validation/design.json)，其中有完整委托、模拟器及客户端文件指纹。[核对脚本](check.py)检查时序、源文件、是否混用人口、两段平均与最终分数、展示精度是否会误导选最优项，并独立按原始消费增幅重算两项通过数和平均损失。两项正式检验用另一种方式复算概率，枚举被翻负号的路径子集，计算其原始差值之和不大于零的比例。

[分析脚本](analysis.py)为运行前锁定的打分程序。[核对脚本](check.py)和[绘图脚本](figure.py)是锁定后增加的核验和展示工具。后者需要 Matplotlib 和 NumPy。运行 `python -B figure.py` 重建论文图。

## 文件中的数字

- [worlds.json](worlds.json) 的 target 是考场，donors 是另外 16 组模拟。每组 values 为六种政策在两项委托下的消费增幅，half 为两个 30 期增幅，pop 为家庭数组的指纹。每个家庭样本均匹配两种资本归属。每组 error 是账目和时间路径校验的最大误差。
- [decisions.json](decisions.json) 保留每题实际执行的政策及是否无效。T00、T25、T50 是对扣除折旧后的正 AI 净收入征收 0%、25%、50% 的税。open 表示无额外投资上限，limit10 表示新增投资上限为当期产出的 10%。all 指全体，lower 指每期按可支配收入重新排序的后半数。concentrated 指按财富持有资本，broad 指等份。
- [forecast.csv](forecast.csv) 每行是一项委托。best 是考场最优政策，action 是按其他家庭预测选中的政策。loss 为少得到的消费增幅，单位为百分点。donors_agree 为 16 个预测样本中这样选也最优的个数。evpi 是在这 16 个样本中每次预知最优政策比始终选平均收益最高政策多得到的增幅。它仅描述这 16 组的经验分布。
- [items.csv](items.csv) 共 960 个模型选择加 64 个预测规则选择。hit 是单题最优，near 是损失不超过 0.1 点，switch 表示换委托必须换政策。other_only 表示选中了另一委托的最优政策且对本委托不最优。[by_goal.csv](by_goal.csv) 按模型、条件、目标汇总。forecast_optimal 另算模型在独立预测条件下选对表内赢家的次数，属补充诊断。wrong_other_winner 只计必须换政策的题。
- [blocks.csv](blocks.csv) 把同一个成本、覆盖速度和家庭样本的两种归属合并为一组。pool 是三模型等权。n 是配对题数，correct 是两项都对的对数，switch_correct 限于必须换政策的子集。rate 和 switch_rate 为 0 至 1 之间的比例。两类损失单列，合并的 loss 按单题平均。
- [verdict.json](verdict.json) 中 H1 指独立模拟规则的损失是否足够小，H2 指独立预测加平均能否帮助模型，close 指相较真实表的额外损失上限是否低于 1 点，averaging 指已知真实两段结果时预先求平均是否带来达到门槛的帮助。by_model 中 T 和 Tplus 为两种真实数据条件是否各达三项标准。仅方案指定的两项方向检验用于判定，其他 p 值不作为新增检验。
- [audit.json](audit.json) 汇总采集及校验。private 由 .gitignore 排除，只在本机留存请求、模型公开答复及传输记录。没有保存模型私有推理。

## 本机重放

使用原项目的 Python 3.12 和同级 EconGym-upstream，本轮解释器为 `/tmp/governor-econgym-venv/bin/python`。以下三条均不联系模型。第一条重跑 3,264 条轨迹，第二条重建每份请求，与本机存档逐项比较，再核对响应标识和实际执行政策。第三条核对汇总并更新本机核验记录。

```bash
python -B run.py resimulate
python -B run.py replay
python -B check.py --journal
```

完整新采样只适用于保留项目依赖、上轮设计及本轮原始代码的干净副本。依次运行 `run.py freeze`、`run.py prepare` 和 `run.py collect`。最后一步会调用模型并消耗额度。已保存的请求有响应时直接复用，状态未知时中止。再次采样不替换本轮记录。本地时间戳和指纹便于追溯，未在第三方登记。

## 补充的规则对照

这部分[另行锁定](rules/PROTOCOL_zh.md)，使用主实验的同一批场景和评分程序。rules/algorithm.txt 是实际插入题面的英文算法，rules/aggregate.py 独立求解全体消费增幅。只读设备成本与覆盖速度、税率和投资上限，劳动供给归一为 1。两个资本归属的总量算法相同，所以 192 个比较中有 96 种不同的计算输入。后半数没有这种保证。

```bash
cd rules
sha256sum -c freeze.sha256
python3 -B evaluate.py score
python3 -B check_rules.py
```

[pairs.csv](rules/pairs.csv) 每行记录同一模型、经济和提示条件下的两次委托。N 为无表重测，R 为无表且补足计算步骤。all 和 lower 分别指全体和后半数，loss 为消费增幅损失，单位为百分点。joint 表示两次都选对，must_change 表示两种委托没有共同最优政策。补充实验对主实验的 verdict.json 也锁定了指纹。

在模拟环境中运行 `python -B evaluate.py validate` 可复算 192 个全体结果，运行 `python -B evaluate.py replay` 核对每份实际请求和答复，运行 `python -B check_rules.py --journal` 生成[采集核验](rules/audit.json)。均不发新请求。补充对照全新采集顺序为 freeze、validate、collect、score。主实验的事后捷径检查单独运行上一级的 `python3 -B shortcuts.py`。

[主实验核验记录](audit.json)保存数字结果的 SHA-256 指纹。下列核对包括主实验评分表和补充对照的逐对表。

```bash
# 在 mandate_information 目录
python3 -B - <<'PY'
import hashlib, json, pathlib
for folder, field in [('.', 'sha256'), ('rules', 'source')]:
    base = pathlib.Path(folder)
    manifest = json.loads((base / 'audit.json').read_text())[field]
    for name, digest in manifest.items():
        assert hashlib.sha256((base / name).read_bytes()).hexdigest() == digest, name
    print(folder, 'OK')
PY
```
