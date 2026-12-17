#!/usr/bin/env bash
# Pass an existing checkout with dependencies installed.
set -euo pipefail
cd "${1:?Specify the path to macro-main at bd53010}"
test "$(git rev-parse HEAD)" = bd53010c6ec473626d0371615a1970161e077bae
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
python3 -m pytest -q -p no:cacheprovider \
  tests/test_macromodel/unit/test_markets/test_labour_market \
  tests/test_macromodel/unit/test_agents/test_firms/func/test_desired_labour.py \
  tests/test_macromodel/unit/test_agents/test_individuals/func/test_labour_inputs.py \
  tests/test_macromodel/unit/test_simulation.py::test_simulation
