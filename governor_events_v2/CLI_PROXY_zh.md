# 后续接入统一通过 CLIProxyAPI

用户指定 Codex、Antigravity 和 Claude 都经 CLIProxyAPI 转发。新的原生 HTTP 客户端为 [cli_proxy_client.py](cli_proxy_client.py)，路由清单为 [cli_proxy_routes.json](cli_proxy_routes.json)。它只向现有本机代理发送请求，不启动额外转发服务，不调用模型 CLI，也不在代理失败时回退到模型服务直连。

| 后端 | 已有代理 | 原生入口 | 原实验型号 |
|---|---|---|---|
| Claude | `127.0.0.1:8792` | `/v1/messages` | `claude-sonnet-5-5` |
| Codex | `127.0.0.1:8793` | `/v1/responses` | `gpt-6.3-astra` |
| Antigravity | `127.0.0.1:8794` | `/v1beta/models/gemini-3-flash:generateContent` | `gemini-3-flash` |

这是三个已有 CLIProxyAPI 实例，每个当前有一个相应类型的启用凭据；并非三个 CLI 直连。密钥从原有私有配置读取，不写入本仓库的路由清单或测试结果。

## 当前状态

- Claude 的已有代理最初因过期凭据刷新失败返回本地 503，未发送到上游。已确认代理与原 CLI 属于同一账户和组织，备份旧凭据后同步有效登录；代理已完成 8 次独立小测，两条路径首次跨季度缓存读取均约 97.33%。测试使用原生 Messages 分块和 `prompt_cache_options.mode=explicit`，实际上游核验两处指定的 5 分钟 `cache_control`，当前状态末段没有缓存标记。
- Antigravity 已有原生入口，之前新布局小测的两条路径首次跨季度缓存读取合计为 86.76%，实际代理传输也已核验。
- Codex 原实验型号 `gpt-6.3-astra` 已通过 [一次最小代理请求](cache_review/codex_route_verified/README_zh.md)，返回型号不变、答复 `OK`、状态 `completed`，服务报告 26 token。此次检查开始时配置已包含两份远程目录来源，模型列表已列出原型号，因此没有再次修改配置或重启。此前的 [旧目录诊断](cache_review/codex_catalog_diagnosis/README_zh.md)和失败响应作为历史证据保留；本次没有验证完整治理题面或跨季度缓存。

Claude 通过现有 CLIProxyAPI 的详细小测见 [独立结果](cache_review/layout_claude_proxy_resumed_results/README_zh.md)。Codex 的最小路由检查见 [响应记录](cache_review/proxy_route_checks/codex/result.json)，未生成治理答卷。

Codex 后续 [完整题面跨季度小测](cache_review/layout_codex_proxy_results/README_zh.md)已完成：8 次请求均成功，保持 gpt-6.3-astra；实际公开输入和跨季度前缀核验通过，但新季度首次及原样重复的缓存读取均为零，总用量 134,474 token。原最小请求失败记录仅作历史证据。新结果未计入治理成绩，正式实验继续暂停。

## 使用与边界

最新 [GPT 固定 key 跨季度检查](cache_review/codex_fixed_key_quarters_results/README_zh.md)已通过：gpt-6.3-astra 经现有 CLIProxyAPI 的 8 次请求，两条路径新季度首次读取为 95.80%、95.38%，输入加权 95.60%；请求 key、上游 Session-Id 和响应 key 均一致。旧季度先重复一次，未测试完整 40 季；原收卷客户端和暂停状态不变。

后续独立的 [GPT 固定 key 重复请求检查](cache_review/codex_fixed_key_results/README_zh.md)已通过：在原完整题面正文只增加 prompt_cache_key，两次上游正文 key、Session-Id 和返回 key 一致，第二次缓存读取为 98.89%。这尚不是固定 key 的跨季度验证，也未修改原收卷客户端或恢复实验。

`request_native(provider, body, session_id=...)` 将调用方提供的原生 JSON 发到对应代理，不把三家强行转换为同一消息格式。`visible_response(provider, response)` 仅选取最终可见答复和原生用量，不保存推理内容。

Claude 分块和缓存标记应保留在原生 `system/messages` 中；Codex 使用 Responses 的 `instructions/input`；Antigravity 使用 `systemInstruction/contents`。固定会话请求头可以保持路由，但不能单独保证缓存命中。代理附加内容及参数变换应以实际日志核验。

暂停的预跑锁、旧 `clients.py` 与评分流程都保持原样，以便复现旧结果。新接入配置用于后续独立检查；旧收卷命令仍代表旧冻结版本，不能当作已迁移的启动方式。Codex 型号路由已通过最小请求；正式恢复前仍需要另存采用新接入的运行版本与配置并完成预跑。此次没有恢复正式实验。
