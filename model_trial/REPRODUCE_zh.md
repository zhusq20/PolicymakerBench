# 复算和采集记录

## 从原答卷离线复算

在 labor_policy_bench/model_trial 目录，Python 3.10.16。评分只需标准库。Excel 可选，用 openpyxl 3.1.5。

```bash
sha256sum -c protocol.sha256
sha256sum -c answers.sha256
python -B analyze.py
python -B supplemental.py
python -B verify.py
sha256sum -c results.sha256
python -B workbook.py
```

[输入摘要](inputs.sha256)由 trial.py 按仓库根目录解析，固定原版模拟器和两份校准文件。人工参照另读 ../policy_trial/policies/ 下 D、T、N。CLI 默认相对全零原制度，本文相对固定附加税 20% 的 D。verify.py 对全部 36 份实际保留政策调用原 CLI，比对原始效用、就业、产出和返还，再用同题 D 的效用重算福利。跨平台浮点末位、CSV 换行和 Excel 元数据可能导致文件摘要不同。原始回复只保存对外答卷、计数和运行元数据。

## 采集

- 预设采用[试测方案](PLAN_zh.md)。工作区 MatrixLLM 接口短文本探测因办公网权限拒绝，未给该接口发送试题。两种 GPT 使用已登录的 Codex CLI 0.177.4 本地 stdio 文本接口，客户端改编自同一工作区的 EngineeringDataFactory/experiments/oneshot/collect.py。每个请求独立临时会话、无工作目录资料、无外部工具和网页搜索，核对型号、medium 设置和单次最终输出。客户端内部默认上下文和输出长度不能与本地模型完全统一。
- 本地 llama-server 1.1.1-dev，commit 0f8f3d7，NVIDIA L20X。两份权重均从 Hugging Face 公开模型仓库获取并校验 SHA-256，服务只监听本机。下载副本为临时文件，未随实验归档。
- [Qwen3.6-35B-A3B-UD-Q4_K_M.gguf](https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF/tree/a483e9e6cbd595906af30beda3187c2663a1118c) 的摘要为 ac0e2c1189e055faa36eff361580e79c5bd6f8e76bffb4ce547f167d53e31a61。
- [gemma-4-26B-A4B-it-UD-Q4_K_M.gguf](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF/tree/c099eb48e663fd284577b04978a94ffccb261841) 的摘要为 f2c28b3dc4776931ac6f879e11f203dec637ea0f14267a86ec8f6165f63f293f。
- 本地别名 Qwen3.6-35B-A3B 和 gemma-4-26B-A4B-it，端口 29381、29382。启动参数如下，两个实例各用一张卡。温度 0.7，输出上限 1024 个 token，即模型一次处理的文字片段，可短至一个数字或一个词的一部分。种子为 20261200 加重复编号的十倍再加轮次。模型运行时未传入原始历史答卷文本，仅第二轮附本题第一轮六项费率和实测反馈。

```bash
llama-server -m "$weights" --host 127.0.0.1 --port "$port" --alias "$model" \
  --no-webui --jinja --reasoning off --no-cache-prompt --cache-ram 0 \
  -ngl 99 -np 6 -c 24576 -b 2048 -ub 512 -fa on -t 4
```

重新采集会使用模型额度。只在新副本的空 answers 目录运行以下两条命令。原始运行两组并行。客户端每次新建会话，不给模型接入模拟器。收集程序对每个名额只发一次请求，答卷缺项不补，已经发出但缺少终稿的请求标为 pending。模型服务的更新、采样和并发可能改变新答卷。

```bash
python -B collect.py 5 Astra Sol
python -B collect.py 10 Gemma Qwen
```

## 读数据

- answers/方法/题目与重复编号/ 下 prompt1、answer1 是第一轮，prompt2、answer2 是第二轮。note 解释该轮第一份方案。自动保留的政策可能是其他候选。A、B、C 对应原版 central、broad_ownership、both_cheap_few_openings。
- [trials.csv](results/trials.csv) 的 slot 0 是免费对照 D，1 至 4 是首轮，5 至 8 是反馈后。vector 顺序为软件费率、机器人费率、工资抵免、协作抵免、未就业补助、降薪补偿。INVALID 包括缺项和非法费率。DEFICIT 无福利值。任何模型候选都不执行程序代码。
- [selected.csv](results/selected.csv) 记录每次保留的政策和两个回合第一份方案的成绩。[summary.csv](results/summary.csv) 按列分别取中位数。first_cev 对数值方法表示首个样点，缺少福利时该列跳过缺失。best8 始终按 D 和全部名额取最高值。Uniform 的 100 个种子从 20261217 到 20261316，各题共用一组坐标。
- [transfer.csv](results/transfer.csv) 的 task 是原题，test 是目标题。first 为未反馈首选，best4、best8 为自动保留结果。[adaptation.csv](results/adaptation.csv) 按同一编号将目标题自拟和借用方案配对，报告两者相对目标题 D 的福利分数之差。within_median_abs_pp 是本题三次得分两两绝对差的中位数。[pools.csv](results/pools.csv) 在目标题对整批原始候选重新取最高值，包含 D。均未将换题结果返给模型。
- [coarse.csv](results/coarse.csv) 和 [targeted_grid.csv](results/targeted_grid.csv) 是事后检查，前者包括免费 D，后者八点中已含 D。预设两种数值方法只使用 [search.py](search.py)。
