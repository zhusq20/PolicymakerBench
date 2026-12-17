"""Check net entitlements on common transactions, including points close to thresholds."""

from functools import lru_cache
import numpy as np
from roles import ev, code
from collect_verified import syntax

C = ev.sim.CAP

# A fixed grid, independent of realized employment and the model's scores.
B = np.array(
    sorted(
        {float(v) for v in range(50, 3001, 50)}
        | {
            0.5 * C,
            0.6 * C,
            0.65 * C,
            0.8 * C,
            0.9 * C,
            C,
            1623.25,
            1055.11,
            1298.60,
            1.2 * C,
            3500,
            4200,
            6000,
            9000,
            15000,
        }
    )
)
W = np.unique(np.concatenate([B - 0.01, B, B + 0.01, [1, 10, 25]]))
INVOICE = np.array([0, 1, 60, 100, 200, 500, 1000, 1800, 3000, 5500])
X, Y = np.meshgrid(W, INVOICE, indexing="ij")
GROSS = np.concatenate(([0], W))


def vector(src):
    r = ev.compile_rule(code(src))

    def clip(q, a, b, x):
        z = np.broadcast_to(np.clip(q, a, b), x.shape)
        assert np.isfinite(z).all()
        return z

    data = {}
    for a, b, n in [(1, 0, "sw0"), (0, 0, "robot0"), (1, 1, "sw1"), (0, 1, "robot1")]:
        data[n] = clip(r("purchase", W, a, b), 0, 0.5, W)
    for sw in [0, 1]:
        data["keep" + str(sw)] = clip(
            r("employer", X, Y, sw, 0),
            -0.15 * X,
            0.15 * np.minimum(C, X) + 0.8 * np.minimum(X, Y),
            X,
        )
    data["hire"] = clip(r("employer", W, 0, 0, 1), 0, 0.15 * np.minimum(W, C), W)
    data["stay"] = clip(r("person", W, W, 0), -0.35 * W, 0.8 * C, W)
    data["out"] = clip(r("person", W, 0, 1), 0, 0.65 * C, W)
    old, pay = W[:, None], W[None, :]
    data["back"] = clip(
        r("person", old, pay, 1), -0.35 * pay, 0.8 * C, np.empty((len(W), len(W)))
    )
    data["owner"] = clip(r("owner", GROSS), -0.8 * C, 0.35 * GROSS, GROSS)
    return data


vector = lru_cache(8)(vector)


def evidence(name, index):
    if name.startswith("keep"):
        return f"pay={X[index]:.6f},invoice={Y[index]:.6f}"
    if name == "back":
        return f"old={W[index[0]]:.6f},pay={W[index[1]]:.6f}"
    if name == "owner":
        return f"div={GROSS[index]:.6f}"
    return f"wage={W[index]:.6f}"


def compare(a, b):
    u, v = syntax(a)[0], syntax(b)[0]
    if u != "OK" or v != "OK":
        return ("both_fail" if u == v == "FAIL" else "delivery_change"), []
    x, y = vector(a), vector(b)
    items = []
    for n in x:
        d = np.abs(x[n] - y[n])
        if d.max() > 1e-8:
            loc = np.unravel_index(d.argmax(), d.shape)
            items.append(
                dict(
                    field=n,
                    witness=evidence(n, loc),
                    left_value=x[n][loc],
                    right_value=y[n][loc],
                    n_different=int((d > 1e-8).sum()),
                    tests=d.size,
                )
            )
    return ("numeric_change" if items else "grid_equal"), items
