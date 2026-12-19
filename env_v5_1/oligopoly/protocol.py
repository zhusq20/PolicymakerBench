"""Only public rules, the local brief and branch-specific past observations."""

import json
from pathlib import Path

from env_v3.law import Law, InvalidLaw
from env_v3_1.score import evaluate
from env_v4.scenarios import SUPERINTELLIGENCE
from env_v5.protocol import decode, encode
from market_structure import v51
from market_structure.protocol import prompt as fine_prompt
from .market import MAIN, configure

NEAR = json.loads((Path(__file__).parent / "results/near.json").read_text())


def prompt(world, profile, shock, *, sequential=False, update=None):
    w = configure(world)
    if w["providers"] != 3 or w["memory"] != 4:
        raise ValueError("blind tasks use the three-provider main market")
    messages = fine_prompt(v51, w, profile, shock, sequential=sequential, update=update)
    text = messages[1]["content"]
    # Search from the static suffix only. Revisions may contain any law text.
    start = text.rindex("总算力与额外机位各按整数")
    end = text.index("各家以实际交付", start)
    rules = (
        "总算力和备用机位各按整数尽量均分，三家自身效率均为1，服务质量相同。按最便宜的在营报价估计利润优势排队，再按剩余产能从低价到高价拆单，无切换费，"
        "同价按(企业编号+季度)模3起循环。须满足整单或用满窗口，利润未超过备选则放弃。"
        "每周运行成本为opex_basis乘(313/算法指数+594*energy_price*单位能耗)/(4*37883*0.71)，编号0、1、2分别乘0.9、1、1.1。"
        "周资本费为unit_cost乘(wear+hurdle)除以硬件和算法指数。首季把周资本费除以max(0.25,utilization)后加运行成本再加成markup。"
        "以后正常价为运行成本与周资本费之和加成markup。三家同时报价。若本家上季有闲置且上季有产能的对手继续经营，"
        "对手上季报价按上季产能加权，其均价与本家正常价取低者乘(1-markup)为折扣价。目标从正常价向折扣价移动本家上季闲置比例。"
        "若本家上季有产能且继续经营的各家上季均无闲置，正常价另加成markup乘上季需求信号中未交付的比例（信号为零则不加）。其余目标为正常价。"
        "本家上季价向目标调整response比例，最低为运行成本。设备季折旧wear，正利润分红payout_rate。"
        "若本季及之前连续至少4季折旧后亏损、本季交付低于设备潜能一半且无在建项目，则非末季结算时永久退出，"
        "当季不再投资，设备剩余账面价值全额冲销，公私股东按持股承担损失，现金留待终期清算。不进入新厂商。历史closed为季末退出状态。"
    )
    messages[1]["content"] = text[:start] + rules + text[end:]
    return messages


def submission(source, world, paths, *, profile="legacy", revise=None):
    if len(paths) != 2 or paths[0][:5] != paths[1][:5]:
        raise ValueError("paired futures required")
    try:
        law = Law(source)
    except InvalidLaw as exc:
        return [
            dict(status="INVALID", reason=str(exc), rows=[], decisions=[])
            for _ in paths
        ]
    return [
        MAIN.replay(world, path, law, profile=profile, revise=revise) for path in paths
    ]


def conduct(case, profile, shock, respond, *, sequential=False):
    w = case["worlds"][0]
    calls = []

    def ask(obs=None):
        msg = prompt(w, profile, shock, sequential=sequential, update=obs)
        reply = respond(msg)
        calls.append(dict(messages=msg, reply=reply))
        return decode(reply)

    results = submission(
        ask(), w, case["paths"], profile=profile, revise=ask if sequential else None
    )
    return dict(paths=results, calls=calls, score=evaluate(w, results, profile))
