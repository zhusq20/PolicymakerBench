"""Batch evaluation of the existing restricted grammar, including lazy branches."""

import ast
import json
from functools import reduce

import numpy as np

from env_v3.law import CHANNELS, InvalidLaw, OPS
from governor_us_v1.law import Law as ScalarLaw, DEFAULTS, CARETAKER, policy
from governor_us_v1 import calibration as c


def evaluate(node, env, indices):
    if isinstance(node, ast.Constant):
        return np.full(len(indices), float(node.value))
    if isinstance(node, ast.Name):
        value = env[node.id]
        return value[indices] if isinstance(value, np.ndarray) else np.full(len(indices), value)
    if isinstance(node, ast.UnaryOp):
        return -evaluate(node.operand, env, indices)
    if isinstance(node, ast.BinOp):
        return OPS[type(node.op)](evaluate(node.left, env, indices), evaluate(node.right, env, indices))
    if isinstance(node, ast.Compare):
        # Python permits arithmetic on comparison results; NumPy bool + bool
        # otherwise means OR and bool subtraction fails.
        return OPS[type(node.ops[0])](evaluate(node.left, env, indices), evaluate(node.comparators[0], env, indices)).astype(float)
    if isinstance(node, ast.IfExp):
        yes = evaluate(node.test, env, indices).astype(bool)
        result = np.empty(len(indices))
        # Do not evaluate a division by zero in an unselected branch.
        for chosen, child in ((yes, node.body), (~yes, node.orelse)):
            if chosen.any():
                result[chosen] = evaluate(child, env, indices[chosen])
        return result
    if isinstance(node, ast.Call):
        args = [evaluate(a, env, indices) for a in node.args]
        return np.abs(args[0]) if node.func.id == "abs" else reduce(np.minimum if node.func.id == "min" else np.maximum, args)
    raise InvalidLaw("undeclared operation")


class Law(ScalarLaw):
    def __post_init__(self):
        super().__post_init__()
        terms = json.loads(self.source)
        terms.setdefault("fund", "0")
        object.__setattr__(self, "trees", {k: ast.parse(v, mode="eval").body for k, v in terms.items()})

    def values(self, name, stats, **args):
        if set(args) != set(CHANNELS[name]) or stats.keys() != DEFAULTS.keys():
            raise ValueError("transaction/publication schema")
        arrays = np.broadcast_arrays(*(np.asarray(args[k], dtype=float) for k in CHANNELS[name]))
        shape = arrays[0].shape
        env = dict(stats, C=c.WAGE)
        env.update({k: x.reshape(-1) for k, x in zip(CHANNELS[name], arrays, strict=True)})
        try:
            with np.errstate(divide="raise", invalid="raise", over="raise"):
                result = evaluate(self.trees[name], env, np.arange(arrays[0].size))
        except (ArithmeticError, ValueError) as exc:
            raise InvalidLaw(f"{name}: arithmetic") from exc
        if not np.isfinite(result).all():
            raise InvalidLaw(f"{name}: non-finite payment")
        if name == "purchase":
            low, high = 0, c.PURCHASE_MAX
        elif name == "employer":
            low = 0
            high = np.where(env["course"] != 0, c.TRAINING_SHARE_MAX * env["course"],
                            np.minimum(.15 * env["pay"], c.EMPLOYER_WEEKLY_MAX))
        elif name == "person":
            low = -(c.WAGE_TAX_MAX - c.BASE_TAX) * env["pay"]
            high = np.where((env["pay"] == 0) & (env["old"] > 0),
                            np.minimum(c.SUPPORT_WEEKLY_MAX, c.SUPPORT_REPLACEMENT_MAX * env["old"]),
                            c.OTHER_SUPPORT_WEEKLY_MAX)
        elif name == "owner":
            low, high = 0, (c.DIVIDEND_TAX_MAX - c.BASE_TAX) * env["div"]
        else:
            low, high = 0, 1
        tolerance = 1e-9 * np.maximum(1, np.maximum(np.abs(low), np.abs(high)))
        invalid = (result < low - tolerance) | (result > high + tolerance)
        if invalid.any():
            i = np.flatnonzero(invalid)[0]
            lo, hi = np.broadcast_to(low, result.shape)[i], np.broadcast_to(high, result.shape)[i]
            raise InvalidLaw(f"{name}: output {result[i]:.6g} outside [{lo:.6g}, {hi:.6g}]")
        return np.clip(result, low, high).reshape(shape)
