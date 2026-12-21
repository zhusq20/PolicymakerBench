"""Versioned task design and source verification; no model or holdout execution."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys

import numpy as np

from . import VERSION
from .config import Config, DEVELOPMENT_SEEDS, HOLDOUT_SEEDS
from .protocol import TASK_PATH  # load the actual evaluation dependencies before snapshot

ROOT = Path(__file__).resolve().parents[1]


def source_manifest():
    paths = set(Path(__file__).parent.glob("*.py")) | {TASK_PATH}
    for module in tuple(sys.modules.values()):
        file = getattr(module, "__file__", None)
        if file and file.endswith(".py"):
            path = Path(file).resolve()
            if path.is_relative_to(ROOT):
                paths.add(path)
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def verify_sources(manifest):
    for name, expected in manifest.items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Source changed: " + name)


def design():
    return dict(version=VERSION, generated_utc=datetime.now(timezone.utc).isoformat(),
        config=Config().manifest(), source_sha256=source_manifest(),
        runtime=dict(python=platform.python_version(), numpy=np.__version__),
        development=dict(seeds=list(DEVELOPMENT_SEEDS), futures=["limited", "moderate", "rapid"], tasks=24),
        holdout=dict(seeds=list(HOLDOUT_SEEDS), futures=["limited", "moderate", "rapid"], tasks=96,
                     executed=False, disclosure="Seeds are evaluator metadata, never provided to the model. This public development release does not claim a secret test set."),
        evaluation=dict(quarters=40, max_decisions=40, population=10000, ordinary_firms=500,
                        initial_policy="all additional channels zero; standing 10% base wage/dividend tax",
                        score="100*expm1(discounted mean per-adult utility difference versus keep-policy on identical shocks)",
                        audit="every executed quarter; integer-cent cash balances and physical capacity",
                        invalid_law="reject, roll back whole attempted quarter, retain prior valid law",
                        fiscal_failure="dismiss, roll back failing quarter, run standing law through full horizon",
                        model_runs_executed=False,
                        comparison_requirements="Declare identical output-token budgets, tools-disabled settings, model identifiers, sampling settings and independent conversation per task before comparing models; archive actual replies and execution ledgers."))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with args.out.open("x") as stream:
        json.dump(design(), stream, ensure_ascii=False, indent=2)
    print(args.out)


if __name__ == "__main__":
    main()
