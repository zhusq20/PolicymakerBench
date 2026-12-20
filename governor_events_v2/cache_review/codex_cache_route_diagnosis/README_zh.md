# GPT 缓存未命中的只读排查：原样重复也返回不同缓存标识

2026-12-19。检查此前 8 次完整题面请求、运行配置及与日志版本对应的 CLIProxyAPI **v8.1.17** 源码。**本轮新增模型调用为 0**，保持 `gpt-6.3-astra`，未改代理配置、未重启、未恢复预跑或正式实验。

**目前最直接的线索是：客户端虽然固定了代理会话，但上游返回的缓存标识每次不同。** 8 次响应中的 `prompt_cache_key` 有 8 个不同值，4 组原样重复也不例外。固定上游缓存标识是下一步最小验证项；尚未做对照，不能宣称唯一根因已经证实。

## 8 次实际请求的证据

| 检查对象 | 8 次请求的实际结果 | 能说明什么 |
|---|---|---|
| 请求和返回型号 | 全部为 gpt-6.3-astra | 未切换型号 |
| 代理选择的凭据、上游账号 | 各只有 1 个不同指纹 | 未发生账号轮换 |
| 上游地址 | 全部为 chatgpt.com/backend-api/codex/responses | 使用 Codex 订阅后端 |
| 模型路由提示 | 全部为 model=gpt-6.3-astra | 未发现模型路由提示变化 |
| 发给代理的 X-Session-Id | 每条路径内固定 | 客户端会话标识没有变化 |
| 发给上游的 Session-Id / session_id / X-Session-Id | 全部缺失 | 代理会话未作为这些上游头传递 |
| 发给上游的 prompt_cache_key | 全部缺失 | 客户端没有明确固定上游缓存标识 |
| 上游响应的 prompt_cache_key | **8 个不同值** | 原样重复也返回新的缓存标识 |
| 上游响应的 prompt_cache_retention | 全部为 24h | 未见返回的保留期限变化；不能据此认定已经写缓存 |
| 4 组原样重复的实际正文 | 每组完全相同 | 不是正文被改写造成的重复失败 |
| 缓存读取 / 缓存写入 token | 全部为 0 / 0 | 上游本身即报告零，非本地漏计 |

实际请求的非敏感头也完全相同。认证信息不复制入报告；缓存标识和账号只保存比较所需的指纹。字段级记录与原日志指纹见 [observations.json](observations.json)。

## 为什么固定代理会话仍可能不够

配置中的 `routing.session-affinity: true` 是让相关请求沿用同一凭据的规则。v8.1.17 的 Responses 分支读取正文中的 `prompt_cache_key`，有值时将它同时写入上游正文和 `Session-Id`；没有时尝试内部执行会话或派生会话信息。它不会直接把这里的 `X-Session-Id` 当作缓存 key。实际日志确认本批最终没有生成这些字段。对应 [请求构造源码](https://github.com/router-for-me/CLIProxyAPI/blob/v8.1.17/internal/runtime/executor/codex_executor_request.go#L153)、[内部会话取值](https://github.com/router-for-me/CLIProxyAPI/blob/v8.1.17/internal/runtime/executor/helps/derived_session.go#L28)。

因此，本批“同一代理会话、同一账号”不等于“同一上游缓存标识”。响应中的 8 个不同 key 是当前最强的排查线索。OpenAI API 文档说明 key 可隔离缓存分组，也明确它不是该代模型优化路由的必需参数；不能简单声称“不传 key 必然不命中”。本批走的是 Codex 订阅后端，其缺省行为仍需实际对照验证。[官方缓存说明](https://developers.openai.com/api/docs/guides/prompt-caching#cache-routing)

## 不宜同时乱改的参数

- **缓存模式、保留期限与断点。** v8.1.17 的 Responses→Codex 转换会删除 `prompt_cache_options`、`prompt_cache_retention` 及嵌套的 `prompt_cache_breakpoint`。因此只在客户端增加这些字段，不能假定上游收到了它们。[对应转换代码](https://github.com/router-for-me/CLIProxyAPI/blob/v8.1.17/internal/translator/codex/openai/responses/codex_openai-responses_request.go#L55)。这也不是本批被删字段导致失败的证据：本批原请求就没有设置它们。
- **把 instructions 移入 developer 消息。** 官方公共 API 对 GPT-6.2 以后的模型将顶层 instructions 置于输入后方，不计入可复用前缀；这一调整可能帮助缓存这部分文字，但不足以解释其余约 1.6 万输入 token 也全部未命中。它还会改变布局，下一轮不与 key 改动混在一起。[官方说明](https://developers.openai.com/api/docs/guides/prompt-caching#how-prefix-matching-works)

本地配置没有额外 payload 改写规则或模型别名。源码按 v8.1.17 标签检查，提交为 `b2e9927fc1f8be7e4c801f1bec58a8fe6c2a3f00`，不是工作区另一份 v8.0.77 源码。证据文件记录了所读源码路径、版本和文件指纹。

## 下一步的最小验证，尚未执行

保持型号、medium、完整题面、消息布局、间隔和 X-Session-Id 不变，只为两次相同请求加入同一个新 `prompt_cache_key`。先核对上游正文、Session-Id 和两次响应的 key 是否一致，再看第二次的缓存读取。任一调用失败或字段被意外改写即停止，不重试，不启动治理流程。

这最多是 **2 次请求**，不同时改保留期限、断点、instructions 位置或运行配置。若重复请求仍不命中，再另立检查；若命中，再测试跨季度。可审阅方案见 [proposed_probe.json](proposed_probe.json)，当前状态为 **not_executed**。

本轮运行 [只读审计脚本](../codex_cache_route_audit.py)，确认此前缓存小测全部结果文件及预跑冻结文件、暂停标记均未变化。仅新增本诊断目录及说明，不新增模型用量。
