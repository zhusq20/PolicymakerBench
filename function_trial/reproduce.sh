#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
workers="${1:-12}"
(cd .. && sha256sum --quiet -c function_trial/inputs.sha256)
sha256sum --quiet -c protocol.sha256
python experiment.py --workers "$workers"
for mode in no_hire_tax no_employer_tax; do
  python experiment.py --workers "$workers" --mode "$mode" Astra{1,2,3} Cross{1,2}{1,2,3}
done
python experiment.py --workers "$workers" --mode guarded Flat Floor Astra{1,2,3} Sol{1,2,3} Cross{1,2}{1,2,3}
python report.py
python verify.py
sha256sum --quiet -c results.sha256
