"""Translate declarative rule designs to ordinary L01 JSON. No model code runs."""

import ast
from functools import lru_cache
import hashlib
import json
import math
import operator
import random
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for line in (HERE / "inputs.sha256").read_text().splitlines():
    digest, path = line.split()
    if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
        raise RuntimeError(path)
sys.path.insert(1, str(ROOT / "model_trial"))
from trial import sim, BASE, KEYS, CAP, WORLDS, REF  # noqa: E402

OUT = HERE / "results"
MODELS = [f"{m}{i}" for m in ("Astra", "Sol") for i in range(1, 4)]
CONTROLS = {
    "NonePaid": 0,
    "Loss": 1,
    "Triangle": 1,
    "Bridge": 2,
    "Bonus": 1,
    "Grid4": 4,
    "Grid10": 10,
    "Free10": 18,
}
RANDOM = {}
for i in range(6):
    rng = random.Random(20261217 + i)
    RANDOM[f"Random{i + 1}"] = sorted(rng.uniform(0, 2) for _ in range(4))
CONTROLS.update(dict.fromkeys(RANDOM, 4))
FAMILIES = list(CONTROLS) + MODELS
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def expression(x, names):
    if type(x) in (float, int):
        x = str(x)
    if type(x) is not str or len(x) > 200:
        raise ValueError("expression")

    def visit(node):
        if (
            isinstance(node, ast.Constant)
            and type(node.value) in (int, float)
            and math.isfinite(node.value)
        ):
            return lambda env: float(node.value)
        if isinstance(node, ast.Name) and node.id in set(names):
            return lambda env: env[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            op = OPS[type(node.op)]
            left, right = visit(node.left), visit(node.right)
            return lambda env: op(left(env), right(env))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            arg = visit(node.operand)
            return lambda env: -arg(env)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
        ):
            fun = {"abs": abs, "max": max, "min": min}.get(node.func.id)
            args = list(map(visit, node.args))
            if fun and (len(args) == 1 if fun is abs else len(args) >= 2):
                return lambda env: fun(*(a(env) for a in args))
        raise ValueError("unsupported formula")

    return visit(ast.parse(x.strip(), mode="eval").body)


@lru_cache(None)
def design(family):
    if family not in MODELS:
        raise ValueError(family)
    raw = json.loads((HERE / "answers" / f"{family}.json").read_text())
    spec = json.loads(raw["output"], object_pairs_hook=sim.unique_keys)
    params = spec["parameters"]
    names = "abcd"[: len(params)]
    if not names or set(names) != params.keys() or not 2 <= len(spec["knots"]) <= 10:
        raise ValueError(family)
    nodes = [
        (expression(x, names + "u"), expression(y, names + "u"))
        for x, y in spec["knots"]
    ]
    return names, nodes


def dimension(family):
    return 5 + (CONTROLS[family] if family in CONTROLS else len(design(family)[0]))


def policy(family, z):
    if len(z) != dimension(family) or not all(0 <= v <= 1 for v in z):
        raise ValueError("coordinates")
    p = dict(BASE)
    for key, cap, v in zip(KEYS[:5], CAP, z):
        p[key] = cap * v
    a = z[5:]
    if family == "Loss":
        p["wage_loss"] = 0.8 * a[0]
    elif family == "Triangle":
        p["schedule"] = [[0, 0], [0.5, 0.8 * a[0]], [1, 0], [2, 0]]
    elif family == "Bridge":
        p["schedule"] = [[0, 0], [0.4, 0.8 * a[0]], [0.7, 0.8 * a[1]], [1, 0], [2, 0]]
    elif family == "Bonus":
        p["schedule"] = [[0, 0.8 * a[0]], [2, 0.8 * a[0]]]
    elif family in RANDOM:
        p["schedule"] = [
            [0, 0.8 * a[0]],
            *[[x, 0.8 * y] for x, y in zip(RANDOM[family], a)],
            [2, 0.8 * a[-1]],
        ]
    elif family in ("Grid4", "Grid10", "Free10"):
        n = min(len(a), 10)
        xs = [2 * i / (n - 1) for i in range(n)]
        if family == "Free10":
            # Sort movable abscissas. A tiny minimum step keeps ties legal.
            xs[1:-1] = [
                (2 - 9e-6) * v + i * 1e-6 for i, v in enumerate(sorted(a[10:]), 1)
            ]
        p["schedule"] = [[x, 0.8 * y] for x, y in zip(xs, a)]
    elif family != "NonePaid":
        names, nodes = design(family)
        env = dict(zip(names, a), u=p["nonemployment"])
        knots = []
        for fx, fy in nodes:
            x, y = fx(env), fy(env)
            if not math.isfinite(x) or not math.isfinite(y):
                raise ValueError("nonfinite")
            knots.append([x, max(0.0, min(0.8, y))])
        p["schedule"] = knots
    return sim.parse(json.dumps(p, allow_nan=False).encode())


def score(t, p):
    return sim.compare(p, sim.WORLDS[WORLDS[t]], reference=REF[t])
