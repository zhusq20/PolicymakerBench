# 复现说明

[选型结论](README.md) · [实验与口径](LOCAL_TESTS_zh.md) · [实现建议](ADAPTATION_zh.md)

在项目根目录执行 `cd macro_review`，再运行下列命令。无需模型服务、API 密钥或 GPU。全部测试与原有样题相互独立。

## 离线核对已有数据

使用 Python 3.10.16 标准库即可重算五张表。不要用 `python -O`，脚本会用断言检查输入完整性与原版对照。第一条命令使用 Linux 的 sha256sum。

```bash
sha256sum -c SHA256SUMS
dest="$(mktemp -d)"
python3 summarize.py raw "$dest"
diff -qr results "$dest"
```

[原始路径](raw/)为压缩 CSV。`*_paths` 是四种意大利规格的路径预测，`ar1` 是统计对照的逐起点系数和预测，`*_baseline` 是 40 季度压力测试的留存检查点，`*_matching` 是招聘实验逐季值，`stage` 来自美国仓库原始诊断程序。初值第 0 季没有上一期，诊断里的年化增长为 NaN。脚本只汇总有定义的选定指标。额外的[用工下限表](hiring_floor.csv)由独立 Julia 边界测试产生。

`python3 summarize.py` 使用默认的 `raw` 和 `results`，会重写汇总表。`python3 figures/plot.py` 使用 Matplotlib 3.10.9 和 NumPy 1.23.5 绘出 PNG 与 PDF。[英文图注](figures/italy_unemployment.md)和 [LaTeX](figures/italy_unemployment.tex)配套使用。数字核验不依赖绘图工具。

## 从上游源代码重跑 Julia 实验

使用 Git、Bash、Python 3 及 [Julia 1.10.14 Linux x86-64](https://julialang-s3.julialang.org/bin/linux/x64/1.10/julia-1.10.14-linux-x86_64.tar.gz)。本次使用的 Julia 压缩包 SHA-256 为 `6fd79bad660a4e34205da931bdd3afc6d86613a8189b76acecb26e6f06a67386`。可以设置 `JULIA` 为可执行文件的绝对路径。脚本默认使用 PATH 中的 julia。首次下载仓库与 Julia 包需要网络。

```bash
export JULIA_DEPOT_PATH="$(mktemp -d)"
bash reproduce.sh
```

[reproduce.sh](reproduce.sh) 会新建并打印临时目录，完成后保留日志、源码和新结果，逐表与留存版对比。默认串行，资源充裕可运行 `PARALLEL=1 bash reproduce.sh`。并行版同时启动多个独立进程，各自单线程且关闭模型内部并行。Julia 包缓存可以重复使用。原项目目录不会被改写。

| 实验 | 固定代码 | 运行环境 |
|---|---|---|
| release、elementwise | [bancaditalia/BeforeIT.jl f1fea1d](https://github.com/bancaditalia/BeforeIT.jl/tree/f1fea1d4e6ab02f9240074895557207392f2a470) | [env/bench](env/bench/) |
| main、large、AR(1)、意大利招聘 | [bancaditalia/BeforeIT.jl a031602](https://github.com/bancaditalia/BeforeIT.jl/tree/a03160252203488d70661284b9a50403454c92dd) | [env/latestenv](env/latestenv/) |
| 美国快速启动与招聘 | [MarketsReplica/US_BeforeIT.jl 6e2b99d](https://github.com/MarketsReplica/US_BeforeIT.jl/tree/6e2b99df761ae35f5562aa7c9749bbe05c22aa95) | 从 bench 复制，将相对路径改指美国仓库 |
| 美国长期诊断 | 同上 | [美国项目独立锁文件](https://github.com/MarketsReplica/US_BeforeIT.jl/blob/6e2b99df761ae35f5562aa7c9749bbe05c22aa95/scripts/us/Manifest.toml) |

三个仓库快照的 Julia 包名相同，单独看包版本号无法识别代码。脚本逐个检出完整提交，分开加载。[probe.jl](probe.jl) 的历史预测种子为 271828 加起点年份乘 1,000 再加 1 至 64，压力测试和[招聘实验](matching.jl)为 271829 至 271836，招聘另有独立随机数流。美国长期诊断采用上游原有种子。[hiring_floor.jl](hiring_floor.jl) 只调用企业计划函数。所有源码替换仅发生在对应 Julia 进程内。

在本服务器独立检出后，逐个比较了 11 份解压后的 CSV、5 张汇总表和 1 张用工下限表，结果一致。跨 CPU、Julia 或数学库版本不保证逐字节一致。遇到差异应先检查目标版本、线程和第一处产生差异的起点。

## 牛津项目的独立检查

另用 Python 3.10.16 运行上游指定测试。已有合适的 Python 环境时可直接运行下列命令。新环境可参考[仓库安装说明](https://github.com/INET-Complexity/macro-main/blob/bd53010c6ec473626d0371615a1970161e077bae/README.md)和其 uv.lock 安装测试依赖。

```bash
checkout="$(mktemp -d)"
git init -q "$checkout"
git -C "$checkout" fetch --depth=1 https://github.com/INET-Complexity/macro-main.git bd53010c6ec473626d0371615a1970161e077bae
git -C "$checkout" checkout -q --detach FETCH_HEAD
bash oxford_smoke.sh "$checkout"
```

本机单独建立了可读取系统包的虚拟环境。主要版本为 NumPy 1.26.4、Numba 0.61.2、pandas 2.2.3、SciPy 1.15.2、h5py 3.11.0、PyTables 3.10.1、pydantic 2.10.3、pytest 8.3.5。只验证了 [oxford_smoke.sh](oxford_smoke.sh) 选出的 8 个测试。没有重新训练论文的估计器。

## 现实参照序列

美国季度参照取 [UNRATE 下载表](https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE) 的 2018 年 10–12 月 3.8、3.8、3.9 和 2022 年 10–12 月 3.6、3.6、3.5 的简单平均。2024 年 12 月另取 UNRATE 与 [JTSJOR 下载表](https://fred.stlouisfed.org/graph/fredgraph.csv?id=JTSJOR) 的同月数。使用本次调研时的季调版本，未来可能修订。本次下载的 [UNRATE](../data/raw/fred/UNRATE.csv) 与 [JTSJOR](../data/raw/fred/JTSJOR.csv) 已保存在项目内。两份外部数据只用于解释现实量级，不进入上述 Julia 或 Python 汇总流程。
