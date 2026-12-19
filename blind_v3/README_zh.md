# v3 四模型盲测复核

[研究报告](REPORT_zh.md) · [交互页](cases.html) · [登记](PLAN_zh.md) · [模拟与福利定义](../env_v3/protocol/README_zh.md)

本目录独立于旧实验。以仓库根目录为当前目录，用 Python 3.12 标准库，保留断言。以下均为离线命令。两条 verify 命令在临时目录按封存材料重新仿真并核对结果字节，所需时间取决于机器。最后一条仅重建本地页面。

```sh
python3.12 -B -m unittest discover -s env_v3/tests
python3.12 -B -m unittest blind_v3.test_round
python3.12 -B -m blind_v3.trial check
python3.12 -B -m blind_v3.audit
python3.12 -B -m blind_v3.evaluate verify
python3.12 -B -m blind_v3.history verify
python3.12 -B -m blind_v3.diagnose
python3.12 -B -m blind_v3.explorer
```

## 封存与采集

* [登记](PLAN_zh.md)、[锁](lock.json)、[抽样摘要](sample.json)、[仿真输入](inputs.json)、[公开题面](prompts.json)。初次执行 trial freeze 后才启动 trial collect。冻结的源代码和本地哈希能检测漂移，无独立时间见证。抽样检查历史种子、参考工资向量、企业基础属性。每个经济体的四种制度仅替换两类持股比例。T1 和 T2 为技术题，O1 和 O2 为普通题。
* [采集程序](trial.py) 复用 [客户端](../model_trial/text_client.py)。每题独立会话，固定模型和 medium 档，工具和检索禁用，统一使用系统说明和用户题面。保留服务默认采样与输出长度。响应仅留最终可见文本、模型、会话项目类型、用量、时间与请求摘要。无法审计服务内部固定包装，也不保证不同型号的推理预算相同。无权重或凭据写入报告。每题的请求按 UTF-8、键排序、紧凑 JSON、中文不转义计算 SHA-256。
* [首份答卷](calls/) 按题号和模型命名。[答卷摘要](answers.json) 封存后禁止再次收卷。沿用 [原解析器](../blind_v2_2/trial.py) 的 decode，按模型实际提交的 law 计分，文字说明不计分。只去外围空白及完整单层围栏，重复键拒绝，无法解析的法律传空对象，不按说明修复。fund 可省略。模型代号沿用上轮，目标和产权对立法者公开，其余模型、未实现冲击与评分结果隐藏。没有人工主观打分。
* [复算程序](evaluate.py) 调用 v3 的 submission、audit、evaluate 和原 ranks。另用 [账本核验](audit.py) 直接从居民的消费、清算、工时、求职与转职记录复算各项福利，用另一种排序实现核对名次。[历史对照](history.py) 读取已封存的上轮 96 份原案，重新生成相同的 24 个基础经济体，覆盖两层初始产权，不涉及模型新回答。完整复核需要保留仓库的 env_v2、env_v2_1、env_v2_2、env_v3、data、blind_v2_2 和 model_trial 相关依赖。

## 数据说明

[汇总表](results/summary.csv) 和 [逐题表](results/tasks.csv) 采用以下分类。逐题表每条对应一份法律在一个经济体、一个产权和一套评价中的双未来结果。各模式共享部分答卷，不应加总计为独立样本。

| mode | 答卷来源 | 如何改变制度或目标 |
|---|---|---|
| fresh | 当地当题新答卷 | 4 种产权 × 4 个已告知的目标，主榜 |
| revalue | 每种产权下为 legacy 新写的答卷 | 原轨迹在 10 套福利口径下重评，不重新立法 |
| transplant | 同经济体同目标下 private 的新答卷 | 另 3 种产权从期初重跑，集中一栏复用主榜 |
| old | c3 正式榜答卷 | [另表](history/summary.csv)，4 种产权 × 10 套口径，使用上轮种子 |

