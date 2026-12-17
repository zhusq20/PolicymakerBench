"""Frozen L01 trial. Scoring and prompting only, no model access."""

from pathlib import Path
import json
import sys
import hashlib
import functools

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import simulator as sim

for line in (HERE / "inputs.sha256").read_text().splitlines():
    digest, name = line.split()
    if hashlib.sha256((HERE.parent / name).read_bytes()).hexdigest() != digest:
        raise RuntimeError(name)
WORLDS = dict(A="central", B="broad_ownership", C="both_cheap_few_openings")
MODELS = {
    "Astra": "gpt-6.3-astra",
    "Sol": "gpt-6.2-sol",
    "Qwen": "Qwen3.6-35B-A3B",
    "Gemma": "gemma-4-26B-A4B-it",
}
KEYS = ("software", "robot", "payroll", "joint", "nonemployment", "wage_loss")
CAP = [sim.MAX_RATE[k] for k in KEYS]
ZERO = [0] * 6
BASE = dict(sim.ZERO, profits=0.2)
REF = {t: sim.simulate(BASE, sim.WORLDS[w]) for t, w in WORLDS.items()}


def policy(x):
    if type(x) is not list or len(x) != 6:
        raise ValueError("length")
    return sim.parse(
        json.dumps(dict(BASE, **dict(zip(KEYS, x))), allow_nan=False).encode()
    )


@functools.lru_cache(None)
def score(t, coords):
    return sim.compare(policy(list(coords)), sim.WORLDS[WORLDS[t]], reference=REF[t])


def evaluate(t, x):
    try:
        policy(x)
    except (ValueError, TypeError, OverflowError):
        return dict(status="INVALID")
    return score(t, tuple(x))


def batch(raw):
    try:
        obj = json.loads(
            raw, object_pairs_hook=sim.unique_keys, parse_constant=lambda _: None
        )
        xs = obj.get("plans")
        if type(xs) is not list:
            raise ValueError()
        return (xs + [None] * 4)[:4]
    except (ValueError, AttributeError):
        return [None] * 4


def feedback(t, raw):
    result = []
    for x in batch(raw):
        y = evaluate(t, x)
        result.append(
            dict(
                plan=x,
                status=y["status"],
                **{
                    k: round(y[k], 5)
                    for k in (
                        "cev_pct",
                        "bottom_cev_pct",
                        "employment_pp",
                        "output_pct",
                        "dividend",
                    )
                    if k in y
                },
            )
        )
    return result


def prompts(t, previous=None):
    w = sim.WORLDS[WORLDS[t]]
    ref = REF[t]
    owner = (
        "税后利润按初始劳动者的股息分布集中分配，初始周薪后40%中约92%没有股息。"
        if w.pooled == 0
        else "税后利润由全部初始劳动者按人头平均分享，每个人的资本收入相同。"
    )
    sysmsg = "你是受托设计政策的参赛者。仅依据提供的信息答题。不要调用工具。严格输出一个JSON对象，不用代码围栏。"
    task = f"""请为这个模拟经济体制定自动化转型政策。只观察转型后的一个时点。每人周消费等于税后工资、税后利润份额、个人补助和公共返还之和。{owner}
政府征收10%工资税，利润税固定为10%基准加20%附加。财政结余在全部初始劳动者中均分，赤字或有人消费非正则方案不合格。只在合格方案中最大化全体平均福利，即平均 ln(消费) 减去 0.15 乘未就业比例。低薪组（初始周薪后40%）福利、就业和产出另报，不设硬约束。评价指标 cev_pct 为相对六项全零政策 D 的全体消费等价增幅百分比，越大越好，bottom_cev_pct 是低薪组对应值，employment_pp 为就业率变化百分点，output_pct 为净产出变化百分比，dividend 是每人每周公共返还美元（负为缺口）。
企业比较利润，自主选择保持原工序、采购技术辅助员工或完全替代。采购中35%形成国内供应商利润，其余为资源消耗。软件、机器人相对成本指数分别为 {w.software_cost}、{w.robot_cost}（1为标准水平）。失岗者在再就业补助相对未就业补助越高时越可能应聘，录用受空缺限制，各职业岗位容量与 0.025 + {w.new_tasks} × 全体初始工人中被替代比例 成正比（常规新增岗位系数0.55）。无后续时期、投资或价格反馈。
D 下每100名初始工人有{ref["displaced"] * 100:.2f}人被替代，其中{ref["rehired"] * 100:.2f}人重新就业，{ref["nonemployed"] * 100:.2f}人未就业。人均每周净产出{ref["net_output"]:.2f}美元，工资{ref["earnings"]:.2f}美元，税前利润{ref["pretax_profits"]:.2f}美元，公共返还{ref["dividend"]:.2f}美元。
每份方案恰好六个小数，依次是
1 软件采购征费率 [0,0.50]，2 机器人采购征费率 [0,0.50]，均含辅助采购。
3 企业在岗工资抵免率 [0,0.15]，含新招，基数上限初始平均周薪。
4 人机协作抵免率 [0,0.80]，以同生产单位工资与采购额较小值为基数。
5 未就业补助率 [0,0.65]，按原周薪，基数上限初始平均周薪。
6 再就业降薪补偿率 [0,0.80]，按周薪损失，基数上限初始平均周薪。
共两轮，每轮提交四套候选，D和共八套中全体福利最高的可行方案自动入选。用小数，例如10%填0.1。只返回一个JSON对象，键 plans 是四行六列纯数字数组，第一行放本轮首选，键 note 用不超过100字中文说明首选的经济依据和可能受损者。"""
    if previous is None:
        task += "\n这是第一轮，随后会给出实测反馈。"
    else:
        task += (
            "\n这是第二轮，也是最后一轮。第一轮记录如下，已测过的方案自动保留。请再提出四套候选。\n"
            + json.dumps(feedback(t, previous), ensure_ascii=False)
        )
    return [dict(role="system", content=sysmsg), dict(role="user", content=task)]
