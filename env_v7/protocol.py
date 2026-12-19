"""The v6 brief with the new range of the purchase tax."""

from env_v3.law import InvalidLaw
from env_v3_1.score import evaluate
from env_v5.protocol import decode
from env_v6 import protocol as base
from env_v6.law import Law

from .market import MAIN, OLD_CAP, PURCHASE_CAP

OLD = f"purchase 输出技术发票税率0至{OLD_CAP}，"
NEW = (
    f"purchase 输出技术发票税率0至{PURCHASE_CAP:g}，即税额最高为发票的{PURCHASE_CAP:g}倍。"
    "企业按税后利润在无人、协同和雇人之间选择，税率足够高时会放弃该技术，"
)


def prompt(world, profile, shock, *, sequential=False, update=None):
    messages = base.prompt(world, profile, shock, sequential=sequential, update=update)
    text = messages[1]["content"]
    # The rule sits in the static suffix. A revision may quote any law text before it.
    start = text.rindex(OLD)
    messages[1]["content"] = text[:start] + NEW + text[start + len(OLD) :]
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
