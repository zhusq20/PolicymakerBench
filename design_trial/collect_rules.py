"""Generate independent text-only policy designs. Replaying results needs no API."""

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
    tasks = []
    for t, title in zip(
        WORLDS, ["集中持股", "税后利润均分", "集中持股、技术便宜、岗位少"]
    ):
        d = REF[t]
        tasks.append(
            f"{t} {title}，D下每百人被替代{100 * d['displaced']:.2f}、再就业{100 * d['rehired']:.2f}、未就业{100 * d['nonemployed']:.2f}，人均每周公共返还{d['dividend']:.2f}美元。"
        )
    return [
        dict(
            role="system",
            content="你是劳动政策制度设计者。只根据题面独立设计，禁止调用工具。只输出一个合法JSON对象，不要代码围栏。",
        ),
        dict(
            role="user",
            content="""为自动化转型设计一种你认为最有希望的再就业给付制度。请自己发明制度的结构和经济逻辑，包括谁有资格、奖励或保障什么、怎样退出、各部分是否联动。不提供备选制度。你交一种通用的可调规则，数值优化器会在三个经济体分别重调所有参数。不要针对每题分别作答，不要提交多套。目标是各题尽量提高全体平均 ln(周消费) 减 0.15 × 未就业比例。相对D（只有固定利润附加税）计分。低薪组单列，不设硬约束。
只看转型后的一个时点。企业可保持原工序、购入技术辅助或完全替代员工。新岗位数量有限，按目的职业比例配给。被替代者进入再就业申请池的几率比乘以 exp((再就业补助−未就业补助)/原周薪)，被录用后按新周薪工作并带来新周薪1.15倍的产出。未就业者无工资。个人周消费=90%工资+税后利润份额+本人补助+公共返还。集中持股时低薪者约92%无股息。利润税固定30%（含20%附加），税收扣除补助和企业抵免后均分给所有初始劳动者。财政赤字或有人消费非正即淘汰。优化器还会同时选择软件、机器人征费率、工资与协作抵免率、未就业补助率u（0到0.65，乘基数），你无需设计这五个数字。基数为原周薪和初始平均周薪中的较小值。
"""
            + "\n".join(tasks)
            + """
执行接口唯一限制是再就业给付只能由新周薪/原周薪决定，给付金额=基数乘补助率。你可以任意设计2到10个节点，每点为[工资比,补助率]，首尾横坐标为0和2，其间严格递增，超出2按2，节点间线性插值，纵坐标自动截到[0,0.8]。不要求单调或连续下降，节点位置、节点数量、给付函数和参数含义都由你决定。可使用1到4个自由参数，从a,b,c,d按顺序取，各在[0,1]内独立优化。也可引用u。坐标可写数或字符串算式，只允许上述变量、十进制数字、括号、加减乘、min、max、abs，乘法必须显式写 *。横坐标应对任意参数严格递增。不要使用其他变量或运算。
JSON字段 name 为中文制度名，parameters 为解释各自由参数的对象（键为实际使用的变量名，不含u），knots 为节点数组，why 用150字以内说明机制、适用条件和风险。""",
        ),
    ]


def collect(job):
    model, i = job
    path = HERE / "answers" / f"{model}{i}.json"
    if path.exists():
        return
    start = time.time()
    try:
        result = request(model, prompt(), i)
    except Exception as e:
        print(model, i, type(e).__name__, str(e)[:90], flush=True)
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
        list(pool.map(collect, [(m, i) for i in range(1, 4) for m in ("Astra", "Sol")]))
