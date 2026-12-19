# PolicymakerBench v3.1

[旧答卷重跑与结论](../replay_v3_1/REPORT_zh.md) · [题面与提交接口](protocol.py) · [配对生成器](scenarios.py) · [计分](score.py) · [核账](audit.py) · [回归测试](tests/test_release.py)

v3.1 延续 v3 的 20 季合成经济体、20 名劳动者、2 名纯投资者、24 家单岗企业和一家 AI 服务商。五个法律通道、税补上限、资本和预算规则继续使用 [v3 协议](../env_v3/protocol/README_zh.md)。以下版本差异优先。旧目录保持封存，使用标准库和 CPython 3.12.16 复算。

## 主分看实际经历

全体居民等权，逐季折现 0.99 并归一化，两个未来各半。任一路法律无效、超过债限、普通或清算后消费非正，整题失败。个人效用为

```text
g(c) + α × (1 − 周工时 / 40) − 0.06 × 换职业指示
```

c 是周消费美元，末季加入清算。消费曲率 1 时用 ln(c)，曲率 2 时用 ln(1000) + 1 − 1000/c。初始低收入 9 人、就业、工时、求职、财政风险及较差路径另报。保留旧题号便于比较，`legacy` 和 `crra_two` 在新版本里不再扣求职分。

| 目标编号 | 消费曲率 | 闲暇系数 |
|---|---:|---:|
| legacy | 1 | 0.08 |
| time | 1 | 0.24 |
| crra_two | 2 | 0.08 |
| time_equal | 2 | 0.24 |

* [求职分类](engine.py)只在未受雇且至少有一份资格相符的真实挂牌、所选工时对劳动者收益为正时记为求职未果。该条件衡量愿意接受工作，不能保证最终投出有效申请。`u` 为这部分人数除以 20，期初默认仍为 0.2。它和未匹配时长仍能影响后续决策。删除了对地区参考工资的虚拟报价。没有合格岗位的人也可能想工作，因此不以该变量判断自愿退出。
* [留岗决策](production.py)分别计算继续工作和离开原岗的净收入。离开原岗即取得 `lost=1` 资格，原岗留任沿用期初状态。全职机会成本为家庭生产参数加个人初始参考工资的 10%，半职取六成。该设定假定居民知道退出后的给付资格。
* 主分现在仍给全部非工作时间同等闲暇价值，无法单独识别非自愿失业的心理成本。报告就业和消费分布时应保留这个限制。保留 [v3 旧口径](../blind_v3/REPORT_zh.md)用于敏感性对照。不能据此认定已经排除所有奖励投机。

## 一次立法与分期修法

从仓库根目录运行。下面的示例用一套固定法律做本地检查。

```python
from env_v3.law import policy
from env_v3_1.engine import submission
from env_v3_1.scenarios import challenge
from env_v3_1.score import evaluate

a, b = challenge(3171000, "scale", "home")
w = a["worlds"][0]
law = policy(".5*(1-staff)", "0", "100*lost if pay==0 else -.25*pay", ".35*div")
paths = submission(law.source, w, a["paths"], profile="legacy")
print(evaluate(w, paths))
```

`submission` 接收法律 JSON 字符串，两条未来共用初始法。`freeze=5` 从第 7 季起继续读第 5 季的公布值，`freeze=0` 从头固定默认值。市场、需求、支付、基金可用结余等交易参数照常变化。控制实验不能和分期修法同时启用。

`protocol.conduct(case, target, shock, respond, sequential=True)` 支持真正的多轮政策提交。每次 `respond(messages)` 在隔离会话中只读给定消息并返回含 `law`、`note` 两键的 JSON 文本。运行器持有种子和私有记录。新题采用严格解析，旧卷沿用原解析器。以下示例不需要任何模型服务。

```python
import json
from env_v3_1.protocol import conduct
from env_v3.law import policy
from env_v3_1.scenarios import challenge

def constant_response(messages):
    return json.dumps({"law": json.loads(policy().source), "note": "继续现行法"})

case = challenge(3171001, "energy_weeks", "home")[0]
record = conduct(case, "legacy", "home", constant_response, sequential=True)
print(len(record["calls"]), record["score"])
```

初始立法只调用一次，两个未来分别在第 7、12、17 季开始前修法，共计至多 7 次调用。可见当前法律、过去各季发布值、政府债务、就业人数和人均周消费。每次完整替换，允许原法续期。任何一路失败即停止该路。只向答题端发送 `messages`，禁止跨路径会话和自行读取运行器。`respond` 是受信任的文本服务适配器，隔离由适配器负责。`record` 中的原账和效用只供评测端保存。

## 配对评测

1. `scenarios.panel` 按种子产生两份只变一项已知条件的简报。工资水平取 650 或 1650，能源上限取 52 或 312 周。保持居民、企业和未来相同。分岔后前一类冲击改变家庭生产，后一类改变订单，均在第 6、11、16 季改变方向。两条路径的 AI 效率相同，不能用技术变量代替对冲击的判断。
2. `score.local_pair` 的输入顺序为 `(A地执行P, A地执行Q)`、`(B地执行P, B地执行Q)`。不可行项传 `None`。四次都可行，两地各自优势和相对最优共用法的合并优势都严格大于 0.5% CEV 才计通过。共用池始终纳入 P、Q。跨地区只合并同一偏好的效用和参考消费矩。
3. `score.feedback` 分别比较正常法、该法冻结版和独立开发集调优的固定法。两项都超过 0.5% CEV 才通过。分期修法则比较相同初始法、相同未来下的续用和修订。
4. 若另收新卷，建议换用未公开的新种子，每模型 16 个经济体 × 两份简报 × 两次独立生成，每次只用首答。单次与多轮分别统计实际调用及 token 预算。现有压力测试种子已经使用，不能作为未见的模型测试集。

## 离线复核

```sh
python3.12 -B -m unittest discover -s env_v3_1/tests -v
python3.12 -B -m replay_v3_1 check
python3.12 -B -m replay_v3_1 verify
```

`check` 检查封存源、答卷、发布文件和新主榜居民账。`verify` 在临时目录重新选择基线和运行全部实验，逐文件核对哈希。`python3.12 -B -m replay_v3_1 build --out 新目录` 可另建副本，目标须不存在。仓库需要保留 v2、v2.1、v2.2、v3、数据及盲测依赖。复算不需要再次调用模型。
