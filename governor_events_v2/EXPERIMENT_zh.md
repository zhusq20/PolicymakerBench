# 模型收卷：停止改题，先完成两条开发路径的预跑

**当前授权已更新。** 用户要求三家原型号通过已验证的 CLIProxyAPI 和缓存方案完成新预跑，通过后自动冻结并开跑每家 48 题，同时起草论文。执行入口、验收和统计口径见 [本轮方案](STUDY_zh.md)。下文描述旧 `pilot_results/` 及历次独立诊断，其暂停状态与数据原样保留，不限制新 `study_results/` 的已授权执行。

2026-12-19，用户同意开跑，并指定 Gemini 通过 CLIProxyAPI 接入。

**当前已按用户要求暂停。** Claude、Gemini 的第一条 40 季路径完成，GPT 保存至第 29 季；没有启动正式实验。第一条路径结果和 token 预算见 [暂停检查](pilot_results/PAUSE_REVIEW_zh.md)。以下命令仅作操作说明，不代表自动恢复。

暂停期间完成了 [缓存检查与节省估算](cache_review/README_zh.md)，未新增模型调用。原客户端实际还会附加环境说明；本轮对比了传输层可见文字，未以删除这些说明换取缓存。候选客户端独立保存，尚未接入收卷。

随后经单独授权，完成 [24 次真实缓存对照](cache_review/live_results/README_zh.md)，总用量 396,095 token。测试答卷不计入实验成绩，未推进经济模拟；两个测试进程已结束，完整收卷仍暂停。

随后应用户要求，完成 [24 次 Gemini 独立前缀对照](cache_review/isolated_results/README_zh.md)，避免两组重复题目互相预热，并平衡请求顺序。固定标记确实稳定了上游会话编号，但两组缓存读取均为 0；新增用量 389,969 token，不计入治理成绩，完整收卷仍暂停。

进一步按用户要求完成 [8 次原样重复检查](cache_review/repeat_results/README_zh.md)：完全重复请求可以命中约 80%–86% 的输入缓存，换季度后均为零，再重复新季度又能命中。固定会话编号不足以复用逐季题目的公共前缀。新增用量 131,973 token，没有恢复治理收卷。

再按用户要求完成 [16 次分块对照](cache_review/blocks_results/README_zh.md)：上游实际保留了 22/23 个文本块，跨季度前 21 块不变、拼接文字与参数相同，但两条路径的跨季度缓存读取仍全部为 0；原样重复继续命中。新增用量 283,349 token，未修改正式客户端，治理实验仍暂停。

随后按用户要求完成 [保留旧消息、只追加季度信息的对照](cache_review/append_results/README_zh.md)。先用 6 次发现旧入口合并用户消息，再通过 Gemini 原生入口完成 8 次有效对照，实际保留旧消息边界且无先前答卷。跨季度两组缓存读取仍为 0，原样重复读取约 84%–88%。共 14 次、261,977 token，正式客户端及代理配置未改，治理收卷仍暂停。

再经用户明确要求，完成 [16 次带入上一季最终答卷的小对照](cache_review/conversation_results/README_zh.md)：两条路径交换发送顺序，不带答卷的跨季度缓存读取均为 0，完整保留最终答卷及原生续接标记后为 88.62% 和 79.15%，按输入加权为 84.11%。实际代理同时推进对话进度字段，不能分离各项机制的作用。总用量 320,272 token；这批答案改变了独立作答条件，全部单独保存，未计入治理成绩，也未修改正式客户端或恢复收卷。

随后按用户要求完成 [12 次 thoughtSignature 省略对照](cache_review/signature_results/README_zh.md)。同一份上一季答卷及新季度输入仅删除标记，上游实际也只有该字段不同；删除组跨季度仍命中 86.34%、84.59%，保留组为 85.31%、86.88%。两条路径反转先后顺序，但共享历史的后发组仍可能受预热影响，因此不将小幅比例差解释为优劣。该标记不是本轮缓存命中的必要条件。总用量 255,405 token，所有结果单独保存，没有恢复正式实验或修改其独立作答协议。

再按用户要求完成 [12 次固定“收到”对照](cache_review/acknowledgment_results/README_zh.md)：两组均保留 model 角色、均无 thoughtSignature，仅中间消息文字不同。“收到”组跨季度缓存读取为 83.79%、80.95%，原始答卷组为 83.33%、80.53%；第一条“收到”先发也命中。实际两组对话步骤均为 1。共 263,631 token，所有结果独立保存，未修改正式独立作答协议或恢复收卷；这只验证缓存行为，未评估治理质量影响。

