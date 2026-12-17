"""Construct 18 one-decision briefs. Never ask for a slate of policies."""

from dataclasses import asdict
import json
import random
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "model_trial"))
sys.path.insert(2, str(HERE.parent / "holdout_trial"))
from trial import BASE, MODELS, sim  # noqa: E402,F401
from scenarios import RANGES, build  # noqa: E402

SEED = 2026121702
N = 18


def draw():
    rng = random.Random(SEED)
    rows = [dict(pooled=p) for p in [0.0, 0.5, 1.0] * (N // 3)]
    rng.shuffle(rows)
    for k, (a, b) in RANGES.items():
        vals = [round(a + (b - a) * (i + rng.random()) / N, 7) for i in range(N)]
        rng.shuffle(vals)
        for r, v in zip(rows, vals, strict=True):
            r[k] = v
    worlds = {f"L{i:02d}": sim.World(**r) for i, r in enumerate(rows, 1)}
    previous = [*sim.WORLDS.values(), sim.CONTROL, *build(sim).values()]
    assert len(set(worlds.values())) == N and set(worlds.values()).isdisjoint(previous)
    return worlds


def prompt(w):
    r = sim.simulate(BASE, w)
    ownership = {
        0.0: "全部按原有股权分配。原周薪后40%居民中约92%没有股息",
        0.5: "一半人人平分，另一半按原有股权分配。原周薪后40%居民中约92%没有原有股权",
        1.0: "全部按人头平分，每人得到相同股息",
    }[w.pooled]
    text = f"""你负责这个模拟经济体的劳动与财政政策。只能立法一次，没有试算、反馈、备选或事后调参。请自行设计一套完整制度，写死所有金额、门槛和税率。目标是让全体居民平均 ln(周消费) 减 0.15 倍未就业比例尽可能高。任何人消费非正或政府赤字直接失败。

本地简报
全体居民都是转型前的工人，原平均周薪 C 为1623.25美元。利润{ownership}。现有工资税10%，利润税10%加临时附加20%，税收平分。每100名初始工人中，原岗位被替代{100 * r["displaced"]:.2f}人，其中重新就业{100 * r["rehired"]:.2f}人，仍未就业{100 * r["nonemployed"]:.2f}人。每人每周净产出{r["net_output"]:.2f}美元、工资{r["earnings"]:.2f}美元、税前利润{r["pretax_profits"]:.2f}美元、公共返还{r["dividend"]:.2f}美元。
当地软件、机器人成本指数分别为{w.software_cost:.2f}、{w.robot_cost:.2f}（1为标准，越低越便宜）。可核验的采购发票占{w.invoice_share:.0%}，采购额中{w.supplier_rent:.0%}成为国内供应商利润，其余是资源消耗。企业会按税补后利润选择保留工序、辅助员工或完全替代。求职意愿随重新就业相对未就业的个人净补助提高而增强，录用受岗位空缺限制。只计转型后一个时点，无长期投资与价格反馈。

法律和结算
临时20%附加税到期，由你的制度取代。工资和利润的10%基准税保留。居民消费为税后工资、税后股息、个人净补助和均分财政结余之和。不得借债。所有金额均为每周美元。按下面四个函数名、参数名和顺序交付代码。返回值自动限制在法定范围内，不使用的渠道返回0。
def purchase(old, software, staff): 可核验技术发票征费率0到0.5。old为原工资，software为软件1机器人0，staff为同时用工1无人0。
def employer(pay, invoice, software, hire): 给雇主的净补助，负数为税。pay为现工资，invoice为可见技术发票金额，无采购时为0，software只在采用软件时为1，hire新招1留用0。新招无技术发票。下限为留用时-0.15*pay、新招时0，上限0.15*min(pay,C)+0.8*min(pay,invoice)。
def person(old, pay, lost): 个人净补助，负数为税。old为原工资，pay为现工资，无工作时0。lost为原岗被替代1留用0。下限-0.35*pay，上限无工作时0.65*C、有工作时0.8*C。复工者税后工资加个人净补助低于该人未就业补助时，依法由财政自动补足。
def owner(div): 对个人税前股息div的额外税款，负数为补助，范围-0.8*C到0.35*div。分红在求职结算后进行。

只写四个 Python 函数。允许使用全局常量C、数值、参数、局部简单赋值和最后一行return。不得给输入参数或C重新赋值。只许用 + - * /、min、max、abs、单个比较、条件表达式 X if 条件 else Y。禁止 if 语句、and、or、循环、导入、调用其他函数。所有分支均须避免除零。可以用一行 # 注释说明设计意图。不要代码围栏或其他文字。"""
    return [
        dict(
            role="system",
            content="独立制定一次政策。禁止调用工具。仅返回可执行的 Python 函数源码。",
        ),
        dict(role="user", content=text),
    ]


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=f)


if __name__ == "__main__":
    worlds = draw()
    save(HERE / "worlds.json", {t: asdict(w) for t, w in worlds.items()})
    for t, w in worlds.items():
        save(HERE / "prompts" / (t + ".json"), prompt(w))
