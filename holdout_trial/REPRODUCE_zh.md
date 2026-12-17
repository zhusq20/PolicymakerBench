# 离线复算 LaborBench 新情景试验

在项目的 `holdout_trial/` 目录运行。若使用离线压缩包，解压后进入 `labor_policy_bench/holdout_trial/`。实测环境为 Linux、Python 3.10.16、NumPy 1.23.5、Bash 与 GNU sha256sum。并行使用 Linux 的 fork。以下命令只使用存档，不需要模型账号或网络。

```bash
# 从已保存的搜索结果逐人复算，重做各表并核对文件摘要
./reproduce.sh check 12

# 或重建两轮全部结果。第二个参数是进程数，会覆盖本目录的派生数据
./reproduce.sh full 12

# 读取胜者的函数、参数，复算一份主试验政策和一份限制版政策
python -B play.py main-23C-model
python -B play.py guarded-11C-cross

# 把指定政策的参数冻结，在另一个情景重放
python -B play.py main-23C-model --task 23E
```

[完整流程](reproduce.sh)检查输入、答卷和脚本的 SHA-256。完整运行从答卷开始，核对所有导出的结果文件。跨平台浮点差异可能改变企业在临界点的选择，进而影响搜索路径。要只检查已存档的文件内容，可运行 `sha256sum --quiet -c results.sha256`。若需重新打包，在原项目运行 `python -B bundle.py`。

## 固定的输入和顺序

1. [协议摘要](protocol.sha256)在向模型提问前写入，包括[方案](PLAN_zh.md)、[题目](prompt.json)、情景生成器、上轮 [Cross 函数](../function_trial/alternatives.py)、解释器、经济计算、优化器、核算程序和校准文件。Cross 源码的 SHA-256 为 `bab45b48e10ce723a0736f0f4d6ab90cdfcbb6aecd0b4bd65ada675bf729ca58`，与上轮一致。时间顺序由本次实验流程记录，摘要用来核对文件内容。
2. [采集脚本](submit.py)沿用之前的 [文本客户端](../model_trial/text_client.py)。GPT-6.3 Astra 和 GPT-6.2 Sol 各三次独立请求，medium，工具和联网检索关闭。无历史答卷、具体测试组合、对照代码或试算反馈。新题要求正好十参数，给出变化范围和新招税结算顺序。每次原文、模型名和运行元数据存入 [answers](answers/)。六份全部通过，上轮答卷未参与搜索。重新采样会消耗额度，且无法保证得到相同设计，不属于复算步骤。
3. 保存[答卷摘要](answers.sha256)和[搜索与核验脚本摘要](runner.sha256)。[情景生成器](scenarios.py)随后用固定种子 2026121701 对八个参数分别在原先范围内取 24 个等宽档的中点，保留九位小数，各列独立洗牌，逐行组合。每组生成 C、H、E 三题，平分的利润比例依次为 0%、50%、100%。生成器检查 72 种组合各不相同，且均与之前的 12 种公开情景和关闭技术情景不同。这批情景沿用相同工资、转岗和股息校准。
4. [contest.py](contest.py)在当前进程中注册新情景，把答卷读取目录指向本轮文件，直接调用 [experiment.optimize](../function_trial/experiment.py)。原实验目录不写入。每套均用同一个 [函数解释器](../function_trial/functions.py)和[经济方程](../function_trial/economy.py)。每个随机种子从五个固定点和 43 个独立随机点出发，固定点各坐标同为 0、0.25、0.5、0.75、1。差分进化 75 代，每代 48 次，越界截断到 0 至 1。余下 1,152 个名额做正反坐标细化。赤字、不可行和重复点均占次数。双方都保留 D 作为兜底。
5. 原权限 main 和附加限制 guarded 分别搜索。后者对双方逐笔截断新招雇主税为零，并将复工个人净补助下限提高到未就业补助减去税后新工资。每版每方共 72 × 6 × 3 × 4,800 = 6,220,800 次，两个版本两方共 24,883,200 次。另有保留解重放、事后起点检查及文件复算，不计入选优预算。
6. [check.py](check.py)核对题目、制度、种子、试算次数、最高分、收支平衡及限制条款。D 由[原模拟器](../simulator.py)独立算出。每次搜索的保留解用[逐人版本](../function_trial/scalar.py)复核。两版共享原始输入和政策函数解释器，分别实现企业选择、转岗、账目和效用计算。[play.py](play.py)从导出的政策代码重新构造规则。无参数时检查全部 288 个赢家。

## 读表

- [main.jsonl.gz](results/main.jsonl.gz) 和 [guarded.jsonl.gz](results/guarded.jsonl.gz) 各有 2,592 行，每行是一套制度、一个情景、一个种子的最高分、参数、可行性计数和四个进度记录。没有保存每一个候选点。[全部制度](results/details.csv)各取三个种子中最高分，a 至 j 是按该行制度解释的参数。chosen 标出各方获胜制度。金额单位为每位初始工人每周美元。
- [对比表](results/pairs.csv)中 best 为双方分别取六套最高。held_out 为留出一整组，仅按其他 69 题的平均效用提升选结构，再读出该结构在留出三题单独优化的参数和成绩。数字标识为只使用单个种子时的结果。[总表](results/summary.csv)的 higher、equal、lower 只看正负，另三列 model_wins、close、cross_wins 按 0.01 个百分点判定。所有差值均以模型减去 Cross。
- 全体每题分数等于 100 乘以 exp(政策平均效用减 D 平均效用) 减 100。gap_pp 是两方此分数之差。direct_cev_pct 直接用两方平均效用之差换算。bottom_gap_pp 是初始工资后 40% 的相应分差。employment_gap_pp 是就业率之差，以初始工人人数为分母。output_gap_pp 是两方相对 D 的净产出变化率之差。
- [初值分析](starts.py)是看到四个搜索记录点后追加的核对。对每次搜索重建原 48 个初值的最高分，再单独统计 5 个固定点、原 43 个随机点、同一随机序列前 48 个点。只报告初始成绩，未替换正式试算。
- [分解计算](accounting.py)为事后描述。平均消费等于人均净产出。平均效用可写作人均净产出的自然对数，减去消费的平均对数离差，再减未就业比例乘 0.15。平均对数离差等于平均消费的自然对数减个人消费自然对数的平均。[分解表](results/accounting.csv)中 output、employment、distribution 已带正负号，三者相加得到 utility。单位都乘了 100。worse_share 是实际重新就业者中，税后工资加个人净补助低于其不就业补助者的人口权重占比，股息与公共返还保持不变。正文举例的假想留任者按 0.9 倍周薪加个人净补助和公共返还，再减零股息时的股息附加税计算，负税表示补助。