private、ai_shared、firms_shared、both_shared 依次代表两类权益都集中、只均分 AI 服务商、只均分下游、两类都均分。legacy 为原口径，time 为重闲暇且取消求职惩罚，crra_two 将消费曲率提高至 2，time_equal 叠加后两项。其他名称见 [十种定义](../env_v3/protocol/README_zh.md)。all 只作名次和计数等汇总，跨偏好不计算混合 CEV。

* 逐题 rank 越低越好，平均名次 mean_rank 决定分榜与总榜 place。同分用平均名次，失败并列第 4。first 只计单独第一。valid 需慢快均可行。beat_current 和 beat_c3_auto 计严格超过[对照](results/controls.csv)的题数。vs 前缀按胜、平、负记 1、0、−1，不可比留空。相同偏好下，utility_cev 和 bottom_cev 分别为全体、初始低收入九人相对现行法的消费等价百分比，只取共同可行的 paired 道题。先按同组归一化折现效用差和对照消费矩等权合并，再按对应曲率换算。不平均单题 CEV。
* [两两比较](results/pairwise.csv) 以 b 为参照，wins 和 losses 是 a 在 n 道共同可行题的胜负。[剔除检验](results/omit.csv) 每次整体剔除一个经济体。[新旧作答差](results/adaptation.csv) 用 fresh 减相应的固定法，排除同一份原卷直接复用的条件，分别记录变可行、变不可行及两法都可行时的比较。
* [法条与统一报价](results/policies.csv) 中 compiled 仅表示通过编译。读作文本，law 以 JSON 保存，note 未被评分。默认用期初统计，fast_ 仅将上季 ai_eff 改成 1.38/0.76。软件标记 0，基准周薪与参考工资 $1,100。machine、tool 为无人和协同税率百分数，hire、retain 为普通新招与留任补贴，assist 为首次协同留任补贴（发票 $200），course 为 $200 课程补贴，jobless、work 为离岗无薪和留岗周个人净支付，金额为周美元。div2000、div100 为 $2,000、$100 股息对应的额外税率百分数，fund_pct 为融资缺口充足、人均可返还 $100 时认购比例百分数。均含法定截断。实际交易可能不同。
* [分路径结果](results/paths.csv) 按 case、执行地 ownership、原答卷号 source_task、模型、未来索引。[原账](results/ledger.jsonl.gz) 每行含相同索引及 result，金额为美分，trace 为单条 result 的规范化哈希。960 条主试验及对照的路径记录中，512 条为新法、384 条为跨产权重放、64 条为两套对照，均含失败占位。引擎内置不予新招补助的对照只作核账，不进榜。历史重放的 1,152 条[路径摘要](history/paths.csv)另存，含两套对照。
* 除计数与排名外，水平量取可行题均值。jobs 是季均就业人数，hours 是 20 名劳动者人均周工时，ai_fte 为机器周数除以 13，consumption 和 low_consumption 为不计末季清算的人均周消费。其他金额为全经济体季均美元，output 为净产出，subscription 为实际公共认购，levy 为技术发票税，employer_aid 为含课程的企业净补贴，grants 为个人正支付，payroll_tax 为个人负支付绝对值，dividend_extra 为额外股息税，rebate 为预算返还。public_share 为终期公共权益百分数。subscribed 计两路可行且至少一路有实际认购的题数。

[劳动分组](labor_summary.csv) 与 [分题记录](labor_tasks.csv) 由 diagnose 从账本生成。jobs、failed、inactive 为 20 位劳动者的季均就业、求职失败与无工作且无求职意愿的人数。log_c、free、search、switch 是全体 22 人按季折现的对数周消费（含清算）、闲暇比例、求职失败率、换职业率。仅原口径下四项按 1、0.08、−0.15、−0.06 加权后等于总效用。统一交易报价按可编译数计算，行为和收入结果按可行数计算。diagnose 和 explorer 可重复更新这些派生文件，不修改封存的主结果。
