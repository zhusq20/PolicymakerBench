"""Replay an exported policy, including its function definitions, on all L01 worlds."""

import json
from pathlib import Path
import sys
from functions import Program, PARAMS, legacy, sim
from economy import compare, reference, run
from experiment import instrument


def load(path):
    p = json.loads(Path(path).read_text(), object_pairs_hook=sim.unique_keys)
    if "code" not in p:
        return legacy(p)
    z = p["params"]
    keys = PARAMS[: len(z)]
    if set(keys) != set(z):
        raise ValueError("parameter names")
    return instrument(
        Program(p["code"], len(keys)).bind([z[k] for k in keys]), p.get("mode", "main")
    )


if __name__ == "__main__":
    rule = load(sys.argv[1])
    print(
        json.dumps(
            {
                name: compare(run(rule, w, True), reference(w))
                for name, w in sim.WORLDS.items()
            },
            indent=2,
            allow_nan=False,
        )
    )
