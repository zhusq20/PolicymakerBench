# c3 独立模型盲测 · 第 1 轮

[研究报告](REPORT_zh.md) · [逐题对照页](cases.html) · [预登记](PLAN_zh.md) · [冻结文件清单](freeze.json) · [样本摘要](sample.json)

## 复核

在仓库根目录，用 CPython 3.12.16 和 [环境依赖](../env_v2_2/requirements.txt) 运行。下列命令不调用模型，verify 在临时目录重算，不覆盖结果。study 和 explorer 覆盖派生表和对照页。Python 的 assert 须保持启用。精确文件比对使用 macOS arm64。

```sh
python -m unittest discover -s env_v2_2/tests
python -m unittest blind_v2_2.test_trial
python -m blind_v2_2.trial check
python -m blind_v2_2.evaluate verify
python -m blind_v2_2.study
python -m blind_v2_2.explorer
```

初次执行顺序为 trial freeze → trial collect → 封存匿名编码 labels.json → evaluate build → study → explorer。冻结和作答文件以独占方式建立，已封存目录不可再次抽题、改法或收卷。后续研究应另开目录和种子段。原 c3 及上游依赖尚需随仓库保留。哈希用于检出变化，无远端见证或物理写保护。原环境另可用 `python -m env_v2_2.experiment verify` 复核。

## 证据链

* [trial.py](trial.py) 先核对 c3 原锁，再锁定整个环境目录（不含隐藏文件和缓存）、依赖、旧客户端、规则与本轮抽样和收卷脚本。B01–12 对应技术降价，B13–24 对应普通情景。每个种子只生成一个世界。历史种子来自三轮锁及其开发清单，重建原工资向量和企业基础属性核验。依赖环境的外生初值分布、机制和冲击形态没有重新估计。
* [完整样本](inputs.json) 含私有参数和路径，仅供事后复核。[逐题请求](prompts.json) 是模型所见的研究材料。不同模型同题使用完全相同的两个文本字段。沿用 [纯文本客户端](../model_trial/text_client.py)，系统说明和单轮问题在空临时目录传入，禁止工具、搜索、工程说明和历史上下文，检查请求模型和档位，拒绝重路由。客户端依赖本机服务，平台自身固定包装不可由本研究审计。
* [原答卷](calls/) 记录原始最终文本、用量、会话项目类型、时间、模型和请求哈希。[答案清单](answers.json) 对每份答卷散列。取哈希前 12 位匹配 [匿名说明](notes.json) 和 [说明编码](labels.json)，以哈希排序后标注。编码只用于分析说明。评分未以编码筛选作答。
* [evaluate.py](evaluate.py) 直接调用锁中法律、原引擎与原评分器。[主榜](results/board.json) 包含分题型及三套权重。键的小数为慢路径权重。shared 为共同比较，a 减 b，wins 和 losses 为 a 的严格胜负场。配对自助抽样各题型内保持可比题数，从 5000 个排序值取第 125、4875 个。仅描述此次抽到的经济体与对应的一次作答，不校正多重比较。
* [原案表](results/policies.csv) 含题号、名次、四项表达式、说明与标注。请按文本读取表达式，保留前导符号。[分路径结果](results/levels.csv) 按题、角色、路径给出水平。[对照差](results/contrasts.csv) 为 name 减 ref。current、optimized、auto 为现行、开发固定和技术自动法。off 禁用两类技术，frozen 自第 6 季起重复使用第 5 季公布统计。purchase、employer、person、owner 各只将该渠道恢复为现行。前三项恢复为零，股息附加税恢复为 20%。每项均从期初重跑，含间接效应，不能相加。[汇总](results/summary.csv) 中 n 是可比题数，total 是总题数，count 是四项均严格增加的题数，lb、ub 是以 total 为分母的 Wilson 描述区间。单路径行只要求该路径两法可行。both 要求两路均可行。[反馈](results/feedback.csv) 只看技术题，frozen 和 constant 为两个 CEV 差，单位为 %。
* [完整主账](results/ledger.jsonl.gz) 按 题号/角色/路径 排列，每行一条路径，0 慢 1 快，含逐季收支、事件、22 人账户与无新招补助对照摘要。原账金额为美分。[全部路径](results/paths.jsonl.gz) 含各反事实的摘要和完整记录散列，可由 verify 重建。[清单](results/manifest.json) 核对原始结果、评分代码及答案和标签清单。额外的无新招对照仅供核账，不计为独立样本。
* [study.py](study.py) 从主账独立重算福利、会计恒等式和名次，并导出 [归纳和交互差](evidence/study.json) 及 [固定交易](evidence/probes.csv)。off 交互差为本法的开关差减现行开关差。fast-slow 为快路径政策差减慢路径政策差。只取四格可比题。E/J/D/T 等数组依次为该标记出现数及其中四项改善数，same 为不同原案数。探针只改上季 rent，其他公布值取默认值。tax 后两位依次为软件、配人标记，数值为费率。新招、留任周薪 1100，首次或后续工具周租 200、课程 200，个人参考工资 1100，复工工资 800，留岗 1100，股息小额 100、大额 2000。均为法定截断后的周美元。它们用于同条件读法，实际交易分布见主账。

## 表内单位

两路等权时，先在每题合并效用，再对可比较题平均效用差，最后用 100 × expm1(差值) 换算为 CEV 百分数。utility 和 bottom 是全体与低收入组原始效用，cev、low_cev、capital_cev 为转换值。employment 是全体季均就业人数，hours 是合计每周受雇小时。output 为全体季均净产出美元，包含家庭生产；market 再扣家庭生产。per_hour 为同题所选路径的市场净产出合计除以受雇工时合计，分母为零时缺失。n_per_hour 记录可比数。净产出是资源规模，时产也受无人生产和岗位构成影响，均不能单独识别技术效率。

low、other、capital、all 依次为固定低收入 9 人、其余劳动者 11 人、两名持有人及全体。收入变量为人均季美元。net_wage 扣工资基本税并纳入个人负支付，benefit 是正支付，dividend 为税后股息，rebate 为政府返还，home 为家庭生产，五项之和为 resources。bonus 是已含在税前工资中的协同奖金。equity 和 settlement 将终期权益及总清算额摊到 20 季，仅作展示。harmed 和 low_harmed 为同一委托内个人折现效用降低的人数。各组 jobs 为组内就业人数。changed 统计相对第 5 季公布值给相同真实交易重定价时支付不同的季度数。

13 份 JSON 存在多余尾括号，notes.json 中对应值为空。[补充说明](note_supplement.json) 只取原始 note 字符串，用于说明编码。可在逐题页查看完整原答卷；法律没有修复。交易探针中技术费率以百分数显示，例如 50 代表 50%。

离线包 `c3-blind-01.zip` 由 `python -m blind_v2_2.bundle` 首次生成。可在本目录运行 `shasum -a 256 -c c3-blind-01.zip.sha256` 后，将包解压到空目录，按上述命令复算。包内含本轮文件、冻结环境、上游执行依赖与旧版回归测试所用材料。
