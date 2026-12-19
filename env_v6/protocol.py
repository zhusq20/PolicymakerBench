"""The v5.1 oligopoly brief plus the debt ratio in the field table."""

import json

from env_v3.law import InvalidLaw
from env_v3_1.score import evaluate
from env_v5.protocol import decode, encode
from env_v5_1.oligopoly import protocol as base

from .law import DEBT, FIELD, Law
from .market import MAIN

MARK = "字段表（published依次为初值和含义）"


def prompt(world, profile, shock, *, sequential=False, update=None):
    messages = base.prompt(world, profile, shock, sequential=sequential, update=update)
    text = messages[1]["content"]
    # The field table sits in the static suffix. A revision may quote any law text before it.
    start = text.rindex(MARK) + len(MARK)
    end = text.index("\n", start)
    fields = json.loads(text[start:end])
    if DEBT in fields["published"]:
        raise ValueError("field table already lists the debt ratio")
    fields["published"][DEBT] = FIELD
    messages[1]["content"] = text[:start] + encode(fields) + text[end:]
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
