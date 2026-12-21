import contextlib
from pathlib import Path
import sys

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UPSTREAM = ROOT.parent / "EconGym-upstream"
sys.path.insert(0, str(UPSTREAM))
sys.path.insert(0, str(ROOT))

from utils.config import load_config
from native_start import NativeStartSociety, NativePolicy
from settled import Scenario


def build(seed, scene, horizon=18):
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    with contextlib.chdir(UPSTREAM):
        cfg = load_config("technology")
        cfg.Environment.env_core.episode_length = horizon
        cfg.Trainer.cuda = False
        env = NativeStartSociety(cfg, Scenario(**scene))
    return env
