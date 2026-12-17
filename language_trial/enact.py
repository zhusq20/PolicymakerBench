"""Expand the translator's expressions into the four original statutory functions."""

import ast
import json
from protocol import HERE, sim
import evaluate as ev

FIELDS = "sw0 robot0 sw1 robot1 keep hire stay out back owner".split()
SCOPE = (
    [{"old"}] * 4
    + [{"pay", "invoice", "software"}, {"pay"}]
    + [{"pay", "old"}] * 3
    + [{"div"}]
)


def decode(s):
    if s.startswith(("ASK ", "FAIL ")):
        raise ValueError(s[:150])
    obj = json.loads(ev.source(s), object_pairs_hook=sim.unique_keys)
    if not isinstance(obj, dict) or set(obj) != set(FIELDS):
        raise ValueError("missing or extra field")
    result = {}
    for name, allowed in zip(FIELDS, SCOPE, strict=True):
        expr = str(obj[name]).strip()
        if len(expr) > 1800:
            raise ValueError("size")
        node = ast.parse(expr, mode="eval")
        ev.fn.expr(node.body, allowed | {"C"})
        result[name] = ast.unparse(node.body)
    return result


def code(s):
    x = decode(s)
    source = """def purchase(old, software, staff):
    auto = ({sw0}) if software == 1 else ({robot0})
    assist = ({sw1}) if software == 1 else ({robot1})
    return assist if staff == 1 else auto

def employer(pay, invoice, software, hire):
    return ({hire}) if hire == 1 else ({keep})

def person(old, pay, lost):
    return ({stay}) if lost == 0 else (({out}) if pay == 0 else ({back}))

def owner(div):
    return ({owner})
""".format(**x)
    ev.compile_rule(source)
    return source


def test_pilot():
    from trial_check import SAMPLES

    checks = 0
    for i, policy in enumerate(SAMPLES):
        r = json.loads((HERE / "pilot" / f"{i}.json").read_text())
        assert policy == r["sample"]
        s = r["output"]
        if i in (2, 4):
            assert s.startswith("ASK ")
            continue
        raw = ev.fn.Program(code(s), 1).bind([0])
        for w in (500, 1000, 1800, 3200):
            for software, staff in [(1, 0), (0, 0), (1, 1), (0, 1)]:
                v = raw("purchase", w, software, staff)
                expect = {
                    0: 0.3 * (1 - staff),
                    1: 0,
                    3: 0.08 * software if staff else 0.44,
                }[i]
                assert abs(v - expect) < 1e-8
                checks += 1
            for hire in (0, 1):
                inv = 0 if hire else 200
                v = raw("employer", w, inv, 1, hire)
                expect = {
                    0: 0,
                    1: 0.12 * min(w, sim.CAP) if hire else -0.08 * w,
                    3: 0.4 * min(w, inv),
                }[i]
                assert abs(v - expect) < 1e-8
                checks += 1
            for y, lost in [(w, 0), (0, 1), (w * 0.4, 1), (w * 1.1, 1)]:
                v = raw("person", w, y, lost)
                expect = {
                    0: min(500, 0.5 * max(0, w - y)) if lost and y else 0,
                    1: max(0, 700 - 0.9 * y) if not lost else (0 if y else 0.45 * w),
                    3: -0.2 * max(0, y - 1500) + 0.05 * y * lost,
                }[i]
                assert abs(v - expect) < 1e-8
                checks += 1
            assert (
                abs(
                    raw("owner", w)
                    - {0: 0.22 * max(0, w - 1000), 1: -50, 3: 0.35 * w}[i]
                )
                < 1e-8
            )
            checks += 1
    print(checks, "amounts or rates verified and 2 clarification requests")


if __name__ == "__main__":
    test_pilot()
