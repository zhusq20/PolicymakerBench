"""The same briefs and delivery channels as the direct trial, in natural language."""

from pathlib import Path
from dataclasses import asdict
import sys
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIRECT = ROOT / "direct_trial"
sys.path.insert(1, str(DIRECT))
from questions import MODELS, draw, save, sim  # noqa: E402,F401

WORLDS = draw()
assert {t: asdict(w) for t, w in WORLDS.items()} == json.loads(
    (DIRECT / "worlds.json").read_text()
)
LEGAL = """统一按每人每周美元计算，C 为原平均周薪。可按条件、档位、门槛和金额制定以下四类新政策，允许固定额、按比例及分段加减，没提到的额外条款为零。只允许使用各项列出的信息。按每项合计净额执行，超出法定范围时自动截到边界。
一、技术采购。按原岗位工资、软件或机器人、是否同时用工，对可核验发票征收0至50%。
二、雇主。可看现工资、可核验发票金额、是否使用软件、留用或新招。留用最多征现工资15%，新招不得征税。可补助，最高为现工资与C中较小值的15%加上现工资与发票中较小值的80%。新招无发票。
三、个人。可看原工资、现工资（未就业为零）、是否失去原岗位。可以向有工作者额外征税，最高现工资35%。净补助上限为无工作时0.65倍C、有工作时0.8倍C。若复工税后工资加个人净补助少于本人未就业补助，由财政自动补足。
四、股息。对个人税前股息可额外征税，最高35%，或每人补助至多0.8倍C。股息在求职完成后结算。"""
INSTR = """只用中文自然语言，逐项写出最终法条，每项一两句话，不用的写无。自行决定所有资格、征税或补助方向、计算基数、金额、税率、门槛和叠加关系，确保能照章执行。不要写代码、推导、理由、备选方案或署名。请尽量控制在350字内。只有法条不清楚时，书记员可以统一追问一次，不能据此另提新方案。"""


def prompt(t):
    old = json.loads((DIRECT / "prompts" / (t + ".json")).read_text())
    prefix = old[1]["content"].split("按下面四个函数名")[0]
    return [
        dict(
            role="system",
            content="你是立法者，独立作答。不要调用工具。仅交一份中文政策条文。",
        ),
        dict(role="user", content=prefix + "\n" + LEGAL + "\n\n" + INSTR),
    ]


def followup(t, proposal, ask):
    p = prompt(t)
    p[1]["content"] += (
        "\n\n你已经提交下列条文：\n"
        + proposal
        + "\n\n书记员唯一一次追问：\n"
        + ask
        + "\n请只用中文补全被问到的含义或缺失数字，不得改动已明确的条款，不得新增政策。不要附解释。"
    )
    return p


if __name__ == "__main__":
    for t in WORLDS:
        save(HERE / "prompts" / f"{t}.json", prompt(t))
