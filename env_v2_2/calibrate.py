"""Calibrate from externally matched full-time weekly pay and output observations."""

import csv
import hashlib
import json
import math
import sys
from pathlib import Path


def fit(rows):
    xx = xy = 0.0
    n = positive = 0
    for row in rows:
        gain, tool, pay, base, premium, weight = (
            float(row[k])
            for k in (
                "delta_output",
                "tool_cost",
                "assist_pay",
                "base_pay",
                "premium",
                "weight",
            )
        )
        if (
            not all(map(math.isfinite, (gain, tool, pay, base, premium, weight)))
            or tool < 0
            or min(pay, base, weight) <= 0
            or premium < 0
        ):
            raise ValueError("invalid observation")
        x = max(0, gain - tool)
        y = pay - base * (1 + premium)
        xx += weight * x * x
        xy += weight * x * y
        positive += int(x > 0)
        n += 1
    if xx <= 0 or not math.isfinite(xx) or not math.isfinite(xy):
        raise ValueError("no usable variation")
    slope = xy / xx
    return dict(
        n=n, positive=positive, unconstrained=slope, wage_share=max(0, min(1, slope))
    )


if __name__ == "__main__":
    file = Path(sys.argv[1])
    with file.open(newline="", encoding="utf-8-sig") as stream:
        print(
            json.dumps(
                dict(
                    sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                    **fit(csv.DictReader(stream)),
                ),
                allow_nan=False,
            )
        )
