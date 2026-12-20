# Claude 代理接入失败记录：本地 503，没有上游推理

2026-12-19，首次改用已有 CLIProxyAPI 的 `/v1/messages` 入口，代理返回 `auth_unavailable` / `invalid_grant`。代理保存的 OAuth 登录已经过期，刷新失败；对应请求日志没有 `API REQUEST 1`，因此没有发送上游推理，也没有缓存读数。

已保留 [请求](calls/01/request.json)、[脱敏错误](calls/01/failure.json)与原冻结方案。之后确认有效 CLI 登录与代理是同一账户和组织，备份后同步有效登录，在另一个目录完成 [8 次 Claude 缓存小测](../layout_claude_proxy_resumed_results/README_zh.md)，没有覆盖这里的失败记录。

本次没有恢复正式实验或记为政策失败。
