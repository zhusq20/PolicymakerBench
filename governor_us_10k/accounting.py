"""Integer cents and deterministic allocation; no money created by rounding."""

import numpy as np


def cents(dollars):
    return np.rint(np.asarray(dollars) * 100).astype(np.int64)


def allocate(amount, weights):
    """Largest remainder allocation, exact to one cent, stable tie-breaking."""
    amount = int(amount)
    weights = np.asarray(weights, dtype=float)
    if not np.isfinite(weights).all() or (weights < 0).any() or weights.sum() <= 0:
        raise ValueError("positive finite allocation weights required")
    if amount < 0:
        return -allocate(-amount, weights)
    raw = amount * (weights / weights.sum())
    result = np.floor(raw).astype(np.int64)
    remaining = amount - int(result.sum())
    if not 0 <= remaining <= len(weights):
        raise ArithmeticError("allocation rounding")
    if remaining:
        order = np.argsort(-(raw - result), kind="stable")
        result[order[:remaining]] += 1
    return result


def aggregate(ids, amounts, n):
    """Exact integer accumulation (bincount weights would convert cents to floats)."""
    result = np.zeros(n, dtype=np.int64)
    np.add.at(result, ids, amounts)
    return result


def serializable(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {k: serializable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [serializable(v) for v in value]
    return value