随后按用户要求执行 [Claude / Antigravity 新布局小测](cache_review/layout_results/README_zh.md)。Antigravity 的 8 次完成，两条路径首次新季度缓存读取为 88.95%、84.39%，按输入加权 86.76%；实际上游旧的 64 条稳定消息完整保留，没有真实旧答卷或 thoughtSignature，当前公开数据完整还原。Claude 首个请求正文与两处 5 分钟缓存标记核对正确，但上游返回 429，没有用量或答卷，按预先规则停止、不重试，跨季度缓存仍未测得。共 9 次尝试、8 次成功，成功用量 187,840 token；失败请求用量未知。全部结果独立保存，正式协议、客户端和暂停状态不变。

随后复查 [Claude 的具体 429 与账户用量](cache_review/layout_claude_recovery_results/README_zh.md)：新请求仍返回 `rate_limit_error`，未提供具体原因或 Retry-After；账户 5 小时使用 0%、每周显示 59%（精确 58.2%），已显示周期额度并未耗尽。新独立补测批次首个请求失败后停止，剩余 7 次未发送。新增 1 次失败推理尝试及 2 次只读用量查询，暂无缓存读数；旧结果、正式实验与暂停状态均不变。

进一步按用户要求完成 [原 Claude CLI 最小请求对照](cache_review/claude_cli_minimal_results/README_zh.md)：不经过新适配器，仍用 claude-sonnet-5-5 / medium，约 1.67 秒成功返回 OK，总用量 620 token。这证明原 CLI 通路当前可用；因题面和发送时间也改变，不能单独归因适配器。结果独立保存，未补跑完整缓存实验或恢复治理收卷。

随后按用户要求完成 [原 CLI 与新适配器的相同最小题面对照](cache_review/claude_same_prompt_results/README_zh.md)：同一 system/user、型号、medium，适配器仍 429，随后原 CLI 成功返回 OK，支持将排查重点放在新增适配路径整体；完整请求的附加说明和字段仍有差异，未定位唯一原因。共 2 次 CLI 调用、1 次成功，已知成功用量 622 token，失败用量未知。全部独立保存，未恢复缓存大批次或治理实验。

按用户明确要求，后续 Codex、Antigravity、Claude 均使用已有 CLIProxyAPI，新增 [统一原生代理客户端与路由](CLI_PROXY_zh.md)，旧冻结客户端不动。Claude 代理最初因过期登录返回本地 503；确认与有效 CLI 登录同账户、同组织后备份并同步，完成 [8 次代理跨季度缓存小测](cache_review/layout_claude_proxy_resumed_results/README_zh.md)。两条路径首次跨季度读取均约 97.33%，上游分块、两处 5 分钟标记、公开数据和用量均复核通过，成功总用量 188,490 token。另对 Codex 原型号做一次最小代理检查，返回 model_not_found，尚未换型号。全部结果独立保存，不计治理成绩，正式实验继续暂停。

按用户要求继续 [只读检查 Codex 目录与路由](cache_review/codex_catalog_diagnosis/README_zh.md)，不更换 gpt-6.3-astra。确认当前代理带 -local-model，使用缺少该型号的 8.1.17 内置目录；项目当前通用目录及 Codex 客户端目录已包含它，代理所在主机读取均为 HTTP 200。原错误在代理内部产生、上游请求为零。已另存具体目录更新片段，未修改运行配置、未重启、未推理；正式实验仍暂停。

随后按用户要求验证 [GPT 原型号代理入口](cache_review/codex_route_verified/README_zh.md)。检查时远程目录配置已存在，代理已列出 gpt-6.3-astra；一次最小请求返回同型号、OK 和 completed，共 26 token。本次未修改代理配置或重启，未更换型号；预跑全部文件和冻结代码指纹一致，正式实验继续暂停。

## 什么情况下停止修、进入正式实验

最新 [GPT 固定 key 跨季度小测](cache_review/codex_fixed_key_quarters_results/README_zh.md)已完成 8 次请求：两条路径新季度首次读取分别为 95.80%、95.38%，输入加权 95.60%；上游正文 key、Session-Id 和返回 key 保持一致。型号及其他原参数不变，共 134,573 token。仅独立缓存诊断，未运行经济模拟、未恢复预跑或正式实验；以下记录为此前批次。

最新经用户授权的 [GPT 固定 key 两次完整题面请求](cache_review/codex_fixed_key_results/README_zh.md)已经完成：只增加固定 prompt_cache_key，保持 gpt-6.3-astra 和其他参数不变，第二次原样重复读取 16,409 / 16,594（98.89%）；上游 key、Session-Id 和响应 key 均一致。共 33,863 token，没有测试跨季度或恢复任何治理收卷。下述只读诊断和未执行方案状态为此前历史记录。

