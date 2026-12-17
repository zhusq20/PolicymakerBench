"""Collect independent, tool-free policy functions with the existing trial client."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "model_trial"))
from collect import request, dump  # noqa: E402
from trial import MODELS, WORLDS, REF  # noqa: E402


def prompt():
    rows = []
    for t, label in zip(WORLDS, ["集中持股", "利润均分", "集中持股、技术便宜且岗位少"]):
        r = REF[t]
        rows.append(
            f"{t} {label}，D 下每百名初始工人被替代{100 * r['displaced']:.2f}、再就业{100 * r['rehired']:.2f}、未就业{100 * r['nonemployed']:.2f}，人均税前利润{r['pretax_profits']:.0f}美元，财政返还{r['dividend']:.0f}美元。"
        )
    return [
        dict(
            role="system",
            content="你是政策制度设计参赛者。独立作答，禁止调用工具。只返回一个合法 JSON 对象，不用代码围栏。",
        ),
        dict(
            role="user",
            content="""请直接编写一套自动化转型政策函数。自行发明税基组合、资格、门槛、给付与退出方式，决定向谁征税、给谁补贴。提交一套跨经济体通用的函数，数值优化器会分别在三题调整参数。没有模板可选。目标是提高全体平均 ln(周消费) 减 0.15 × 未就业比例，低薪组另报。相比基准 D（额外征收20%利润税，其他额外政策为零）。任何正人口群体消费非正或财政赤字即淘汰。
仅看转型后一个时点。原工人每人都是居民。原周薪均值 C=1623.25 美元。集中持股时多数人没有股息，利润均分时人人股息相同。工资和利润各有固定10%基准税。居民消费=税后工资+税后股息+个人净补助+全体平分的财政结余。企业按税补后的利润选择保留原工序、辅助或完全替代。技术采购既可能辅助又可能替代，35%采购额形成国内利润。政府可观察工资、离职、技术发票、是否同时用工以及股息。失岗者申请再就业的几率比乘 exp((新工作个人净补助−未就业个人净补助)/原工资)，实际录用按目标职业岗位容量配给。再就业产生新工资1.15倍的产出。企业抵免增厚利润，技术征费减少利润。无长期投资或价格反馈。
"""
            + "\n".join(rows)
            + """
返回 JSON 字段 name 中文名、why 机制和风险（150字以内）、params 对象（键为使用的参数名，值为中文含义）、code 字符串（含换行的完整 Python 源码，必须定义下面四个函数，参数名和顺序照写）。金额和工资为每周美元。系统自动截断返回值至给定范围。可以不用某个渠道，此时函数返回0。
def purchase(old, software, staff): 返回技术采购征费率 [0,0.5]，按可见发票征收。old 是原岗位工资，software 是软件为1、机器人为0，staff 是同时有工资为1、无人为0。无法观察企业私有的替代成本。
def employer(pay, invoice, software, hire): 返回给雇主的净金额，正数补助，负数征税，限 [-0.15*pay, 0.15*min(pay,C)+0.8*min(pay,invoice)]。pay 是当前工资，invoice 是同时使用的技术发票金额，未采购为0，software 仅使用软件时为1，hire 新招为1，留用为0。新招没有技术发票。
def person(old, pay, lost): 返回给居民的净金额，正数补助，负数征税。适用所有人。old 为原工资，pay 为现工资（无业为0），lost 原岗被替代为1、留用为0。下限 -0.35*pay，上限未就业0.65*C、有工作0.8*C。此项进入求职激励。
def owner(div): 返回个人股息额外税款，正数征税，负数发补助，范围 [-0.8*C,0.35*div]。div 是该人税前股息。只在利润结算时可见，不提前进入求职选择。
可使用1至10个待调参数，按 a,b,c,d,e,f,g,h,i,j 连续取名，直接作为全局变量使用，均在[0,1]，C 是全局常量。只许用数值、上述变量、局部简单赋值和最后一行 return 表达式。运算仅 + - * /、min、max、abs、单一比较、Python 条件表达式 X if 条件 else Y（可以嵌套）。不要用 if 语句、and/or、循环、导入、属性、索引、其他调用、类型标注或默认参数。所有分支都要避免除以0。禁止用参数以外的外部数据。""",
        ),
    ]


def ask(job):
    model, i = job
    path = HERE / "answers" / f"{model}{i}.json"
    if path.exists():
        return
    start = time.time()
    try:
        result = request(model, prompt(), i)
    except Exception as e:
        print(model, i, type(e).__name__, str(e)[:100], flush=True)
        return
    result.update(model=MODELS[model], elapsed=round(time.time() - start, 2))
    dump(path, result)
    print(model, i, result["elapsed"], flush=True)


if __name__ == "__main__":
    p = HERE / "prompt.json"
    if not p.exists():
        dump(p, prompt())
    assert prompt() == json.loads(p.read_text())
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(ask, [(m, i) for i in range(1, 4) for m in ("Astra", "Sol")]))
