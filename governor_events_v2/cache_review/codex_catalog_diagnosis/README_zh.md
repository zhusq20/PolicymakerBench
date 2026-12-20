# Codex 型号找不到：代理锁定旧内置目录，远程目录已经有原型号

2026-12-19。**已确认是代理当前使用的模型目录没有更新。** 正在运行的 Codex CLIProxyAPI 8.1.17 带有 `-local-model` 参数，配置中没有显式模型目录来源，因此使用程序内置目录。该目录没有 `gpt-6.3-astra`，项目当前发布的通用目录和 Codex 客户端目录都已经包含它。

本次只读检查，**0 次模型推理调用**，没有替换型号、修改代理配置、重启服务或恢复正式实验。

## 证据

| 检查对象 | 是否包含原型号 gpt-6.3-astra | 实际发现 |
|---|---|---|
| 8793 端口正在运行的代理模型列表 | 否 | 能看到 gpt-6.2-astra 等，但没有原型号 |
| 8.1.17 发布版本的内置通用目录 | 否 | Codex Pro/Plus/Team 分组均未列出原型号 |
| 项目当前发布的通用目录 models.json | 是 | Codex Pro/Plus/Team 分组均列出原型号 |
| 项目当前发布的 Codex 客户端目录 | 是 | 存在 slug 为 gpt-6.3-astra 的条目 |

实际进程为 `/home/siqizhu4/.local/share/cliproxyapi/8.1.17/cli-proxy-api`，读取 `/mnt/disk2_from_server2/siqizhu4/offpolicy-exp/config/codex-cpa.yaml`。进程命令行包含 `-local-model`；2026-12-06 的启动日志也明确记录使用内置目录，除非配置了显式目录来源。

配置中没有 `models` 覆盖项，没有 OAuth 后端模型过滤或别名规则；启用的 Codex 凭据也没有模型前缀、模型白名单或排除项。此前发出的型号确实是 `gpt-6.3-astra`，没有发现拼写或别名改写。

已从代理所在主机直接读取项目公开的两份远程目录，均返回 HTTP 200，且都找到目标型号。这说明当前不是该主机无法下载这些目录；本次运行方式根本没有选择远程更新来源。[主机与运行状态记录](observations.json)、[版本目录对照](version_comparison.json)保留了相关证据。

## 为什么返回 unknown provider

代理会先按目录把模型注册到后端，再根据请求型号选择后端。当前目录缺少原型号，查找后端时得到空结果，因而在本地返回 `model_not_found` / `unknown provider for model gpt-6.3-astra`。

此前失败请求的代理日志中，上游请求次数为 **0**。因此，它不是 OpenAI 上游返回“账户不能使用这个型号”，也不能据此判断账户权限、配额或上游实际可用性。

两份目录各有作用：通用 `models.json` 决定当前 OAuth 后端按订阅类型注册哪些模型；`codex_client_models.json` 提供 Codex 客户端模型信息。仅更新后一份不能替代前一份的后端注册。

## 保持原型号的修复方式

已核对 **8.1.17 对应版本**的源码：显式配置目录来源能够覆盖 `-local-model` 的默认选择。因此可以保留当前程序版本和原型号，在现有配置中合并以下字段：

```yaml
models:
  catalog: "https://raw.githubusercontent.com/router-for-me/models/refs/heads/main/models.json"
  codex-catalog: "https://raw.githubusercontent.com/router-for-me/models/refs/heads/main/codex_client_models.json"
```

可审阅的片段保存为 [proposed_catalog_override.yaml](proposed_catalog_override.yaml)，**尚未应用**，它也不是可直接替换整个配置的完整文件。另一种方式是去掉启动参数 `-local-model`，恢复默认远程目录来源；本次没有更改启动命令。

保持相同 `-local-model` 参数、相同无覆盖配置而仅重启，会继续选旧内置目录。当前版本已有所需目录配置能力，因此无需先改成 `gpt-6.2-astra` 来绕过这个问题。

目录更新后，应先检查代理是否列出原型号，再另做一次同型号的最小请求，确认实际后端接受。**目录存在不等于上游调用已经验证成功。** 本次检查没有执行该推理步骤，也没有把原型号映射成其他模型。

## 来源与隔离

- [8.1.17 内置目录](https://github.com/router-for-me/CLIProxyAPI/blob/v8.1.17/internal/registry/models/models.json)
- [8.1.17 目录来源选择](https://github.com/router-for-me/CLIProxyAPI/blob/v8.1.17/internal/registry/catalog_sources.go)
- [8.1.17 模型注册逻辑](https://github.com/router-for-me/CLIProxyAPI/blob/v8.1.17/sdk/cliproxy/service_models.go)
- [项目当前通用目录](https://github.com/router-for-me/models/blob/main/models.json)
- [项目当前 Codex 客户端目录](https://github.com/router-for-me/models/blob/main/codex_client_models.json)

结果全部保存在本目录，不计入治理实验。运行配置指纹、之前的缓存实验冻结文件、正式客户端和暂停状态核对未变。保留 `gpt-6.3-astra`，不再把“换型号”作为本轮处理方案。
