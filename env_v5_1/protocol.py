"""v5.1 policymaker interface. Keep the law schema and observations identical to v5."""

from env_v3_1.score import evaluate
from env_v5 import protocol as base

from .engine import submission
from .scenarios import configure


def prompt(w, target, shock="ai", *, sequential=False, update=None):
    w = configure(w)
    messages = base.prompt(w, target, shock, sequential=sequential, update=update)
    if w["providers"] == 1:
        return messages
    text = messages[1]["content"]
    # Only edit the static provider paragraph. Never search or replace the
    # serialized law or other observations that can contain submitted text.
    start = text.rindex("基准周费为运行成本")
    end = text.index("折旧腾出的空间", start)
    old = text[start:end]
    charge = "一周资本费为unit_cost乘(wear+hurdle)除以硬件指数、算法指数及自身效率。"
    price = old[: old.index("预计按更新的利用率")]
    if w["pricing"] != "v5":
        target = (
            "目标价取正常价和最低对手上季价乘(1-markup×上季本家闲置率)的较低值。"
            if w["pricing"] == "follow"
            else "折扣价为正常价与最低对手上季价的较低者乘(1-markup)。目标价按本家上季闲置率从正常价向折扣价移动，售罄则以正常价为目标。"
        )
        price = (
            "首季按运行成本加一周资本费除以max(0.25,utilization)后再加成markup。"
            "此后正常价为运行成本与一周资本费之和加成markup。"
            + target
            + "没有本家负载记录或没有可供货且上季有负载记录的对手时目标为正常价。"
            "报价从本家上季价向目标价调整response比例，最低为运行成本。"
            "平滑利用率每季按本家实际负载更新25%。设备季折旧wear，正利润分红payout_rate。"
        )
    rule = {
        "spot": "按本季信号，周毛利乘平滑利用率须超过一周资本费。",
        "smooth": "按信号均值，周毛利乘平滑利用率须超过一周资本费。",
        "tail": "第k周产能须使周毛利乘信号达到k的历史频率超过一周资本费。",
        "mean": "按信号均值取整，周毛利须超过一周资本费。",
    }[w["planning"]]
    memory = 1 if w["planning"] == "spot" else w["memory"]
    plan = (
        f"各家以实际交付加剩余电量可满足的未成交申请为需求信号，剩余电量按未满足申请比例分摊。取最近{memory}季已有信号。"
        + rule
        + "周毛利为本季报价减运行成本。目标总量不能超过地区供电上限，超出则按比例缩减。扣除存续和在建算力后按缺口投资，先动用现金比例finance，再按法律用公共基金补缺。"
    )
    messages[1]["content"] = text[:start] + charge + price + plan + text[end:]
    return messages


def conduct(case, target, shock, respond, *, sequential=False):
    w = case["worlds"][0]
    calls = []

    def ask(update=None):
        messages = prompt(w, target, shock, sequential=sequential, update=update)
        reply = respond(messages)
        calls.append({"messages": messages, "reply": reply})
        return base.decode(reply)

    paths = submission(
        ask(), w, case["paths"], profile=target, revise=ask if sequential else None
    )
    return {"calls": calls, "paths": paths, "score": evaluate(w, paths, target)}
