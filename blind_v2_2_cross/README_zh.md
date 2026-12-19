# c3 · 六模型同题扩展

[研究报告](REPORT_zh.md)　[逐题对照页](cases.html)　[原协议](../blind_v2_2/PLAN_zh.md)　[追加登记](EXTENSION_zh.md)　[数据字典](../blind_v2_2/README_zh.md)

### 离线核验

原目录和原 96 份答卷不做修改。完整离线包展开后，在包含 env_v2_2、blind_v2_2 和 blind_v2_2_cross 的目录运行。环境为 CPython 3.12.16、macOS arm64，原环境回归试验另需 NumPy 2.3.5。以下操作不启用推理服务器。前四条只读核验，第五条在临时目录重建所有分数，最后三条只更新扩展目录的辅助表和网页。

```sh
python -B -m blind_v2_2.trial check
python -B -m blind_v2_2_cross.collect check
python -B -m unittest blind_v2_2.test_trial
python -B -m unittest blind_v2_2_cross.test_cross
python -B -m blind_v2_2_cross.score verify
python -B -m blind_v2_2_cross.diagnose
python -B -m blind_v2_2_cross.supplement
python -B -m blind_v2_2_cross.cases
```

原环境全量检验为 `python -B -m unittest discover -s env_v2_2/tests` 和 `python -B -m env_v2_2.experiment verify`。压缩包聚合原封存包的展开内容和本次扩展文件，未嵌套另一份压缩包，未包含权重和推理程序。原版文档的旧包打包命令不属于扩展复核。外层校验在 zip 所在目录执行 `shasum -a 256 -c c3-six-models.zip.sha256`。

### 请求与封存

[原请求](../blind_v2_2/prompts.json) 的 system 和 user 文本逐字复用。原请求的散列在原记录及新增记录的 prompt 字段。request 另含型号、reasoning_effort 与非流式传输参数。原四模型继续采用原模型预算、标签和应答。新增推理调用 medium，原生聊天模板，不做结构化约束解码，不附推理文本。上下文容量为每槽 12,288，默认采样，不固定随机种子，不另设最大输出 token。实际生成不保证可逐字再现，复核对象为封存的首份回答。

使用以下公开工件。原始目录中没有权重，下载到仓库外临时目录。下载时按固定版本取文件，分别改本地文件名为 Qwen.gguf 和 Gemma.gguf。

* [Qwen3.5-4B-Q4_K_M.gguf](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/blob/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf)
* [gemma-4-E4B-it-Q4_K_M.gguf](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/blob/bfc15c382204943c3a8fff0c750b94ae2364d7a3/gemma-4-E4B-it-Q4_K_M.gguf)
* [llama.cpp b13435](https://github.com/ggml-org/llama.cpp/releases/tag/b13435) 的 macOS arm64 归档和内部 llama-server。引擎、权重和请求摘要见 [锁文件](lock.json)，运行参数、耗时和用量见 [首份答卷](calls/)。

最初的 [预检清单](lock_precheck.json) 在请求发出之前因 Python 元组与 JSON 数组的类型比较误报而停下。统一按规范化 JSON 比较后，在首个正式请求前重新封存，只改变 registry.py 的文件摘要。两版其余字段相同。追加登记与原四模型盲测日期相同，属于见过原结果后的扩展，无第三方时间戳。

采集入口为 [collect.py](collect.py)。首次按 lock、collect Qwen、collect Gemma、seal 顺序执行，collect 还需指定临时权重目录。两模型依次启动并释放，每款先用不含试题的 OK 请求连通性检查。只监听 127.0.0.1。按摘要排序 [匿名说明](notes.json)，参照 [同一手册](../blind_v2_2/CODING_zh.md) 标注后写入 [标签](labels.json)，再执行 score build。已封存目录禁止补答、重抽、重新执行 build。标签反映可见说明，不是思想过程或榜单输入。无法辨认的说明留空。

### 数据与口径

* [score.py](score.py) 仅在进程内临时向原 run、analyze 传入六个参榜名，退出时恢复。其他依赖、评分器和公式沿用原版。核对原 1,680 条路径及摘要、每题每权重原分、原四模型两两差和对照表。原始输出包括 [榜单](results/board.json)、[逐题法条和停止季度](results/policies.csv)、[反馈](results/feedback.csv)、[水平](results/levels.csv)、[差值](results/contrasts.csv)、[汇总](results/summary.csv)、[全部路径摘要](results/paths.jsonl.gz)、[主账](results/ledger.jsonl.gz) 和 [清单](results/manifest.json)。
* [diagnose.py](diagnose.py) 另行重算全体及低收入组福利、三个权重的名次、净产出和公共返还。主账每行一个案例 / 角色 / 路径，原始金额为美分。汇总均为美元。both 为慢快各半。连续量只在相应可比题计算。CEV 先按题平均效用差再按题等权，最后用 100 × expm1 换算。c3 低收入组固定为初始八位未就业者和一位最低参考工资在岗者。时产剔除家庭生产，分母为全部付薪工时，因无人生产出也在分子，不能单独识别技术效率。
* [判定表](evidence/diagnostics.csv) 里 legal 为 compiled 仅指通过语法和权限检查。field 等错误只标出首个诊断。若仅看无效答卷的收入主张，请回到原文，不以口头说明代替付款。[财政表](evidence/fiscal.csv) 保存首季和失败季。债务包括应付额。grants 为正个人支付，payroll 为负个人支付绝对值，企业净补助含课程。股息税含基本税及额外税，若为负表示净补助。
* [固定交易](evidence/probes.csv) 采用首轮完全相同的测试合同，含可编译但最终失败的法律。tax 后第一位表示软件，第二位表示配人，数值为费率百分数。其余量是周美元。招聘与留任周薪 1,100，机器协同工具租金 200，培训学费 200。jobless 无薪，back 复工 800，stay 在岗 1,100，small 与 large 为股息 100 与 2,000 的额外股息税。租金指数分别为 1.30 和 0.76，其他统计取默认值。
* [判读统计](evidence/study.json) 的 E/J/D/T 等数组依次为出现数及其中实测四项改善数。[交互差](evidence/interactions.csv) 中 off 是本法的技术开关差减现行的开关差，fast-slow 是快路径政策差减慢路径政策差。四个渠道分别恢复现行有交互效应，不能相加。

* [补充诊断](supplement.py) 仅读取已生成的轨迹，不重新设计法律。[债限表](evidence/stops.csv) 记录原案超债限后，逐项恢复现行的停止季度。[共同可行表](evidence/common.csv) 对列出的每组模型仅取同一批共同可行题，分别给出相对现行的差。[首季表](evidence/initial.csv) 限于 Gemma 可编译的 8 题，每题只取一次共同的首季。Luna 仅 2 题有记录，Qwen 没有，不能并入 8 题平均。以上均为事后解释，不改变预登记结果。