后续 [GPT 缓存只读排查](cache_review/codex_cache_route_diagnosis/README_zh.md)确认：8 次请求同一凭据且重复正文一致，但上游请求没有固定缓存 key 或会话头，8 次响应返回 8 个不同 key。已保存只加固定 prompt_cache_key 的两请求对照方案，尚未执行；本轮新增模型用量为零，正式实验和预跑继续暂停。

最新独立检查为 [GPT 完整题面的跨季度缓存小测](cache_review/layout_codex_proxy_results/README_zh.md)：保持 gpt-6.3-astra，8 次请求全部成功、实际传输核验通过；两条路径的新季度首次请求和全部原样重复请求，缓存读取均为零。总用量 134,474 token。全部结果单独保存，无经济模拟或治理计分，原预跑文件与暂停标记未变，正式实验仍暂停。

四类事件、新进入者、40 季经济规则、英文题面和现有评分固定。工资与所有权是主要比较，需求作为探索性比较；不再为通过开发诊断而改题。只修实现错误、未来信息泄漏和评分错误。模型给出无效法律、下台或得到低分，均保留为实验结果。

三家各完成两条开发路径，原始请求和答卷可保存、异常中断可恢复、保存的答卷能逐季复算出相同记录和分数，即满足预跑的工程条件。两条路径不是能力结论，也不用于选择最有利的模型配置。正式收卷前另存正式版本、模型、种子和参照法律，不把开发结果混入正式结果。

## 当前预跑

| 模型接口 | 请求型号 | 推理强度 | 开发路径 | 每条路径最多决策次数 |
|---|---|---|---|---:|
| Codex 文本接口 | gpt-6.3-astra | medium | 6550100、6550101 | 40 |
| Claude 命令行 | sonnet；每次记录实际返回标识 | medium | 6550100、6550101 | 40 |
| CLIProxyAPI，本机 8794 端口 | gemini-3-flash | medium | 6550100、6550101 | 40 |

每季为新会话，提供同一份英文规则、初始公开条件和已经发生的公开历史。模型不能调用工具或运行试验。三家分别在独立进程中执行；同一经济模拟不跨线程重放。Gemini 响应最多 4096 个输出 token；另外两家的命令行输出上限由服务控制，不能声称三家计算预算相同。

Claude 与 GPT 使用本机已有登录。Gemini 使用用户指定的 CLIProxyAPI；代理模型列表已确认包含请求型号。代理的标识和计费元数据不等于底层模型版本或真实账单保证。所有答卷保持原文，不自动去掉 Markdown、不修 JSON、不重试失败政策。

## 保存、恢复与复算

```bash
python3.12 -B -m governor_events_v2.experiment freeze
python3.12 -u -B -m governor_events_v2.experiment collect --model gpt
python3.12 -u -B -m governor_events_v2.experiment collect --model claude
CLIPROXYAPI_CONFIG=/path/to/local/proxy-config.yaml \
  python3.12 -u -B -m governor_events_v2.experiment collect --model gemini
python3.12 -B -m governor_events_v2.experiment verify
```

也可通过 `CLIPROXYAPI_KEY` 传入本机代理凭据。配置文件解析使用系统 Python 的 PyYAML，模拟使用 Python 3.12。密钥不进入请求记录、锁文件或日志。

每条路径逐季写 `request.json`、`answer.json` 和尝试状态；完整任期写 `result.json` 和 `verification.json`。重新运行会先复用已保存答卷，严格检查题面一致。已有请求却没有答卷时停止；检查异常原因后才可用 `--retry-pending` 重发，并保留原失败记录。完整结果通过保存的最终答卷重新执行模拟，比较全部调用、逐季记录和最终分数，完全一致才记为复算通过。

GPT 首次启动在发送题目之前发现全局 `AGENTS.md` 自动加载，被原客户端拒绝。接入改为独立 Codex 配置目录，只沿用已有登录；随后确认指令来源为空。修改仅影响客户端隔离，未改变题面、经济或计分。原锁文件另存为 `lock.before_codex_isolation.json`，当前锁文件记录这次修订；失败尝试保留，不算模型答卷。

测试覆盖：中断恢复不重抽已保存答卷、题面篡改检测、无效首答原样保留、额外答卷检测、实际型号变化检测、工具活动拒绝，以及不保存内部推理。与英文题面测试合计 15 项通过。

## 结果解释

`FEASIBLE` 表示模拟没有出现不可行季度，`INVALID` 表示首答无法执行；两者均可以是已完成的模型试验。失去执政资格后，现行法接管直到第 40 季，后续福利仍记入分数。传输错误属于未完成请求，不能算作政策失败。

主要结果报相对现行法的折现效用增益，以及换算后的持续消费增幅；另报下台、无效首答和被驳回修法次数。正式参照使用收卷前写定的通用法律，不采用分母可能不为正的“保住可得增益比例”作模型总分。
