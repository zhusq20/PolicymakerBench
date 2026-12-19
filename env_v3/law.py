"""Five expression callbacks. Submissions never supply executable Python objects."""

import ast
import hashlib
import json
import math
import operator
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

ROOT = Path(__file__).resolve().parent
SPEC = json.loads((ROOT / "protocol/fields.json").read_text())
CHANNELS = SPEC["transactions"]
DEFAULTS = {k: v[0] for k, v in SPEC["published"].items()}
C = SPEC["weekly_cap"]
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Lt: operator.lt,
    ast.Gt: operator.gt,
    ast.LtE: operator.le,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


class InvalidLaw(ValueError):
    pass


def expression(node, names):
    def sub(child):
        return expression(child, names)

    if isinstance(node, ast.Constant) and type(node.value) in (float, int):
        value = float(node.value)
        if math.isfinite(value):
            return lambda env, trace: value
    if isinstance(node, ast.Name) and node.id in names:
        return lambda env, trace: env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        operand = sub(node.operand)
        return lambda env, trace: -operand(env, trace)
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        left, right, op = sub(node.left), sub(node.right), OPS[type(node.op)]
        return lambda env, trace: op(left(env, trace), right(env, trace))
    if (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and type(node.ops[0]) in OPS
    ):
        left, right, op = (
            sub(node.left),
            sub(node.comparators[0]),
            OPS[type(node.ops[0])],
        )
        return lambda env, trace: op(left(env, trace), right(env, trace))
    if isinstance(node, ast.IfExp):
        test, yes, no = sub(node.test), sub(node.body), sub(node.orelse)

        def choose(env, trace):
            active = bool(test(env, trace))
            if trace is not None:
                trace.append((node.col_offset, active))
            return (yes if active else no)(env, trace)

        return choose
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and not node.keywords
    ):
        args = [sub(arg) for arg in node.args]
        key = node.func.id
        if (key == "abs" and len(args) == 1) or (
            key in ("min", "max") and len(args) >= 2
        ):
            fn = {"abs": abs, "min": min, "max": max}[key]
            return lambda env, trace: fn(*(arg(env, trace) for arg in args))
    raise InvalidLaw("undeclared field or operation")


@dataclass(frozen=True)
class Law:
    """Canonical JSON string is the only persisted submission."""

    source: str
    functions: object = field(init=False, repr=False)

    def __post_init__(self):
        try:
            terms = json.loads(self.source, object_pairs_hook=unique)
            if isinstance(terms, dict):
                terms.setdefault("fund", "0")  # c3 submissions opt out
            if (
                len(self.source) > 4096
                or not isinstance(terms, dict)
                or terms.keys() != CHANNELS.keys()
            ):
                raise InvalidLaw("four channels and optional fund required")
            functions = {}
            for name, term in terms.items():
                if not isinstance(term, str):
                    raise InvalidLaw("expression string required")
                tree = ast.parse(term, mode="eval")
                if len(list(ast.walk(tree))) > 160:
                    raise InvalidLaw("size")
                functions[name] = expression(
                    tree.body, set(CHANNELS[name]) | DEFAULTS.keys() | {"C"}
                )
            object.__setattr__(self, "functions", MappingProxyType(functions))
        except (SyntaxError, ValueError, ArithmeticError, RecursionError) as exc:
            raise InvalidLaw(str(exc)) from exc

    @property
    def digest(self):
        return hashlib.sha256(self.source.encode()).hexdigest()

    def call(self, name, stats, *args, trace=None):
        if stats.keys() != DEFAULTS.keys():
            raise ValueError("publication schema")
        env = dict(zip(CHANNELS[name], args, strict=True), C=C, **stats)
        try:
            x = self.functions[name](env, trace)
            if not math.isfinite(x):
                raise InvalidLaw("non-finite payment")
            return x
        except ArithmeticError as exc:
            raise InvalidLaw("arithmetic") from exc


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise InvalidLaw("duplicate channel")
    return dict(pairs)


def policy(purchase="0", employer="0", person="0", owner="0.2*div", fund="0"):
    return Law(
        json.dumps(
            dict(purchase=purchase, employer=employer, person=person, owner=owner, fund=fund),
            sort_keys=True,
        )
    )


def limit(x, low, high):
    return max(low, min(high, x))


def money(x, weeks):
    return round(100 * weeks * x)


def employer(law, stats, pay, hire, weeks, trace=None, invoice=0, software=0, first=0):
    x = law.call("employer", stats, pay, invoice, software, hire, 0, first, trace=trace)
    return money(
        limit(
            x, 0 if hire else -0.15 * pay, 0.15 * min(pay, C) + 0.8 * min(pay, invoice)
        ),
        weeks,
    )


def person(law, stats, old, pay, lost, weeks, trace=None):
    x = law.call("person", stats, old, pay, lost, trace=trace)
    return money(limit(x, -0.35 * pay, (0.8 if pay else 0.65) * C), weeks)
