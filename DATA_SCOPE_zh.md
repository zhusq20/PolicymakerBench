# 仓库保留哪些实验文件

2026-12-20 的更新采用精简提交。新实验的完整本机文件约 1.8 GiB，主要体积来自每次请求重复携带的历史输入。GitHub 保留代码、文档、测试、实验设计、结果汇总和必要的测试样例。未上传的文件仍保存在原本机目录，未被删除；已有 Git 历史也未改写。

| 文件用途 | GitHub 保留内容 | 仅本机保留内容 |
|---|---|---|
| 评测代码与论文草稿 | 新环境、模型接口、实验执行和分析脚本、测试、说明与论文草稿 | 未采用的 `*.pending.txt` 草稿 |
| 正式实验与历史回答实验 | 固定题目与配置、参照轨迹、汇总、核验记录、分析表 | 各模型逐题请求和答卷、恢复备份、压缩源码副本 |
| 接口与缓存小测 | 方法、汇总、核验记录及离线测试所需的部分输入 | 批量调用记录和大部分重复请求正文 |
| 早期预跑 `pilot_results/` | 用于离线测试的既有请求、答卷与结果 | 运行日志、锁文件与未完成的临时写入 |
| 美国资料约束的开发版 | 参数来源、事前设计、控制政策逐题结果、汇总与核验 | 无额外裁剪 |
| 审计报告 | 报告、分析代码、汇总、逐题和逐次决策表 | 完整合同明细、供应商明细、大体积原始答卷示例和日志 |

具体范围由根目录 `.gitignore` 固定，防止后续普通 `git add` 再次加入这些大文件。实验中用于固定配置的 `lock.json` 保留；只忽略运行互斥用的 `*.lock` 文件。

## 可以复现到哪一步

从 GitHub 克隆后可以阅读汇总、运行模拟器和以下离线测试。这些测试不会调用付费模型：

```bash
python -B -m unittest discover -s governor_events_v2/tests -v
python -B -m unittest \
  governor_us_v1.test_benchmark \
  governor_events_v2.cache_review.test_cache \
  governor_events_v2.interface_trial.test_trial \
  governor_events_v2.interface_trial.structured_formula.test_trial \
  governor_events_v2.interface_trial.structured_formula.test_history_run \
  governor_events_v2.interface_trial.structured_formula.test_history_formal -v
```

完整正式实验的逐题重放、原始请求核验和部分审计脚本仍需本机原始数据。部分历史报告中的原始答卷链接因此只在原本机目录有效。汇总文件内的文件校验值用于核对已有原始记录，并不表示这些记录都已上传。这里没有提供完整原始数据的下载地址。

运行新的模型实验还需要自行配置模型服务；仓库中的代理路由文件保留原实验本机路径，不能直接视为其他机器可用的服务配置。原有暂停状态和实验冻结文件保持原样，不应在缺少原始数据的新克隆中直接续跑旧批次。
