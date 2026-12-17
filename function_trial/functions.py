"""Only mathematical expressions in declared function bodies. No eval, exec, imports or attribute access from submissions."""

import ast
from functools import lru_cache, reduce
import hashlib
import json
import math
import operator
from pathlib import Path
import sys
import numpy as np
from alternatives import MATCHED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "results"
for line in (HERE / "inputs.sha256").read_text().splitlines():
    digest, path = line.split()
    if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
        raise ValueError(path)
sys.path.insert(1, str(ROOT / "model_trial"))
sys.path.insert(2, str(ROOT / "design_trial"))
from trial import BASE, REF, WORLDS, sim  # noqa: E402,F401
import rules as old  # noqa: E402

CHANNELS = {
    "purchase": ("old", "software", "staff"),
    "employer": ("pay", "invoice", "software", "hire"),
    "person": ("old", "pay", "lost"),
    "owner": ("div",),
}
PARAMS = "abcdefghij"
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}
MODELS = [f"{m}{i}" for m in ["Astra", "Sol"] for i in range(1, 4)]
LEGACY = ("Loss", "Bridge", "Free10")
CONTROLS = ("Flat", "Floor")
ALL = LEGACY + CONTROLS + tuple(MODELS) + tuple(MATCHED)


def expr(node, names):
    def sub(x):
        return expr(x, names)

    if (
        isinstance(node, ast.Constant)
        and type(node.value) in (int, float)
        and math.isfinite(node.value)
    ):
        v = float(node.value)
        return lambda env: v
    if isinstance(node, ast.Name) and node.id in names:
        return lambda env: env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        f = sub(node.operand)
        return lambda env: -f(env)
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        f, g, op = sub(node.left), sub(node.right), OPS[type(node.op)]
        return lambda env: op(f(env), g(env))
    if (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and type(node.ops[0]) in OPS
    ):
        f, g, op = sub(node.left), sub(node.comparators[0]), OPS[type(node.ops[0])]
        return lambda env: op(f(env), g(env))
    if isinstance(node, ast.IfExp):
        test, yes, no = sub(node.test), sub(node.body), sub(node.orelse)
        return lambda env: np.where(test(env), yes(env), no(env))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and not node.keywords
    ):
        args = list(map(sub, node.args))
        if node.func.id == "abs" and len(args) == 1:
            return lambda env: abs(args[0](env))
        if node.func.id in ("max", "min") and len(args) >= 2:
            fn = np.maximum if node.func.id == "max" else np.minimum
            return lambda env: reduce(fn, (f(env) for f in args))
    raise ValueError(ast.dump(node)[:130])


class Program:
    def __init__(self, code, n):
        if len(code) > 10000 or not 1 <= n <= 10:
            raise ValueError("size")
        tree = ast.parse(code)
        if len(list(ast.walk(tree))) > 1800:
            raise ValueError("complexity")
        self.n = n
        self.bodies = {}
        for fn in tree.body:
            if (
                not isinstance(fn, ast.FunctionDef)
                or fn.name not in CHANNELS
                or fn.name in self.bodies
            ):
                raise ValueError("function")
            a = fn.args
            if (
                a.posonlyargs
                or a.kwonlyargs
                or a.vararg
                or a.kwarg
                or a.defaults
                or fn.decorator_list
                or fn.returns
                or any(k.annotation for k in a.args)
                or tuple(k.arg for k in a.args) != CHANNELS[fn.name]
            ):
                raise ValueError("signature")
            names = set(CHANNELS[fn.name]) | set(PARAMS[:n]) | {"C"}
            protected = names.copy()
            statements = []
            for line in fn.body[:-1]:
                if (
                    not isinstance(line, ast.Assign)
                    or len(line.targets) != 1
                    or not isinstance(line.targets[0], ast.Name)
                ):
                    raise ValueError("statement")
                key = line.targets[0].id
                if key in protected:
                    raise ValueError("overwrite input")
                statements.append((key, expr(line.value, names)))
                names.add(key)
            if not isinstance(fn.body[-1], ast.Return):
                raise ValueError("return")
            self.bodies[fn.name] = statements, expr(fn.body[-1].value, names)
        if self.bodies.keys() != CHANNELS.keys():
            raise ValueError("missing function")

    def bind(self, x):
        if len(x) != self.n or not all(0 <= v <= 1 for v in x):
            raise ValueError("params")
        values = dict(zip(PARAMS, x), C=sim.CAP)

        def call(name, *args):
            env = dict(values, **dict(zip(CHANNELS[name], args, strict=True)))
            statements, last = self.bodies[name]
            for k, f in statements:
                env[k] = f(env)
            return last(env)

        return call


BASE_CODE = """def purchase(old, software, staff):
    empty = a if software == 1 else b
    staffed = c if software == 1 else d
    return 0.5 * (staffed if staff == 1 else empty)
def employer(pay, invoice, software, hire):
    return 0.15 * e * min(pay,C) + 0.8 * f * min(pay,invoice)
def owner(div):
    return 0.35 * g * div
def person(old, pay, lost):
"""


@lru_cache(None)
def spec(family):
    if family in MATCHED:
        return MATCHED[family], 10
    if family in CONTROLS:
        pay = "-0.35*h*pay"
        if family == "Floor":
            pay += " + max(0,0.65*i*C-j*pay)"
        return BASE_CODE + "    return " + pay + "\n", 8 if family == "Flat" else 10
    if family not in MODELS:
        raise ValueError(family)
    raw = json.loads((HERE / "answers" / f"{family}.json").read_text())
    ballot = json.loads(raw["output"], object_pairs_hook=sim.unique_keys)
    n = len(ballot["params"])
    if set(PARAMS[:n]) != ballot["params"].keys():
        raise ValueError("param keys")
    return ballot["code"], n


@lru_cache(None)
def program(family):
    return Program(*spec(family))


def dimension(family):
    return old.dimension(family) + 1 if family in LEGACY else program(family).n


def legacy_policy(family, x):
    return dict(old.policy(family, x[:-1]), profits=0.35 * x[-1])


def legacy(p):
    sim.validate(p)

    def call(name, *args):
        if name == "purchase":
            return np.where(args[1], p["software"], p["robot"])
        if name == "owner":
            return p["profits"] * args[0]
        if name == "employer":
            w, v, _, _ = args
            return p["payroll"] * np.minimum(w, sim.CAP) + p["joint"] * np.minimum(w, v)
        w, y, lost = args
        if "schedule" in p:
            xp, yp = zip(*p["schedule"])
            insured = np.minimum(w, sim.CAP) * np.interp(y / w, xp, yp)
        else:
            insured = p["wage_loss"] * np.minimum(np.maximum(w - y, 0), sim.CAP)
        return np.where(
            lost,
            np.where(y == 0, p["nonemployment"] * np.minimum(w, sim.CAP), insured),
            0.0,
        )

    return call


def bind(family, x):
    if family in LEGACY:
        return legacy(legacy_policy(family, x))
    return program(family).bind(x)
