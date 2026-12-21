"""Small functional smoke, not a policy-selection experiment."""
import contextlib
from pathlib import Path
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parents[1] / "EconGym-upstream"
sys.path.insert(0, str(UPSTREAM))
from verify import config
from settled import SettledEconomicSociety, Policy, Scenario

with contextlib.chdir(UPSTREAM):
    np.random.seed(1)
    env = SettledEconomicSociety(config(256, 10000))
    for i in range(40):
        env.step(Policy())
        if i in (0, 39):
            print("warmup", i + 1, env.history[-1], flush=True)
    env.start_future(Scenario("test", 0.1, 3.0), 40)
    for i in range(40):
        env.step(Policy(0.35, 0.6, 0.4))
        if i in (0, 19, 39):
            print("future", i + 1, env.history[-1], flush=True)
