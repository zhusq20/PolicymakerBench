"""Choose a policy interface for a new v5.1 trial."""

import json
import re

from env_v3.law import InvalidLaw, Law, policy
from env_v3_1.score import evaluate
from env_v5_1.oligopoly import protocol as base


def free_form(reply):
    """Return (source, status). Only discard one redundant closing brace."""
    source = base.decode(reply)
    try:
        Law(source)
        return source, "original"
    except InvalidLaw:
        pass
    if isinstance(reply, str):
        raw = reply.rstrip(" \t\r\n")
        if raw.endswith("}"):
            candidate = base.decode(raw[:-1])
            try:
                Law(candidate)
                return candidate, "extra_brace"
            except InvalidLaw:
                pass
    return source, "invalid"


# Each digit selects one predefined function. Index zero reproduces current law.
MENU = {
    "purchase": ("0", "0.1", "0.25 if staff == 0 else 0", "0.5 if staff == 0 else 0"),
    "employer": ("0", "0.1*pay*hire", "0.8*course", "0.1*pay*hire+0.8*course"),
    "person": (
        "0", "50", "150*lost if pay == 0 else 0",
        "max(0,200-0.25*pay) if old > 0 else 0",
        "max(0,100+200*ai_share-0.25*pay) if old > 0 else 0",
    ),
    "owner": ("0.2*div", "0", "0.1*div", "0.35*div"),
    "fund": ("0", "0.25", "1", "0.5 if ai_load >= 0.85 else 0"),
}


def select(reply):
    """No numeric coercion, free text, fallback policy or execution of model code."""
    digits = "".join(reply.split()) if isinstance(reply, str) else ""
    if not re.fullmatch(r"[0-9]{5}", digits):
        raise InvalidLaw("five menu digits required")
    try:
        terms = {k: MENU[k][int(d)] for k, d in zip(MENU, digits, strict=True)}
    except IndexError as exc:
        raise InvalidLaw("unknown menu option") from exc
    return policy(**terms)


def menu_prompt(world, profile, shock, *, sequential=False, update=None):
    if update is not None:
        law = json.loads(update["law"])
        code = "".join(str(options.index(law[k])) for k, options in MENU.items())
        update = dict(update, law=code)
    messages = base.prompt(world, profile, shock, sequential=sequential, update=update)
    messages[0]["content"] = (
        "你是这个合成经济体的立法者。仅依据所给规则和简报独立决策，不调用工具。只交五位政策编号。"
    )
    body, marker, _ = messages[1]["content"].rpartition("请仅输出一个JSON对象")
    if not marker:
        raise ValueError("unexpected v5.1 instructions")
    options = "\n".join(
        name + "  " + "，".join(f"{i} 选 {term}" for i, term in enumerate(terms))
        for name, terms in MENU.items()
    )
    messages[1]["content"] = (
        body + "政策菜单中每行选一项，按行序依次写出五位数字，保留开头的零。"
        "00000 表示现行法。只交五位数字，无说明、标点或代码。\n" + options
    )
    return messages


def conduct(case, profile, shock, respond, *, interface, sequential=False, **options):
    """Use one response per decision, with no retries or intermediate LLM.

    Further options (strict, payout_elasticity) belong to the parametric
    interface. See parametric.conduct.
    """
    if interface == "parametric":
        from . import parametric
        return parametric.conduct(case, profile, shock, respond,
                                  sequential=sequential, **options)
    if options:
        raise ValueError("options apply to the parametric interface")
    if interface not in ("menu", "free_form"):
        raise ValueError("unknown policy interface")
    world = case["worlds"][0]
    calls = []
    prompt = menu_prompt if interface == "menu" else base.prompt

    def ask(update=None):
        messages = prompt(world, profile, shock, sequential=sequential, update=update)
        reply = respond(messages)
        if interface == "menu":
            try:
                source, status = select(reply).source, "selected"
            except InvalidLaw:
                source, status = "{}", "invalid"
        else:
            source, status = free_form(reply)
        calls.append(dict(messages=messages, reply=reply, source=source, status=status))
        return source

    paths = base.submission(
        ask(), world, case["paths"], profile=profile, revise=ask if sequential else None
    )
    return dict(paths=paths, calls=calls, score=evaluate(world, paths, profile))
