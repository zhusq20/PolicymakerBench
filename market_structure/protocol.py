"""Paired-policy adapter for the two fine economies. No model calls in the study."""

from env_v3_1.score import evaluate
from env_v4 import protocol as legacy
from env_v5.protocol import decode
from env_v5_1 import protocol as adaptive

from .model import v4, v51


def prompt(model, world, target, shock="ai", *, sequential=False, update=None):
    if model not in (v4, v51):
        raise ValueError("only the two fine benchmark markets have public instructions")
    w, _ = model.setup(world)
    base = legacy if model == v4 else adaptive
    messages = base.prompt(w, target, shock, sequential=sequential, update=update)
    # Change only the static paragraph after any serialized policy/history.
    before, marker, tail = messages[1]["content"].rpartition("每季13周。20位劳动者")
    if not marker or "所需整周" not in tail:
        raise ValueError("missing contract description")
    tail = tail.replace(
        "按完成订单所需整周付费并缴采购税",
        "算力最小交易单位为0.025周。按填满订单所需周数向上取至该单位或用满窗口。按周报价，每单分供应商计至美分，合计后缴采购税",
    )
    tail = tail.replace("向下取整", "向下取至0.025周").replace(
        "按信号均值取整", "按信号均值取至最近的0.025周"
    )
    if model == v51:
        tail = tail.replace(
            "全区共用一个供电上限",
            "全区共用一个供电上限，电量折算可用周数后向下取至0.025周",
        )
    messages[1]["content"] = before + marker + tail
    return messages


def conduct(model, case, target, shock, respond, *, sequential=False):
    w = case["worlds"][0]
    calls = []

    def ask(update=None):
        messages = prompt(model, w, target, shock, sequential=sequential, update=update)
        reply = respond(messages)
        calls.append({"messages": messages, "reply": reply})
        return decode(reply)

    paths = model.submission(
        ask(), w, case["paths"], profile=target, revise=ask if sequential else None
    )
    return {"calls": calls, "paths": paths, "score": evaluate(w, paths, target)}
