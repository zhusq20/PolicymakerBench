#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
sha256sum --quiet -c analysis.sha256 -c spot.sha256
python -B measure.py
python -B spot.py
python -B checks.py
sha256sum --quiet -c results.sha256
if [[ "${1:-}" == "--excel" ]]; then python -B sheets.py; fi
echo "Offline replay verified."
