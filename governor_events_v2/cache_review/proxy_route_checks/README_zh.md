# 原型号的代理路由检查

2026-12-19，用户要求三家均通过 CLIProxyAPI。Claude 和 Antigravity 已有原生入口和成功实验记录；Codex 8793 端口的模型列表未列出原实验的 gpt-6.3-astra。

用一次最小 Responses 请求确认该型号路由，代理返回 HTTP 400、model_not_found、unknown provider for model gpt-6.3-astra。没有生成模型答卷，没有替换型号，也没有直连回退。请求和响应只保存在 [codex](codex/result.json)，不计入正式实验。

用户随后明确要求保持原型号。[目录诊断](../codex_catalog_diagnosis/README_zh.md)已确认是 -local-model 锁定旧内置目录；远程目录已有原型号。只读检查和更新配置建议已另存，尚未修改运行配置或触发新推理。
