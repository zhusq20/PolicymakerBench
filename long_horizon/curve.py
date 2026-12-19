"""The quantity on the figure: discounted welfare gained over current law so far.

Each quarter adds 13 * 0.99**(q-1) * (u_q - u_q under current law), where u_q is mean
resident utility in log points. One unit is close to one extra week of consumption for
every resident. The last point divided by 13 * sum(0.99**(q-1)) is the task score gain.
"""

from env_v3.law import SPEC
from env_v3.production import W

BETA = SPEC["discount"]


def cumulative(utilities, baseline):
    """utilities may stop early. Quarters after the stop add nothing."""
    total, out = 0.0, []
    for q, base in enumerate(baseline, 1):
        if q <= len(utilities):
            total += W * BETA ** (q - 1) * (utilities[q - 1] - base)
        out.append(total)
    return out
