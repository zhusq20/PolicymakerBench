"""Print only anonymized submissions and clauses for pre-score review."""

import sys
import json
import re
from pipeline import KEYS, target, origin, text
from enact import FIELDS, code


def render(k, stage):
    p = target(k, stage)
    if not p.exists():
        return
    msg = text(p)
    if "ask" in sys.argv and not msg.startswith("ASK"):
        return
    print(k, re.sub(r"\s+", " ", text(origin(k))))
    if target(k, "reply").exists():
        print("Q", text(target(k, "first")))
        print("A", text(target(k, "reply")))
    try:
        code(msg)
        d = json.loads(msg)
        print(" | ".join(str(d[f]).replace(" ", "") for f in FIELDS))
    except Exception as e:
        print("!!", str(e)[:75], msg[:750])


if __name__ == "__main__":
    for k in KEYS:
        if len(sys.argv) < 3 or k in sys.argv or "ask" in sys.argv:
            render(k, sys.argv[1])
