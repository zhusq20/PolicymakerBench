# 原生公式方案：保留模型每季实际回复

按本次要求，后续连续季度使用 [history_run.py](history_run.py)：模型自己写公式，通过原生 `submit_policy(law,note)` 调用交卷；下一季看到自己前一季的实际公开回复，早先各季回复也继续保留。`law` 是政策公式，`note` 是公开说明。

例如，第 3 季的消息顺序是：

1. 系统说明、经济规则、字段表、开局资料和第 1 季当前状态。
2. 模型第 1 季实际回复。
3. 第 1 季公开结果和第 2 季当前状态。
4. 模型第 2 季实际回复。
5. 第 2 季公开结果和第 3 季当前状态。

历史 assistant（Gemini 对应 model）消息不再写成“收到”。每条记录包含实际公开文字 `output` 和工具调用 `calls`；工具调用保留名称及原始参数，包括公式和公开说明。历史调用按文本记录发送，避免把以前的提交再执行一次，也不伪造工具执行反馈。当季仍必须通过原生工具调用交卷。

不回传供应商的 reasoning、thinking、thought 内容、签名或其他响应元数据；普通回复文字中的 `<think>…</think>`、`<thinking>…</thinking>` 整段也会去掉。公式参数保持原样，不清理或修补答卷。无效提交同样保留在历史里，是否采纳以随后公开的当前法律为准。

每条经济路径和每个模型各有独立记录与会话标识。重新启动时从磁盘恢复同一路径自己的答案，再构造后续消息；不会混入其他模型、地区、未来季度或评分。每次发送完整对话，不依赖服务端记忆。代码校验保存的题面和答卷重放结果，已有答案不会重新采样；已记请求但缺答案时停止，不自动重试。

## 使用

在仓库根目录运行。`collect` 会开始真实模型调用；默认使用独立的 `history_results/模型/种子/` 目录。

```sh
python3.12 -B -m governor_events_v2.interface_trial.structured_formula.history_run collect --model gpt --seed 6550100
python3.12 -B -m governor_events_v2.interface_trial.structured_formula.history_run verify --model gpt --seed 6550100
```

模型也可以选 `claude` 或 `gemini`；`--output` 可指定新的结果根目录。`verify` 只离线重放已保存答案。每季 `request.json` 保存实际历史消息及原生请求，`answer.json` 保存公开答卷。完成后保存结果及逐季重放一致的验证记录。

## 与已完成测试的关系

旧 `trial.py` 和 `results/` 保持原样：那是随机排序的单季状态对照，没有同一模型连续治理的前序答案。新入口从第 1 季按顺序推进，使用自己实际提交后产生的经济状态；不能把旧测试中的其他模型答卷当作自己的历史，也不能将旧错误率或缓存比例直接解释为新设置的效果。

旧主评测 `study_pipeline` 仍属于此前冻结协议。用户随后要求的新一轮真实实验已完成：三个模型各两条完整 40 季开发路径，共 240 次回答，见 [结果与缓存报告](history_results/README_zh.md)。

离线检查：

```sh
python3.12 -B -m unittest -v governor_events_v2.interface_trial.structured_formula.test_history_run
```

覆盖三家接口的实际回复回传、工具参数保留、thinking 排除、公开观测完整性、旧对话前缀不变、跨路径隔离、中断恢复、无效答案保留，以及完整 40 季结果与原经济引擎一致。
